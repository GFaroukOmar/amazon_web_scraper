import asyncio
import os
import traceback
from typing import Any, Dict, Optional

import asyncio
import time
from .log import log
from . import db
from .browser import new_context, save_session
from .config import (
    SAVE_HTML, SAVE_JSON, SAVE_HTML_TO_DB,
    PRODUCTS_HTML_DIR, PRODUCTS_JSON_DIR, ensure_dirs,
)
from .scraper.engine import scrape_product, scrape_search
from .scraper.proxy import mark_failed

_job_queue: Optional[asyncio.Queue] = None
_worker_task: Optional[asyncio.Task] = None

# Chromium network errors that indicate the PROXY (not Amazon) is the problem.
# When we see one of these we mark the proxy dead and retry with a different
# one (or home IP if HOME_IP_FALLBACK is on).
PROXY_ERROR_MARKERS = (
    "ERR_TUNNEL_CONNECTION_FAILED",
    "ERR_PROXY_CONNECTION_FAILED",
    "ERR_PROXY_AUTH",
    "ERR_INVALID_AUTH_CREDENTIALS",
    "ERR_SOCKS_CONNECTION_FAILED",
    "ERR_CONNECTION_RESET",
    "ERR_CONNECTION_CLOSED",
    "ERR_EMPTY_RESPONSE",
    "ERR_TIMED_OUT",
)

MAX_PROXY_RETRIES = 3


def _is_proxy_error(exc: BaseException) -> bool:
    msg = str(exc)
    return any(m in msg for m in PROXY_ERROR_MARKERS)


def _write_json(asin: str, payload: dict) -> Optional[str]:
    if not SAVE_JSON:
        return None
    try:
        ensure_dirs()
        path = os.path.join(PRODUCTS_JSON_DIR, f"{asin}.json")
        import json
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return path
    except Exception:
        return None

async def _run_product_job(job: Dict[str, Any]) -> None:
    """
    Scrape every ASIN in the job.

    Per ASIN, retry up to MAX_PROXY_RETRIES times on proxy-tunnel errors,
    marking the offending proxy as failed between attempts so the next
    attempt uses a different proxy (or home IP if the pool is exhausted).

    Contexts are PERSISTENT — this function never closes one. The context
    per proxy lives for the whole app lifetime; only the page per scrape
    is opened and closed.
    """
    job_id = job["id"]
    params = job["params"]
    asins = params.get("asins") or [params["asin"]]

    log("JOB", f"id={job_id} product job asins={asins} === START ===")

    any_ok = False

    for asin in asins:
        db.set_job_product_status(job_id, asin, "running")
        log("JOB", f"id={job_id} asin={asin} status=running")

        result: Optional[dict] = None
        last_exc: Optional[BaseException] = None
        attempt = 0

        for attempt in range(1, MAX_PROXY_RETRIES + 1):
            context = None
            proxy = None
            t_attempt = time.time()

            try:
                context, proxy = await new_context()
                log(
                    "JOB",
                    f"id={job_id} asin={asin} attempt "
                    f"{attempt}/{MAX_PROXY_RETRIES} "
                    f"proxy={proxy.get('server') if proxy else 'home'}",
                )

                result = await scrape_product(
                    context, proxy,
                    asin=asin,
                    review_pages=params.get("review_pages", 1),
                    zip_code=params.get("zip_code"),
                    wait_factor=params.get("wait_factor", 1.0),
                    save_html=params.get("save_html", SAVE_HTML),
                    wait_until=params.get("wait_until", "domcontentloaded"),
                    goto_timeout_ms=params.get("goto_timeout_ms", 60000),
                    settle_seconds=params.get("settle_seconds", 0.25),
                    scroll_max_steps=params.get("scroll_max_steps", 80),
                    scroll_pause=params.get("scroll_pause", 0.25),
                )
                log(
                    "JOB",
                    f"id={job_id} asin={asin} attempt {attempt} OK "
                    f"({time.time() - t_attempt:.2f}s)",
                )

                try:
                    await asyncio.wait_for(save_session(context, proxy), timeout=15.0)
                    log("JOB", f"id={job_id} asin={asin} save_session ok")
                except asyncio.TimeoutError:
                    log("JOB", f"id={job_id} asin={asin} save_session TIMEOUT (15s)")
                except Exception as e:
                    log(
                        "JOB",
                        f"id={job_id} asin={asin} save_session ERR "
                        f"{type(e).__name__}: {e}",
                    )
                break

            except Exception as e:
                last_exc = e
                log(
                    "JOB",
                    f"id={job_id} asin={asin} attempt {attempt} FAIL "
                    f"{type(e).__name__}: {e}",
                )
                if (
                    _is_proxy_error(e)
                    and proxy is not None
                    and attempt < MAX_PROXY_RETRIES
                ):
                    mark_failed(proxy)
                    log(
                        "JOB",
                        f"id={job_id} asin={asin} marked proxy dead: "
                        f"{proxy.get('server')}",
                    )
                    continue
                break

            # NOTE: no finally/close — the context is persistent.
            # Pages are closed inside scrape_product() via `finally: page.close()`.

        if result is None:
            err_msg = (
                f"{type(last_exc).__name__}: {last_exc}"
                if last_exc is not None
                else "Unknown error"
            )
            if last_exc is not None and _is_proxy_error(last_exc):
                err_msg += (
                    "\n[hint] This is a PROXY error, not a scraper error. "
                    "Check that your proxy is alive and that the credentials "
                    "are correct."
                )
            db.set_job_product_status(job_id, asin, "failed", error=err_msg)
            db.set_job_error(job_id, err_msg)
            log(
                "JOB",
                f"id={job_id} asin={asin} GAVE UP after {attempt} attempt(s)",
            )
            continue

        try:
            pr = result["product_results"]
            reviews = result.get("reviews") or []
            html_path = result["search_metadata"].get("html_file")

            html_bytes = None
            if SAVE_HTML_TO_DB and html_path and os.path.isfile(html_path):
                try:
                    with open(html_path, "rb") as f:
                        html_bytes = f.read()
                except Exception:
                    html_bytes = None

            json_path = _write_json(asin, result)
            duration = (result.get("search_metadata") or {}).get("total_time_taken")

            db.save_job_product_result(
                job_id, asin, pr, reviews,
                html_path=html_path,
                json_path=json_path,
                html_bytes=html_bytes,
                duration_seconds=duration,
            )
            any_ok = True
            log(
                "JOB",
                f"id={job_id} asin={asin} persisted duration={duration}s "
                f"html={html_path} json={json_path}",
            )
        except Exception as e:
            db.set_job_product_status(
                job_id, asin, "failed",
                error=f"persist: {type(e).__name__}: {e}",
            )
            log(
                "JOB",
                f"id={job_id} asin={asin} persist FAIL {type(e).__name__}: {e}",
            )

    db.finish_job(job_id)
    if not any_ok:
        db.set_job_error(job_id, "All products failed")
        log("JOB", f"id={job_id} === END === all products failed")
    else:
        log("JOB", f"id={job_id} === END ===")

async def _run_search_job(job: Dict[str, Any]) -> None:
    """Search job with the same proxy-retry policy. Context stays alive."""
    job_id = job["id"]
    params = job["params"]
    q = (params.get("query") or "")[:40]

    log("JOB", f'id={job_id} search q="{q}" === START ===')

    last_exc: Optional[BaseException] = None
    attempts_made = 0

    for attempt in range(1, MAX_PROXY_RETRIES + 1):
        attempts_made = attempt
        context = None
        proxy = None
        t_attempt = time.time()

        try:
            context, proxy = await new_context()
            log(
                "JOB",
                f"id={job_id} q=\"{q}\" attempt {attempt}/{MAX_PROXY_RETRIES} "
                f"proxy={proxy.get('server') if proxy else 'home'}",
            )

            result = await scrape_search(
                context, proxy,
                query=params["query"],
                offset=params.get("offset", 0),
                limit=params.get("limit", 10),
                wait_factor=params.get("wait_factor", 1.0),
                wait_until=params.get("wait_until", "domcontentloaded"),
                goto_timeout_ms=params.get("goto_timeout_ms", 60000),
                settle_seconds=params.get("settle_seconds", 0.25),
                scroll_max_steps=params.get("scroll_max_steps", 80),
                scroll_pause=params.get("scroll_pause", 0.25),
            )
            log(
                "JOB",
                f"id={job_id} q=\"{q}\" attempt {attempt} OK "
                f"({time.time() - t_attempt:.2f}s)",
            )

            try:
                await asyncio.wait_for(save_session(context, proxy), timeout=15.0)
                log("JOB", f"id={job_id} q=\"{q}\" save_session ok")
            except asyncio.TimeoutError:
                log("JOB", f"id={job_id} q=\"{q}\" save_session TIMEOUT (15s)")
            except Exception as e:
                log(
                    "JOB",
                    f"id={job_id} q=\"{q}\" save_session ERR "
                    f"{type(e).__name__}: {e}",
                )

            db.set_result(job_id, result)
            log("JOB", f"id={job_id} q=\"{q}\" === END === persisted")
            return

        except Exception as e:
            last_exc = e
            log(
                "JOB",
                f"id={job_id} q=\"{q}\" attempt {attempt} FAIL "
                f"{type(e).__name__}: {e}",
            )
            if (
                _is_proxy_error(e)
                and proxy is not None
                and attempt < MAX_PROXY_RETRIES
            ):
                mark_failed(proxy)
                log(
                    "JOB",
                    f"id={job_id} q=\"{q}\" marked proxy dead: "
                    f"{proxy.get('server')}",
                )
                continue
            break

        # NOTE: no finally/close — context is persistent.

    err_msg = (
        f"{type(last_exc).__name__}: {last_exc}"
        if last_exc is not None
        else "Unknown error"
    )
    if last_exc is not None and _is_proxy_error(last_exc):
        err_msg += (
            "\n[hint] This is a PROXY error, not a scraper error. "
            "Check that your proxy is alive and that the credentials are correct."
        )
    db.set_job_error(job_id, err_msg)
    log(
        "JOB",
        f"id={job_id} q=\"{q}\" === END === gave up after "
        f"{attempts_made} attempt(s)",
    )

async def _run_job(job: Dict[str, Any]) -> None:
    import os
    job_id = job["id"]
    job_type = job["type"]
    t0 = time.time()

    log("JOB", f"id={job_id} type={job_type} pid={os.getpid()} === START ===")
    db.set_job_status(job_id, "running")

    try:
        if job_type == "product":
            await _run_product_job(job)
        elif job_type == "search":
            await _run_search_job(job)
        else:
            raise ValueError(f"Unknown job type: {job_type}")
    except Exception as e:
        log("JOB", f"id={job_id} FAILED {type(e).__name__}: {e}")
        db.set_job_error(job_id, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
    finally:
        log("JOB", f"id={job_id} === END === ({time.time() - t0:.2f}s)")
async def _worker() -> None:
    assert _job_queue is not None
    from .browser import is_disabled

    while True:
        while is_disabled():
            await asyncio.sleep(0.3)

        job = await _job_queue.get()

        while is_disabled():
            await asyncio.sleep(0.3)

        try:
            await _run_job(job)
        finally:
            _job_queue.task_done()


async def start_worker() -> None:
    global _job_queue, _worker_task
    _job_queue = asyncio.Queue()
    _worker_task = asyncio.create_task(_worker())


async def stop_worker() -> None:
    global _worker_task
    if _worker_task:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None


def enqueue(job_type: str, params: Dict[str, Any],
            asins: Optional[list[str]] = None) -> str:
    """Create a DB row (with job_products for product jobs), then queue it."""
    assert _job_queue is not None, "Worker not started"

    if job_type == "product":
        asins = asins or ([params["asin"]] if "asin" in params else [])
        job_id = db.create_job(job_type, params, asins)
    else:
        job_id = db.create_job(job_type, params, [])

    _job_queue.put_nowait({"id": job_id, "type": job_type, "params": params})
    return job_id