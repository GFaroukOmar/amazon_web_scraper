"""
scraper/engine.py
Owns page lifecycle, HTML archiving, and response envelope.
"""
from __future__ import annotations
from ..config import (
    PRODUCTS_HTML_DIR,
    GOTO_WAIT_UNTIL, GOTO_TIMEOUT_MS,
    PAGE_SETTLE_SECONDS, SCROLL_MAX_STEPS, SCROLL_PAUSE,
)
import os
from . import waits
import time
import uuid
from datetime import datetime, timezone
from typing import Optional


from playwright.async_api import BrowserContext

from .extractors import extract_asin, parse_product_page, parse_review_cards
from .search import parse_search_results, search_url
from . import waits

from ..config import PRODUCTS_HTML_DIR

import asyncio
from ..log import log
BASE = "https://www.amazon.com"


from playwright.async_api import BrowserContext, Page

async def _acquire_page(context: BrowserContext) -> Page:
    """
    Return the context's *blank* tab if there is one, otherwise open a new tab.
    Keeping exactly one blank tab alive means the browser window never
    disappears between jobs.
    """
    for p in context.pages:
        try:
            if p.url == "about:blank":
                return p
        except Exception:
            pass
    return await context.new_page()


async def _reset_page(page: Page, tag: str, label: str) -> None:
    """
    Send the working tab back to about:blank instead of closing it.
    If that fails (crashed tab, etc.) close it and open a fresh blank tab
    so the browser window still shows *something*.
    """
    try:
        await asyncio.wait_for(page.goto("about:blank", timeout=8000), timeout=10.0)
        log(tag, f"{label} page.reset ok (about:blank)")
        return
    except Exception as e:
        log(tag, f"{label} page.reset ERR {type(e).__name__}: {e}")

    try:
        await asyncio.wait_for(page.close(), timeout=5.0)
    except Exception:
        pass
    try:
        await page.context.new_page()  # leave a blank tab behind
        log(tag, f"{label} page.reset recovered (fresh blank tab)")
    except Exception:
        pass

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
async def scrape_product(
    context: BrowserContext,
    proxy: Optional[dict],
    asin: str,
    review_pages: int = 1,
    zip_code: Optional[str] = None,
    wait_factor: float = 1.0,
    save_html: bool = True,
    wait_until: str = GOTO_WAIT_UNTIL,
    goto_timeout_ms: int = GOTO_TIMEOUT_MS,
    settle_seconds: float = PAGE_SETTLE_SECONDS,   # deprecated — ignored
    scroll_max_steps: int = SCROLL_MAX_STEPS,
    scroll_pause: float = SCROLL_PAUSE,
) -> dict:
    started = time.time()
    url = f"{BASE}/dp/{asin}"
    html_path: Optional[str] = None
    tag = "PROD"

    log(tag, f"asin={asin} === START === proxy={proxy.get('server') if proxy else 'home'}")

    async def _step(name, coro):
        t = time.time()
        log(tag, f"asin={asin} {name} start")
        try:
            r = await coro
            dt = time.time() - t
            sl = " <<SLOW>>" if dt > 2.0 else ""
            log(tag, f"asin={asin} {name} done ({dt:.2f}s){sl}")
            return r
        except Exception as e:
            log(tag, f"asin={asin} {name} ERR {type(e).__name__}: {e}")
            raise

    page = await _acquire_page(context)
    try:
        await _step("goto", waits.goto_page(page, url, wait_until, goto_timeout_ms))

        if await _step("blocked_check", waits.looks_blocked(page)):
            raise RuntimeError("Blocked by Amazon (captcha / robot check)")
        if await waits.on_signin_page(page) or await waits.on_block_page(page):
            await _step("goto_retry", waits.goto_page(page, url, wait_until, goto_timeout_ms))
            if await waits.on_signin_page(page) or await waits.on_block_page(page):
                raise RuntimeError(
                    "Amazon redirected to sign-in / captcha while opening the product page."
                )

        if zip_code and zip_code.strip():
            await _step("set_zip", waits.set_zip(page, zip_code))

        await _step("dismiss_overlays", waits.dismiss_overlays(page))

        await _step(
            "scroll",
            waits.scroll_to_bottom(
                page,
                max_steps=int(scroll_max_steps * wait_factor),
                pause=scroll_pause,
            ),
        )

        # --- post-scroll: extract immediately ---
        if save_html:
            async def _archive():
                os.makedirs(PRODUCTS_HTML_DIR, exist_ok=True)
                html = await page.content()
                p = os.path.join(PRODUCTS_HTML_DIR, f"{asin}.html")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(html)
                log(tag, f"asin={asin} archived path={p} bytes={len(html)}")
                return p
            try:
                html_path = await _step("archive", _archive())
            except Exception:
                html_path = None

        parsed = await _step("parse", parse_product_page(page, url))

        product_results = parsed["product_results"]
        for k, v in parsed.items():
            if k not in ("product_results", "reviews"):
                product_results[k] = v

        reviews = list(parsed.get("reviews") or [])
        for i, r in enumerate(reviews, 1):
            r["position"] = i

    finally:                
        await _reset_page(page, tag, f"asin={asin}")

    elapsed = round(time.time() - started, 2)
    log(tag, f"asin={asin} === DONE === ({elapsed}s)")

    return {
        "search_metadata": {
            "status": "Success",
            "amazon_product_url": url,
            "asin": asin,
            "total_time_taken": elapsed,
            "created_at": _now(),
            "processed_at": _now(),
            "html_file": html_path,
        },
        "search_parameters": {
            "engine": "amazon_product",
            "asin": asin,
            "amazon_domain": "amazon.com",
            "device": "desktop",
        },
        "product_results": product_results,
        "reviews": reviews,
        "schema_version": 2,
    }
async def scrape_search(
    context: BrowserContext,
    proxy: Optional[dict],
    query: str,
    offset: int = 0,
    limit: int = 10,
    wait_factor: float = 1.0,
    wait_until: str = GOTO_WAIT_UNTIL,
    goto_timeout_ms: int = GOTO_TIMEOUT_MS,
    settle_seconds: float = PAGE_SETTLE_SECONDS,   # deprecated — ignored
    scroll_max_steps: int = SCROLL_MAX_STEPS,
    scroll_pause: float = SCROLL_PAUSE,
) -> dict:
    started = time.time()
    url = await search_url(query, offset)
    tag = "SEARCH"
    q = query[:40]

    log(tag, f'q="{q}" === START === proxy={proxy.get("server") if proxy else "home"}')

    async def _step(name, coro):
        t = time.time()
        log(tag, f'q="{q}" {name} start')
        try:
            r = await coro
            dt = time.time() - t
            sl = " <<SLOW>>" if dt > 2.0 else ""
            log(tag, f'q="{q}" {name} done ({dt:.2f}s){sl}')
            return r
        except Exception as e:
            log(tag, f'q="{q}" {name} ERR {type(e).__name__}: {e}')
            raise

    page = await _acquire_page(context)
    try:
        await _step("goto", waits.goto_page(page, url, wait_until, goto_timeout_ms))

        if await _step("blocked_check", waits.looks_blocked(page)):
            raise RuntimeError("Blocked by Amazon (robot check / captcha)")
        if await waits.on_signin_page(page) or await waits.on_block_page(page):
            await _step("goto_retry", waits.goto_page(page, url, wait_until, goto_timeout_ms))
            if await waits.on_signin_page(page) or await waits.on_block_page(page):
                raise RuntimeError(
                    "Amazon redirected to sign-in / captcha while opening the search page."
                )

        await _step("dismiss_overlays", waits.dismiss_overlays(page))

        await _step(
            "scroll",
            waits.scroll_to_bottom(
                page,
                max_steps=int(scroll_max_steps * wait_factor),
                pause=scroll_pause,
            ),
        )

        # --- post-scroll: extract immediately ---
        results = await _step("parse", parse_search_results(page, limit=limit))
        log(tag, f'q="{q}" results_count={len(results)}')

    finally:        
        await _reset_page(page, tag, f'q="{q}"')

    elapsed = round(time.time() - started, 2)
    log(tag, f'q="{q}" === DONE === ({elapsed}s)')

    return {
        "search_metadata": {
            "status": "Success",
            "search_url": url,
            "total_time_taken": elapsed,
            "created_at": _now(),
            "processed_at": _now(),
        },
        "search_parameters": {
            "engine": "amazon",
            "q": query,
            "offset": offset,
            "limit": limit,
            "amazon_domain": "amazon.com",
            "device": "desktop",
        },
        "search_results": results,
        "schema_version": 2,
    }