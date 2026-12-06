"""
scraper.py
Playwright orchestration: launch, navigate, wait, scroll, extract, dump JSON.
"""

from __future__ import annotations

import argparse
import json
import random
import time
import uuid
from datetime import datetime, timezone

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

from extractors import parse_product_page, extract_asin


DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


# --------------------------------------------------------------------------- #
# page helpers
# --------------------------------------------------------------------------- #
def _dismiss_overlays(page):
    for sel in (
        "button[aria-label='Close']",
        ".a-popover-modal .a-button-close",
        "input[data-action='a-popover-close']",
    ):
        try:
            loc = page.locator(sel)
            for i in range(min(loc.count(), 2)):
                loc.nth(i).click(timeout=500)
                page.wait_for_timeout(150)
        except Exception:
            pass
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass


def _set_us_zip(page, zip_code: str = "10001"):
    """Price / stock / bought_last_month are location-dependent."""
    try:
        page.locator("#nav-global-location-popover-link").click(timeout=4000)
        page.wait_for_selector("#GLUXZipUpdateInput", timeout=6000)
        page.fill("#GLUXZipUpdateInput", zip_code)
        page.locator("#GLUXZipUpdate input[type='submit']").first.click(timeout=3000)
        page.wait_for_timeout(1200)
        for sel in ("input[name='glowDoneButton']", ".a-popover-modal input[type='submit']"):
            try:
                loc = page.locator(sel)
                if loc.count():
                    loc.first.click(timeout=2000)
                    break
            except Exception:
                pass
        page.wait_for_timeout(1200)
        page.wait_for_load_state("domcontentloaded", timeout=15000)
    except Exception:
        pass


def _autoscroll(page, max_steps: int = 45, pause: float = 0.35):
    """Trigger lazy loading: scroll until height is stable."""
    last_h = 0
    stable = 0
    for _ in range(max_steps):
        step = random.randint(500, 900)
        page.evaluate("(s) => window.scrollBy(0, s)", step)
        page.wait_for_timeout(int(pause * 1000))

        h = page.evaluate("document.body.scrollHeight")
        y = page.evaluate("window.scrollY + window.innerHeight")

        if h == last_h and y >= h - 15:
            stable += 1
            if stable >= 3:
                break
        else:
            stable = 0
        last_h = h

    page.wait_for_timeout(600)


def _scroll_to_lazy_sections(page):
    """Reviews / A+ / videos / related carousels only render when in view."""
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
            if loc.count():
                loc.first.scroll_into_view_if_needed(timeout=3000)
                page.wait_for_timeout(500)
        except Exception:
            pass
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(500)


def _ensure_reviews_loaded(page, timeout_s: float = 20):
    try:
        loc = page.locator("#customer-reviews_feature_div")
        if loc.count():
            loc.first.scroll_into_view_if_needed(timeout=4000)
    except Exception:
        pass

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if page.locator('#localTopReviewsList [data-hook="review"]').count() > 0:
                return
        except Exception:
            pass
        try:
            page.mouse.wheel(0, 700)
        except Exception:
            pass
        page.wait_for_timeout(700)


def _looks_blocked(page) -> bool:
    try:
        if page.locator("#captchacharacters").count() > 0:
            return True
        title = (page.title() or "").lower()
        return "robot check" in title or "captcha" in title
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# public entrypoints
# --------------------------------------------------------------------------- #
def scrape(
    url: str,
    *,
    headful: bool = False,
    use_us_zip: bool = False,
    wait_factor: float = 1.0,
    proxy: str | None = None,
) -> dict:
    started = time.time()
    request_id = uuid.uuid4().hex[:24]
    asin = extract_asin(url)

    with sync_playwright() as p:
        launch_kwargs: dict = {
            "headless": not headful,
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
            ],
        }
        if proxy:
            launch_kwargs["proxy"] = {"server": proxy}

        browser = p.chromium.launch(**launch_kwargs)
        context = browser.new_context(
            user_agent=DEFAULT_UA,
            viewport={"width": 1440, "height": 900},
            locale="en-US",
            timezone_id="America/New_York",
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        context.set_default_timeout(15000)
        page = context.new_page()

        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(int(1200 * wait_factor))

        if _looks_blocked(page):
            browser.close()
            raise RuntimeError(
                "Blocked by Amazon (captcha / robot check). "
                "Use a residential proxy, slow down, or use the official API."
            )

        _dismiss_overlays(page)
        if use_us_zip:
            _set_us_zip(page)

        try:
            page.wait_for_selector("#productTitle", timeout=15000)
        except PWTimeout:
            pass
        page.wait_for_timeout(int(1000 * wait_factor))

        # trigger all lazy sections
        _autoscroll(page, max_steps=int(45 * wait_factor))
        _scroll_to_lazy_sections(page)
        _ensure_reviews_loaded(page)
        _autoscroll(page, max_steps=int(15 * wait_factor), pause=0.25)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(int(800 * wait_factor))

        product = parse_product_page(page, url)

        browser.close()

    elapsed = round(time.time() - started, 2)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    return {
        "search_metadata": {
            "id": request_id,
            "status": "Success",
            "json_endpoint": None,
            "markdown_endpoint": None,
            "created_at": now,
            "processed_at": now,
            "amazon_product_url": url,
            "raw_html_file": None,
            "total_time_taken": elapsed,
        },
        "search_parameters": {
            "engine": "amazon_product",
            "asin": asin,
            "amazon_domain": "amazon.com",
            "device": "desktop",
        },
        "product_results": product,
    }


def parse_saved_html(html_path: str, url: str) -> dict:
    """Offline mode — parse a previously saved HTML file (no network)."""
    with open(html_path, "r", encoding="utf-8", errors="ignore") as f:
        html = f.read()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        # disable network so nothing external breaks the parse
        page.route("**/*", lambda route: route.abort())
        page.set_content(html, wait_until="domcontentloaded")
        result = parse_product_page(page, url)
        browser.close()

    return {
        "search_metadata": {
            "id": uuid.uuid4().hex[:24],
            "status": "Success",
            "amazon_product_url": url,
            "total_time_taken": 0,
        },
        "search_parameters": {
            "engine": "amazon_product",
            "asin": extract_asin(url),
            "amazon_domain": "amazon.com",
            "device": "desktop",
        },
        "product_results": result,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Generic Amazon product scraper.")
    ap.add_argument("url", help="https://www.amazon.com/dp/ASIN")
    ap.add_argument("-o", "--out", default="product.json")
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--us-zip", action="store_true",
                    help="try setting a US delivery ZIP so price/stock are populated")
    ap.add_argument("--wait-factor", type=float, default=1.0,
                    help="multiply all wait times (2.0 for slower networks)")
    ap.add_argument("--proxy", default=None, help="http://user:pass@host:port")
    ap.add_argument("--from-html", default=None,
                    help="parse a saved HTML file instead of fetching")
    args = ap.parse_args()

    if args.from_html:
        result = parse_saved_html(args.from_html, args.url)
    else:
        result = scrape(
            args.url,
            headful=args.headful,
            use_us_zip=args.us_zip,
            wait_factor=args.wait_factor,
            proxy=args.proxy,
        )

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    pr = result["product_results"]
    print(f"saved {args.out}")
    print(f"  title       : {pr['title']}")
    print(f"  price       : {pr['price']}")
    print(f"  rating      : {pr['rating']} ({pr['reviews']} reviews)")
    print(f"  variants    : {[v['title'] for v in pr['variants']]}")
    print(f"  combos      : {len(pr['variant_combinations'])}")
    print(f"  details keys: {len(pr['product_details'])}")
    print(f"  top reviews : {len(pr['reviews_information']['top_reviews'])}")


if __name__ == "__main__":
    main()