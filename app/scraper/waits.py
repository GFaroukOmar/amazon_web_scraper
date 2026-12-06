"""
scraper/waits.py
Everything that touches the page *before* extraction: overlays, location,
autoscroll, lazy sections, review widget readiness, block detection.
"""

import random
import time
from typing import Optional

from playwright.async_api import Page, TimeoutError as PWTimeout

async def looks_blocked(page: Page) -> bool:
    try:
        return await page.evaluate("""() => {
            if (document.querySelector('#captchacharacters')) return true;
            const t = (document.title || '').toLowerCase();
            return t.includes('robot check') || t.includes('captcha');
        }""")
    except Exception:
        return False
async def dismiss_overlays(page: Page) -> None:
    for sel in (
        "button[aria-label='Close']",
        ".a-popover-modal .a-button-close",
        "input[data-action='a-popover-close']",
    ):
        try:
            loc = page.locator(sel)
            n = await loc.count()
            if n == 0:
                continue
            # only click things that are actually visible
            for i in range(min(n, 2)):
                el = loc.nth(i)
                if await el.is_visible():
                    await el.click(timeout=300, force=True)
                    break
        except Exception:
            pass
    try:
        await page.keyboard.press("Escape")
    except Exception:
        pass
SIGNIN_URL_MARKERS = ("/ap/signin", "/ap/register", "/ap/cvf", "/ap/mfa")
BLOCK_URL_MARKERS = ("/errors/validateCaptcha",)

import re
from typing import Union

VALID_WAIT_UNTIL = {"commit", "domcontentloaded", "load", "networkidle"}
_SECONDS_RE = re.compile(r"^([\d.]+)s$")


def normalize_wait_until(v: Union[str, float, int, None]) -> str:
    """
    Accept a load-state string OR a number (or "2.5s"). Always return a str.
    Raises ValueError on garbage.
    """
    if v is None:
        return "domcontentloaded"
    if isinstance(v, bool):
        raise ValueError("wait_until must be a string or a number")
    if isinstance(v, (int, float)):
        if v < 0:
            raise ValueError("wait_until seconds must be >= 0")
        return f"{float(v)}s"
    if isinstance(v, str):
        s = v.strip()
        if s in VALID_WAIT_UNTIL:
            return s
        try:
            f = float(s.rstrip("s"))
        except ValueError:
            raise ValueError(
                f"wait_until must be one of {sorted(VALID_WAIT_UNTIL)} "
                f"or a number of seconds"
            )
        if f < 0:
            raise ValueError("wait_until seconds must be >= 0")
        return f"{f}s"
    raise ValueError("wait_until must be a string or a number")
async def goto_page(page: Page, url: str, wait_until: str, timeout_ms: int) -> None:
    """
    Navigate. `wait_until` is either a Playwright load state
    (commit | domcontentloaded | load | networkidle) or a "<seconds>s" form
    (e.g. "2.5s"), which means: use domcontentloaded, then sleep that many
    seconds before returning.
    """
    wait_until = normalize_wait_until(wait_until)   

    if wait_until in VALID_WAIT_UNTIL:
        await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
        return

    m = _SECONDS_RE.match(wait_until)
    extra = float(m.group(1)) if m else 0.0
    await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    if extra > 0:
        await page.wait_for_timeout(int(extra * 1000))


async def on_signin_page(page: Page) -> bool:
    try:
        url = page.url or ""
        if any(m in url for m in SIGNIN_URL_MARKERS):
            return True
        # form fallback
        if await page.locator('form[name="signIn"], #ap_email, #signInSubmit').count():
            return True
    except Exception:
        pass
    return False


async def on_block_page(page: Page) -> bool:
    try:
        url = page.url or ""
        if any(m in url for m in BLOCK_URL_MARKERS):
            return True
        if await page.locator("#captchacharacters").count():
            return True
    except Exception:
        pass
    return False


async def _current_location_text(page: Page) -> Optional[str]:
    """Returns the text of the current delivery location widget, if any."""
    for sel in (
        "#glow-ingress-block",
        "#nav-global-location-popover-link",
        "#contextualIngressPtLabel",
    ):
        try:
            loc = page.locator(sel)
            if await loc.count():
                t = await loc.first.inner_text()
                if t:
                    return t
        except Exception:
            pass
    return None
async def set_zip(page: Page, zip_code: str) -> None:
    """
    Set the delivery ZIP. Skips entirely if the current location already
    matches, and bails out fast if the location popover isn't present.
    """
    try:
        current = await _current_location_text(page)
        if current and zip_code in current:
            return
    except Exception:
        pass

    # bail if the location link doesn't even exist on this page
    try:
        link = page.locator("#nav-global-location-popover-link")
        if await link.count() == 0:
            return
        await link.click(timeout=2000)
    except Exception:
        return

    try:
        # if the input never shows up, leave immediately
        await page.wait_for_selector("#GLUXZipUpdateInput", timeout=2500)
        await page.fill("#GLUXZipUpdateInput", zip_code)
        await page.locator("#GLUXZipUpdate input[type='submit']").first.click(timeout=2000)
        await page.wait_for_timeout(600)
        for sel in ("input[name='glowDoneButton']",
                    ".a-popover-modal input[type='submit']"):
            try:
                loc = page.locator(sel)
                if await loc.count():
                    await loc.first.click(timeout=1000)
                    break
            except Exception:
                pass
        # short, non-blocking wait — don't stall on full page load
        await page.wait_for_timeout(400)
    except Exception:
        pass

# async def autoscroll(
#     page: Page,
#     max_steps: int = 45,
#     pause: float = 0.35,
# ) -> None:
#     """Scroll until the page height stops growing (triggers lazy loads)."""
#     last_h = 0
#     stable = 0
#     for _ in range(max_steps):
#         step = random.randint(500, 900)
#         await page.evaluate("(s) => window.scrollBy(0, s)", step)
#         await page.wait_for_timeout(int(pause * 1000))

#         h = await page.evaluate("document.body.scrollHeight")
#         y = await page.evaluate("window.scrollY + window.innerHeight")

#         if h == last_h and y >= h - 15:
#             stable += 1
#             if stable >= 3:
#                 break
#         else:
#             stable = 0
#         last_h = h

#     await page.wait_for_timeout(600)
async def scroll_to_bottom(page: Page, max_steps: int = 80, pause: float = 0.25) -> None:
    await page.evaluate(
        """async ({ maxSteps, pauseMs }) => {
            const sleep = ms => new Promise(r => setTimeout(r, ms));
            let last = 0, stable = 0;
            for (let i = 0; i < maxSteps; i++) {
                window.scrollBy(0, window.innerHeight * 0.9);
                await sleep(pauseMs);
                const h = document.body.scrollHeight;
                const atBottom = window.scrollY + window.innerHeight >= h - 5;
                if (atBottom && h === last) {
                    if (++stable >= 2) break;
                } else {
                    stable = 0;
                }
                last = h;
            }
            window.scrollTo(0, 0);
        }""",
        {"maxSteps": max_steps, "pauseMs": int(pause * 1000)},
    )
async def scroll_to_lazy_sections(page: Page) -> None:
    for sel in (
        "#customer-reviews_feature_div",
        "#reviewsMedley",
        "#aplus",
        "#va-related-videos-widget_feature_div",
        "#sims-simsContainer_feature_div_0",
        "#sims-simsContainer_feature_div_1",
    ):
        try:
            loc = page.locator(sel)
            if await loc.count():
                await loc.first.scroll_into_view_if_needed(timeout=3000)
                await page.wait_for_timeout(500)
        except Exception:
            pass
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)


async def ensure_reviews_loaded(page: Page, timeout_s: float = 20) -> None:
    try:
        loc = page.locator("#customer-reviews_feature_div")
        if await loc.count():
            await loc.first.scroll_into_view_if_needed(timeout=4000)
    except Exception:
        pass

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if await page.locator(
                '#localTopReviewsList [data-hook="review"]'
            ).count() > 0:
                return
        except Exception:
            pass
        try:
            await page.mouse.wheel(0, 700)
        except Exception:
            pass
        await page.wait_for_timeout(700)


async def wait_for_product(page: Page, timeout_ms: int = 3000) -> None:
    """Non-blocking: just nudge, don't gate scrolling on it."""
    try:
        await page.wait_for_selector("#productTitle", timeout=timeout_ms)
    except PWTimeout:
        pass