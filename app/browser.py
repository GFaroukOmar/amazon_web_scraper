# app/browser.py
import asyncio
import os
import time
from typing import Dict, Optional, Tuple

from playwright.async_api import (
    async_playwright, Browser, BrowserContext, Playwright,
)

from .scraper.proxy import get_proxy
from .scraper.stealth import apply_stealth
from .config import HEADLESS, SESSIONS_DIR, proxy_slug, ensure_dirs
from .log import log

_playwright: Optional[Playwright] = None
_browser: Optional[Browser] = None
_disabled: bool = False

# Persistent context per proxy slug (one Chromium session kept warm forever).
_contexts: Dict[str, BrowserContext] = {}
_context_lock = asyncio.Lock()


# --------------------------------------------------------------------------- #
# pause / resume  (used by the worker + API)
# --------------------------------------------------------------------------- #
def is_disabled() -> bool:
    return _disabled


def set_disabled(value: bool) -> None:
    global _disabled
    _disabled = bool(value)


def is_browser_connected() -> bool:
    try:
        return _browser is not None and _browser.is_connected()
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# lifecycle  (auto-restart on crash)
# --------------------------------------------------------------------------- #
from datetime import datetime, timezone   # add at top of file

_debug = {
    "launch_count": 0,
    "last_launch_at": None,
    "pid": None,
}


async def ensure_browser() -> Browser:
    global _playwright, _browser

    if _browser is not None:
        try:
            if _browser.is_connected():
                return _browser
        except Exception:
            pass
        log("BROWSER", "dead handle — closing and relaunching")
        try:
            await _browser.close()
        except Exception:
            pass
        _browser = None

    if _playwright is None:
        log("BROWSER", "playwright start")
        _playwright = await async_playwright().start()

    t0 = time.time()
    log("BROWSER", f"chromium launch headless={HEADLESS}")
    _browser = await _playwright.chromium.launch(headless=HEADLESS)

    _debug["launch_count"] += 1
    _debug["last_launch_at"] = datetime.now(timezone.utc).isoformat()
    _debug["pid"] = os.getpid()

    log(
        "BROWSER",
        f"chromium launch ok ({time.time() - t0:.2f}s) "
        f"pid={_debug['pid']} launch_count={_debug['launch_count']}",
    )
    return _browser


def get_debug_info() -> dict:
    """Snapshot of browser + context state. Call anytime to verify liveness."""
    import os as _os
    contexts = []
    for slug, ctx in _contexts.items():
        try:
            pages = len(ctx.pages)
        except Exception:
            pages = -1
        contexts.append({"slug": slug, "pages": pages})
    return {
        "pid": _os.getpid(),
        "browser_connected": is_browser_connected(),
        "disabled": _disabled,
        "launch_count": _debug["launch_count"],
        "last_launch_at": _debug["last_launch_at"],
        "cached_contexts": contexts,
    }

async def start_browser() -> None:
    await ensure_browser()


async def close_all_contexts() -> None:
    """Close every cached context. Called on shutdown only."""
    async with _context_lock:
        for slug, ctx in list(_contexts.items()):
            try:
                await asyncio.wait_for(ctx.close(), timeout=10.0)
                log("BROWSER", f"shutdown context slug={slug} closed")
            except Exception as e:
                log("BROWSER", f"shutdown context slug={slug} ERR {type(e).__name__}: {e}")
            _contexts.pop(slug, None)


async def stop_browser() -> None:
    global _playwright, _browser
    await close_all_contexts()
    if _browser:
        try:
            await _browser.close()
        except Exception:
            pass
        _browser = None
    if _playwright:
        try:
            await _playwright.stop()
        except Exception:
            pass
        _playwright = None


def get_browser() -> Browser:
    if _browser is None:
        raise RuntimeError("Browser not started. Call start_browser() first.")
    return _browser


# --------------------------------------------------------------------------- #
# sessions
# --------------------------------------------------------------------------- #
def _session_path(proxy: Optional[dict]) -> str:
    ensure_dirs()
    return os.path.join(SESSIONS_DIR, f"{proxy_slug(proxy)}.json")


async def save_session(context: BrowserContext, proxy: Optional[dict]) -> None:
    try:
        await context.storage_state(path=_session_path(proxy))
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# persistent contexts  — one per proxy, reused forever
# --------------------------------------------------------------------------- #
async def _is_context_alive(ctx: BrowserContext, current_browser: Browser) -> bool:
    """A cached context is usable only if its parent browser is still current."""
    try:
        return ctx.browser is current_browser
    except Exception:
        return False


async def get_context() -> Tuple[BrowserContext, Optional[dict]]:
    """
    Return the persistent BrowserContext for the current proxy.
    - First call per proxy: creates a fresh context and caches it.
    - Later calls: returns the SAME context, keeping cookies/storage warm.
    - If the browser crashed and restarted, the old cached context is
      discarded automatically and a new one is created.
    """
    browser = await ensure_browser()
    proxy = get_proxy()
    slug = proxy_slug(proxy)

    async with _context_lock:
        ctx = _contexts.get(slug)

        if ctx is not None:
            if await _is_context_alive(ctx, browser):
                try:
                    n_pages = len(ctx.pages)
                except Exception:
                    n_pages = -1
                log("BROWSER", f"get_context REUSE slug={slug} pages={n_pages}")
                return ctx, proxy
            log("BROWSER", f"get_context stale slug={slug} — discarding")
            _contexts.pop(slug, None)
            try:
                await asyncio.wait_for(ctx.close(), timeout=5.0)
            except Exception:
                pass

        state_path = _session_path(proxy)
        storage_state = state_path if os.path.isfile(state_path) else None
        log(
            "BROWSER",
            f"get_context NEW slug={slug} "
            f"proxy={proxy.get('server') if proxy else 'home'} "
            f"state={'saved' if storage_state else 'clean'}",
        )

        t0 = time.time()
        ctx = await browser.new_context(
            proxy=proxy,
            storage_state=storage_state,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
        )
        await apply_stealth(ctx)
        _contexts[slug] = ctx
        log("BROWSER", f"get_context created slug={slug} ({time.time() - t0:.2f}s)")
        return ctx, proxy


# Backwards-compatible alias — everything that calls new_context() still works.
async def new_context() -> Tuple[BrowserContext, Optional[dict]]:
    return await get_context()