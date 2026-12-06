import re
from typing import Any, Dict, List
from .utils import parse_rating, parse_int, normalize_amazon_date


async def extract_customers_say(page) -> Dict[str, Any]:
    """
    Parse the "Customers say" insights block on /product-reviews/{ASIN}/.
    Amazon renders:
      - summary paragraph
      - 'Customers liked' topic chips with counts
      - 'Things to consider' topic chips with counts
    Sentiment classification is NOT provided by Amazon — we derive a naive
    'positive' / 'mixed' / 'negative' label from which bucket the topic
    belongs to (liked -> positive, consider -> mixed).
    """
    out: Dict[str, Any] = {"summary": {"text": None, "insights": []}}

    summary_el = await page.query_selector(
        "#cr-product-insights-cards [data-hook='cr-insights-widget-summary'] "
        "#cr-product-insights-cards, "
        "[data-hook='cr-insights-widget-summary'] .a-section.a-spacing-none.a-spacing-top-small"
    )
    if not summary_el:
        summary_el = await page.query_selector(
            "[data-hook='cr-product-insights-widget-summary']"
        )
    if summary_el:
        out["summary"]["text"] = (await summary_el.inner_text()).strip()

    # Topic chips
    async def _topics(section_selector: str, sentiment_label: str) -> List[Dict[str, Any]]:
        chips = await page.query_selector_all(section_selector)
        topics = []
        for chip in chips:
            text = (await chip.inner_text()).strip()
            if not text:
                continue
            m = re.match(r"(.+?)\s*\((\d+)\)", text)
            if m:
                name = m.group(1).strip()
                count = int(m.group(2))
                topics.append({
                    "title": name,
                    "sentiment": sentiment_label,
                    "mentions": {"total": count, "positive": count if sentiment_label == "positive" else 0,
                                 "negative": count if sentiment_label == "mixed" else 0},
                    "summary": None,
                    "examples": [],
                })
        return topics

    liked = await _topics(
        "[data-hook='cr-insights-widget-topics'] [data-hook='cr-insights-widget-topics-tag'], "
        ".cr-insights-widget-topics__tags__tag, "
        "[data-hook='cr-insights-widget-topic-tag']",
        "positive",
    )
    consider = await _topics(
        "[data-hook='cr-insights-widget-negatives'] [data-hook='cr-insights-widget-topics-tag'], "
        ".cr-insights-widget-topics__tags__tag--negative",
        "mixed",
    )
    out["summary"]["insights"] = liked + consider
    return out


async def extract_reviews(page, max_pages: int = 1) -> List[Dict[str, Any]]:
    """Parse reviews on the /product-reviews/{ASIN}/ page."""
    reviews: List[Dict[str, Any]] = []
    blocks = await page.query_selector_all("[data-hook='review']")
    for i, block in enumerate(blocks, 1):
        review: Dict[str, Any] = {"position": i}

        rating_el = await block.query_selector("[data-hook='review-star-rating'], [data-hook='cmps-review-star-rating']")
        if rating_el:
            aria = await rating_el.get_attribute("class") or ""
            alt = await rating_el.inner_text()
            review["rating"] = parse_rating(alt) or _rating_from_class(aria)

        title_el = await block.query_selector("[data-hook='review-title'] span:not(.a-icon-alt)")
        if not title_el:
            title_el = await block.query_selector("[data-hook='review-title']")
        review["title"] = (await title_el.inner_text()).strip() if title_el else None

        author_el = await block.query_selector(".a-profile-name")
        review["author"] = (await author_el.inner_text()).strip() if author_el else None

        date_el = await block.query_selector("[data-hook='review-date']")
        if date_el:
            review["date_raw"] = (await date_el.inner_text()).strip()
            review["date"] = normalize_amazon_date(review["date_raw"])

        body_el = await block.query_selector("[data-hook='review-body']")
        review["body"] = (await body_el.inner_text()).strip() if body_el else None

        # Verified purchase
        review["verified_purchase"] = bool(
            await block.query_selector("[data-hook='avp-badge']")
        )

        # Helpful votes
        helpful_el = await block.query_selector("[data-hook='helpful-vote-statement']")
        if helpful_el:
            txt = (await helpful_el.inner_text()).strip()
            review["helpful_votes_text"] = txt
            review["helpful_votes"] = parse_int(txt)

        # Variant
        variant_el = await block.query_selector("[data-hook='format-strip']")
        review["variant"] = (await variant_el.inner_text()).strip() if variant_el else None

        # Images / videos
        imgs = await block.query_selector_all("[data-hook='review-image-tile']")
        review["images"] = [
            await img.get_attribute("src") for img in imgs
        ]
        vids = await block.query_selector_all("[data-hook='review-video-tile']")
        review["videos"] = [
            await v.get_attribute("href") for v in vids
        ]

        reviews.append(review)
    return reviews


def _rating_from_class(cls: str) -> float | None:
    """Fallback: parse 'a-star-4-5' style classes."""
    m = re.search(r"a-star-(\d)(?:-(\d))?", cls)
    if not m:
        return None
    whole = int(m.group(1))
    frac = int(m.group(2)) if m.group(2) else 0
    return whole + frac / 10