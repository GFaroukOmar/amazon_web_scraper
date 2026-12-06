"""
scraper/search.py
Amazon SERP parser for the `search` job type.

Each result card is extracted in a single JS `evaluate()` call — that
eliminates every Playwright selector timeout (30s per miss by default)
and lets one malformed card be skipped without killing the page.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import quote, urljoin

from playwright.async_api import Page

from .extractors import BASE, ASIN_RE, clean
from ..log import log


# One evaluate() per card — resilient to missing fields and DOM races.
_CARD_JS = r"""
(el) => {
    const txt = (n) => (n && n.textContent ? n.textContent.trim() : null);
    const at  = (n, a) => (n ? n.getAttribute(a) : null);

    const asin = el.getAttribute('data-asin') || '';

    // Title
    const titleEl = el.querySelector('h2 a span')
                 || el.querySelector('h2 span')
                 || el.querySelector('h2');
    const title = txt(titleEl);

    // Link — try several shapes, take the first that has /dp/
    let linkEl = el.querySelector('h2 a[href*="/dp/"]');
    if (!linkEl) linkEl = el.querySelector('a.a-link-normal[href*="/dp/"]');
    if (!linkEl) linkEl = el.querySelector('a[href*="/dp/"]');
    const href = linkEl ? (linkEl.getAttribute('href') || '') : '';

    // Thumbnail
    const thumb = at(el.querySelector('img.s-image'), 'src');

    // Price (skip strikethrough / "was" price)
    const price = txt(el.querySelector('.a-price:not(.a-text-price) .a-offscreen'))
               || txt(el.querySelector('.a-price .a-offscreen'));

    // Rating
    let rating = null;
    const ratingTxt = txt(el.querySelector('.a-icon-alt'));
    if (ratingTxt) {
        const m = ratingTxt.match(/([\d.]+)/);
        if (m) rating = parseFloat(m[1]);
    }

    // Review count
    const reviews = txt(el.querySelector('span.a-size-base.s-underline-text'))
                 || at(el.querySelector('[aria-label$="ratings"]'), 'aria-label')
                 || at(el.querySelector('[aria-label$="reviews"]'), 'aria-label');

    // Badges
    const sponsored = !!el.querySelector(
        '.puis-sponsored-label-text, [aria-label="Sponsored"]'
    );
    const prime = !!el.querySelector(
        '.a-icon-prime, [aria-label="Amazon Prime"]'
    );

    return { asin, title, href, thumb, price, rating, reviews, sponsored, prime };
}
"""


async def parse_search_results(page: Page, limit: int = 10) -> list[dict]:
    results: list[dict] = []
    seen: set[str] = set()

    cards = await page.locator('[data-component-type="s-search-result"]').all()
    log("PARSE", f"search cards_found={len(cards)} limit={limit}")

    skipped = 0

    for idx, card in enumerate(cards):
        try:
            data = await card.evaluate(_CARD_JS)
        except Exception as e:
            # element detached / page navigated — skip this one, keep going
            skipped += 1
            log("PARSE", f"search card[{idx}] eval_ERR {type(e).__name__}: {e}")
            continue

        asin = (data.get("asin") or "").strip()
        if not asin or asin in seen:
            skipped += 1
            continue
        seen.add(asin)

        href = data.get("href") or ""
        m = ASIN_RE.search(href)
        if m:
            asin = m.group(1)

        url = urljoin(BASE, href) if href else f"{BASE}/dp/{asin}/"

        results.append({
            "position": len(results) + 1,
            "asin": asin,
            "title": clean(data.get("title")),
            "link": url,
            "link_clean": f"{BASE}/dp/{asin}/",
            "thumbnail": data.get("thumb"),
            "price": clean(data.get("price")),
            "rating": data.get("rating"),
            "reviews": clean(data.get("reviews")),
            "sponsored": bool(data.get("sponsored")),
            "prime": bool(data.get("prime")),
        })

        if len(results) >= limit:
            break

    log("PARSE", f"search kept={len(results)} skipped={skipped}")
    return results


async def search_url(query: str, offset: int = 0) -> str:
    return f"{BASE}/s?k={quote(query)}&start={offset}"