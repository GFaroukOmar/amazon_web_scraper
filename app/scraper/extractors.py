"""
scraper/extractors.py

Async product-page extractors.
Nothing is hardcoded per product:
  * product_details  ← every label on the page, normalised to snake_case
  * variants         ← every `inline-twister-row-<dimension>` on the page
  * variant combos   ← read from the page's own `dataToReturn` JSON
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse, parse_qs

from playwright.async_api import Page, Locator

BASE = "https://www.amazon.com"
ASIN_RE = re.compile(r"/(?:dp|gp/product|product-reviews)/([A-Z0-9]{10})")
BIDI = dict.fromkeys(map(ord, "\u200e\u200f\u2066\u2067\u2068\u2069\ufeff"), None)


# --------------------------------------------------------------------------- #
# low level
# --------------------------------------------------------------------------- #
def clean(s: Optional[str]) -> Optional[str]:
    if s is None:
        return None
    s = s.translate(BIDI)
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


async def _count(loc: Locator) -> int:
    try:
        return await loc.count()
    except Exception:
        return 0


async def _text(loc: Locator) -> Optional[str]:
    try:
        if await loc.count() == 0:
            return None
        return clean(await loc.first.inner_text())
    except Exception:
        return None


async def _attr(loc: Locator, name: str) -> Optional[str]:
    try:
        if await loc.count() == 0:
            return None
        return await loc.first.get_attribute(name)
    except Exception:
        return None


async def _all_text(loc: Locator) -> list[str]:
    out: list[str] = []
    try:
        for el in await loc.all():
            t = clean(await el.inner_text())
            if t:
                out.append(t)
    except Exception:
        pass
    return out


def normalize_key(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_")


def _dim_key(dim: str) -> str:
    return dim[:-5] if dim.endswith("_name") else dim


def _to_float(s: Optional[str]) -> Optional[float]:
    if not s:
        return None
    m = re.search(r"[\d.,]+", s)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def extract_asin(url: str) -> Optional[str]:
    m = ASIN_RE.search(url)
    if m:
        return m.group(1)
    qs = parse_qs(urlparse(url).query)
    return (qs.get("asin") or [None])[0]


# --------------------------------------------------------------------------- #
# breadcrumbs
# --------------------------------------------------------------------------- #
async def parse_breadcrumbs(page: Page) -> list[dict]:
    out: list[dict] = []
    for i, a in enumerate(
        await page.locator("#wayfinding-breadcrumbs_feature_div ul li a").all(), 1
    ):
        href = await a.get_attribute("href") or ""
        node = (parse_qs(urlparse(href).query).get("node") or [None])[0]
        out.append({
            "position": i,
            "name": clean(await a.inner_text()),
            "link": urljoin(BASE, href) if href else None,
            "node": node,
            "serpapi_link": (
                "https://serpapi.com/search.json?amazon_domain=amazon.com"
                f"&device=desktop&engine=amazon&node={node}"
            ) if node else None,
        })
    return out


# --------------------------------------------------------------------------- #
# header fields
# --------------------------------------------------------------------------- #
async def parse_title(page: Page) -> Optional[str]:
    return await _text(page.locator("#productTitle"))


async def parse_brand(page: Page) -> Optional[str]:
    raw = await _text(page.locator("#bylineInfo"))
    if not raw:
        return None
    m = re.match(r"(?:Brand|Visit the)\s*[:\s]\s*(.+)", raw, re.I)
    return (m.group(1) if m else raw).strip() or None


async def parse_rating(page: Page) -> Optional[float]:
    t = await _attr(page.locator("#acrPopover"), "title")
    if not t:
        return None
    m = re.search(r"([\d.]+)", t)
    return float(m.group(1)) if m else None


async def parse_review_count(page: Page) -> Optional[int]:
    t = await _text(page.locator("#acrCustomerReviewText"))
    if not t:
        return None
    d = re.sub(r"[^\d]", "", t)
    return int(d) if d else None


async def parse_bought_last_month(page: Page) -> Optional[str]:
    for sel in ("#socialProofingAsinFaceout_feature_div",
                "#socialProofingBadge_feature_div"):
        t = await _text(page.locator(sel))
        if t and "bought" in t.lower():
            return t
    center = await _text(page.locator("#centerCol")) or ""
    m = re.search(r"([\d.,]+\s*[KMB]?\+?)\s+bought in past (month|week)", center)
    return f"{m.group(1)} bought in past {m.group(2)}" if m else None


async def parse_prime(page: Page) -> bool:
    if await _count(page.locator("#prime-badge, .prime-badge, #primeBadge_feature_div")):
        return True
    delivery = await _text(page.locator("#mir-layout-DELIVERY_BLOCK"))
    if delivery and "prime" in delivery.lower():
        return True
    return False


# --------------------------------------------------------------------------- #
# tags / badges
# --------------------------------------------------------------------------- #
async def parse_tags(page: Page) -> list[str]:
    tags: list[str] = []
    for el in await page.locator("#nic-diet-type-logos-wrapper .a-size-base").all():
        t = clean(await el.inner_text())
        if t and t.lower() != "diet type" and t not in tags:
            tags.append(t)

    for tr in await page.locator("#productOverview_feature_div tr").all():
        tds = await tr.locator("td").all()
        if len(tds) < 2:
            continue
        label = clean(await tds[0].inner_text())
        if not label or label.lower().rstrip(":") != "diet type":
            continue
        value = clean(await tds[1].inner_text())
        for part in re.split(r"[,/]", value or ""):
            p = clean(part)
            if p and p not in tags:
                tags.append(p)
    return tags


async def parse_badges(page: Page) -> list[str]:
    badges: list[str] = []
    ac = await _text(page.locator("#acBadge_feature_div"))
    if ac and "choice" in ac.lower():
        badges.append("Amazon's Choice")
    zeit = await _text(page.locator("#zeitgeistBadge_feature_div"))
    if zeit and "best seller" in zeit.lower():
        badges.append("Best Seller")
    return badges


# --------------------------------------------------------------------------- #
# price
# --------------------------------------------------------------------------- #
async def parse_price(page: Page) -> dict:
    price_str: Optional[str] = None
    container_text = ""

    for sel in ("#corePriceDisplay_desktop_feature_div", "#corePrice_feature_div",
                "#apex_desktop", "#price_inside_buybox", "#price"):
        loc = page.locator(sel)
        if await _count(loc) == 0:
            continue
        container_text += " " + (await _text(loc) or "")
        for psel in (".priceToPay .a-offscreen",
                     ".a-price:not(.a-text-price) .a-offscreen",
                     ".a-price .a-offscreen"):
            p = await _text(loc.locator(psel))
            if p and re.search(r"\d", p):
                price_str = p
                break
        if price_str:
            break

    discount: Optional[str] = None
    for sel in ("#corePriceDisplay_desktop_feature_div .savingPriceOverride",
                ".savingsPercentage", ".reinventPriceSavingsPercentageMargin"):
        t = await _text(page.locator(sel))
        if t and "%" in t:
            discount = t if t.startswith("-") else "-" + t.lstrip("-")
            break
    if not discount:
        m = re.search(r"-\s*(\d+)%", container_text)
        if m:
            discount = f"-{m.group(1)}%"

    price_unit = None
    m = re.search(r"\(\s*\$?([\d.,]+)\s*/\s*([A-Za-z ]+?)\s*\)", container_text)
    if m:
        price_unit = f"${m.group(1)} / {m.group(2).strip().lower()}"

    return {
        "price": price_str,
        "extracted_price": _to_float(price_str),
        "price_unit": price_unit,
        "discount": discount,
    }


# --------------------------------------------------------------------------- #
# stock / delivery / coupons
# --------------------------------------------------------------------------- #
async def parse_stock(page: Page) -> Optional[str]:
    for sel in ("#availability .primary-availability-message",
                "#availability", "#outOfStock"):
        t = await _text(page.locator(sel))
        if t:
            return t
    return None


async def parse_delivery(page: Page) -> list[str]:
    for sel in ("#mir-layout-DELIVERY_BLOCK", "#deliveryBlockMessage",
                "#dynamicDeliveryMessage", "#deliveryMessageMirId",
                "#fast-track", "#deliveryBlock_feature_div"):
        loc = page.locator(sel)
        if await _count(loc) == 0:
            continue
        try:
            raw = await loc.first.inner_text()
        except Exception:
            continue
        lines = [clean(x) for x in raw.split("\n")]
        lines = [x for x in lines if x]
        if lines:
            return lines
    return []


async def parse_coupons_promotions(page: Page):
    coupons: list[str] = []
    for el in await page.locator(
        "#couponBadge, .couponLabel, #couponFeature, #promoPriceBlockMessage_feature_div"
    ).all():
        t = clean(await el.inner_text())
        if t and t not in coupons:
            coupons.append(t)

    promotions: list[str] = []
    for sel in ("#applicablePromotionList li",
                "#promoPriceBlockMessage_feature_div li",
                "#promotions_feature_div li"):
        for el in await page.locator(sel).all():
            t = clean(await el.inner_text())
            if t and t not in promotions:
                promotions.append(t)

    offers: list[str] = []
    for sel in ("#applicablePromotionList", "#promotions_feature_div",
                "#promoPriceBlockMessage_feature_div"):
        t = await _text(page.locator(sel))
        if t and t not in offers:
            offers.append(t)

    save_with_coupon = next(
        (c for c in coupons if "coupon" in c.lower() or "save" in c.lower()), None
    )
    return coupons, promotions, offers, save_with_coupon


# --------------------------------------------------------------------------- #
# about / description / ingredients
# --------------------------------------------------------------------------- #
async def parse_feature_bullets(page: Page) -> list[str]:
    bullets: list[str] = []
    for li in await page.locator("#feature-bullets ul li").all():
        t = await _text(li.locator("span.a-list-item")) or clean(await li.inner_text())
        if not t or t.lower() in ("show more", "show less"):
            continue
        if t not in bullets:
            bullets.append(t)
    return bullets


async def parse_description(page: Page) -> Optional[str]:
    loc = page.locator("#productDescription")
    if await _count(loc) == 0:
        return None
    try:
        raw = await loc.first.inner_text()
    except Exception:
        return None
    lines = [clean(x) for x in raw.split("\n")]
    lines = [x for x in lines if x]
    return " ".join(lines) if lines else None


async def parse_ingredients(page: Page) -> list[str]:
    out: list[str] = []
    t = await _text(page.locator("#nic-ingredients-content"))
    if t:
        out.append(t)

    for block in await page.locator(
        "#important-information .content, #importantInformation .content, "
        "#importantInformation_feature_div .content"
    ).all():
        label = await _text(block.locator(".a-text-bold"))
        if not label or label.rstrip(":").strip().lower() != "ingredients":
            continue
        full = clean(await block.inner_text())
        if not full:
            continue
        value = full.replace(label, "", 1).strip(" :")
        if value and value not in out:
            out.append(value)
    return out


# --------------------------------------------------------------------------- #
# images
# --------------------------------------------------------------------------- #
def _color_images_from_html(html: str) -> list[dict]:
    if not html:
        return []
    m = re.search(
        r"'colorImages':\s*\{\s*'initial':\s*A\.\$\.parseJSON\('(\[.*?\])'\)",
        html, re.S,
    )
    if not m:
        return []
    try:
        return json.loads(m.group(1))
    except Exception:
        return []


async def parse_images(page: Page, page_html: str = "") -> dict:
    main = (
        await _attr(page.locator("#landingImage"), "data-old-hires")
        or await _attr(page.locator("#landingImage"), "src")
    )
    thumbs: list[str] = []
    for img in await page.locator("#altImages li img").all():
        src = await img.get_attribute("src") or ""
        m = re.search(r"/I/([^._]+)", src)
        if m:
            hi = f"https://m.media-amazon.com/images/I/{m.group(1)}._SL1500_.jpg"
            if hi not in thumbs:
                thumbs.append(hi)

    for ci in _color_images_from_html(page_html):
        hi = ci.get("hiRes")
        if hi and hi not in thumbs:
            thumbs.append(hi)

    if not main and thumbs:
        main = thumbs[0]

    return {
        "main": main,
        "thumbnail": thumbs[0] if thumbs else main,
        "thumbnails": thumbs,
    }

# --------------------------------------------------------------------------- #
# variants  (fully dynamic dimension names)
# --------------------------------------------------------------------------- #
async def parse_variants(page: Page) -> tuple[list[dict], set[str]]:
    variants: list[dict] = []
    unavailable: set[str] = set()

    for row in await page.locator('div[id^="inline-twister-row-"]').all():
        key = (await row.get_attribute("id") or "").replace("inline-twister-row-", "")
        if not key:
            continue

        label = await _text(row.locator(".dimension-text span.a-color-secondary"))
        label = (label or key.replace("_", " ").title()).rstrip(":").strip()

        items: list[dict] = []
        seen: set[str] = set()
        for li in await row.locator("li[data-asin]").all():
            a = await li.get_attribute("data-asin")
            if not a or a in seen:
                continue
            seen.add(a)

            name = await _text(li.locator(".swatch-title-text-display"))
            selected = (await li.get_attribute("data-initiallyselected") or "").lower() == "true"
            is_unavail = (await li.get_attribute("data-initiallyunavailable") or "").lower() == "true"
            if is_unavail:
                unavailable.add(a)

            img_src = None
            img = li.locator("img").first
            if await _count(img):
                img_src = await img.get_attribute("src")

            items.append({
                "position": len(items) + 1,
                "asin": a,
                "name": name,
                "image": img_src,
                "selected": selected,
            })

        if items:
            variants.append({"title": label, "items": items})

    return variants, unavailable


def _twister_data_from_html(html: str) -> Optional[dict]:
    if not html:
        return None
    m = re.search(r"var dataToReturn\s*=\s*(\{.*?\});\s*return dataToReturn;", html, re.S)
    if not m:
        return None
    raw = re.sub(r",\s*([}\]])", r"\1", m.group(1))
    try:
        return json.loads(raw)
    except Exception:
        return None

async def parse_variant_combinations(
    page: Page, unavailable: set[str], page_html: str = "",
) -> list[dict]:
    tw = _twister_data_from_html(page_html)
    if not tw:
        return []
    dims = tw.get("dimensions") or []
    display = tw.get("dimensionValuesDisplayData") or {}
    if not dims or not display:
        return []

    keys = [_dim_key(d) for d in dims]
    combos: list[dict] = []
    for asin, vals in display.items():
        if not isinstance(vals, list) or len(vals) != len(keys):
            continue
        entry: dict = {"dimensions": dict(zip(keys, vals))}
        if asin in unavailable:
            entry["unavailable"] = True
        else:
            entry["asin"] = asin
        combos.append(entry)
    return combos


# --------------------------------------------------------------------------- #
# product_details  (DYNAMIC — nothing hardcoded)
# --------------------------------------------------------------------------- #
async def _parse_bsr(li: Locator) -> list[dict]:
    full = clean(await li.inner_text()) or ""
    links: dict[str, str] = {}
    for a in await li.locator("ul a").all():
        nm = clean(await a.inner_text())
        href = await a.get_attribute("href")
        if nm and href:
            links[nm] = urljoin(BASE, href)

    out: list[dict] = []
    for m in re.finditer(r"#\s*([\d,]+)\s+in\s+([^#(]+)", full):
        rank = int(m.group(1).replace(",", ""))
        cat = m.group(2).strip().rstrip("(").strip()
        out.append({
            "text": f"#{rank} in {cat}",
            "extracted_rank": rank,
            "link": links.get(cat),
            "link_text": f"See Top 100 in {cat}" if cat else None,
        })
    return out


async def parse_product_details(page: Page) -> dict:
    """
    Reads every label/value pair from the four detail containers Amazon uses
    and normalises the label to snake_case.

    Only 3 labels get special handling because their layout isn't plain K:V:
      Best Sellers Rank, Customer Reviews, Product Dimensions.
    Everything else passes straight through.
    """
    details: dict = {}

    # (1) modern vertical list
    for li in await page.locator("#detailBullets_feature_div > ul > li").all():
        label = await _text(li.locator("span.a-text-bold"))
        if not label:
            continue
        label = label.rstrip(":").strip()
        low = label.lower()

        if low == "best sellers rank":
            details["best_sellers_rank"] = await _parse_bsr(li)
            continue

        full = clean(await li.inner_text()) or ""
        value = full.replace(label, "", 1).strip(" :")
        if not value:
            continue

        if low == "customer reviews":
            m = re.search(r"([\d.]+)\s+out of 5", value)
            if m:
                details.setdefault("rating", float(m.group(1)))
            m = re.search(r"([\d,]+)\s+(?:global\s+)?ratings?", value)
            if m:
                details.setdefault("reviews", int(m.group(1).replace(",", "")))
            continue

        if low == "product dimensions" and ";" in value:
            dims, weight = [x.strip() for x in value.split(";", 1)]
            details["product_dimensions"] = value
            details["item_dimensions"] = dims
            details["item_weight"] = weight
            continue

        details[normalize_key(label)] = value

    # (2) overview table
    for tr in await page.locator("#productOverview_feature_div tr").all():
        tds = await tr.locator("td").all()
        if len(tds) < 2:
            continue
        label = clean(await tds[0].inner_text())
        value = clean(await tds[1].inner_text())
        if not label or not value:
            continue
        details.setdefault(normalize_key(label.rstrip(":")), value)

    # (3) tech spec tables
    for sel in ("#productDetails_techSpec_section_1 tr",
                "#productDetails_detailBullets_sections1 tr",
                "#productDetails_detailBullets_sections2 tr"):
        for tr in await page.locator(sel).all():
            label = await _text(tr.locator("th"))
            value = await _text(tr.locator("td"))
            if not label or not value:
                continue
            details.setdefault(normalize_key(label.rstrip(":")), value)

    return details


# --------------------------------------------------------------------------- #
# purchase options
# --------------------------------------------------------------------------- #
async def parse_purchase_options(
    page: Page, delivery: list[str], stock: Optional[str], price: dict
) -> dict:
    opts: dict = {}
    if price.get("price") or stock:
        features: dict = {}
        shipper = await _text(page.locator("#tabular-buybox .tabular-buybox-text")) \
                  or await _text(page.locator("#merchant-info"))
        if shipper:
            features["shipper_seller"] = {"text": shipper,
                                          "details": {"heading": "Shipper / Seller",
                                                      "content": shipper}}
        opts["buy_new"] = {
            "caption": "One-time purchase",
            "price": price.get("price"),
            "extracted_price": price.get("extracted_price"),
            "price_unit": price.get("price_unit"),
            "delivery": delivery,
            "stock": stock,
            "features": features,
        }

    sns_price = await _text(page.locator("#sns-base-price"))
    if sns_price:
        opts["subscribe_and_save"] = {
            "caption": "Subscribe & Save",
            "price": sns_price,
            "extracted_price": _to_float(sns_price),
            "delivery": delivery,
            "stock": stock,
            "subscription": "No fees. Skip or cancel anytime.",
        }
    return opts


# --------------------------------------------------------------------------- #
# sustainability
# --------------------------------------------------------------------------- #
async def parse_sustainability(page: Page) -> Optional[dict]:
    atf = page.locator("#climatePledgeFriendlyATF_feature_div")
    if await _count(atf) == 0:
        return None
    badge_text = await _text(atf)
    popover = page.locator("#a-popover-CPFBottomSheet-ATF")
    if await _count(popover) == 0:
        return {
            "summary": "This product has sustainability features recognized by trusted certifications.",
            "climate_pledge_friendly": True,
            "badge_text": badge_text,
            "features": [],
        }
    pop_text = await _text(popover) or ""
    m = re.search(r"(This product has sustainability features[^.]*\.)", pop_text)
    summary = m.group(1) if m else (
        "This product has sustainability features recognized by trusted certifications."
    )
    features: list[dict] = []
    for i, exp in enumerate(await popover.locator(".a-expander-container").all(), 1):
        title = await _text(exp.locator(".cpf-dpx-expander-title"))
        if not title:
            continue
        body = await _text(exp.locator(".a-expander-content .a-size-base.a-color-base"))
        certs: list[str] = []
        for pill in await exp.locator(".cpf-dpx-attribute-pill-text .a-size-base").all():
            cname = clean(await pill.inner_text())
            if cname and cname not in certs:
                certs.append(cname)
        features.append({"position": i, "title": title, "text": body,
                         "certified_by": [{"name": c} for c in certs]})
    return {"summary": summary, "climate_pledge_friendly": True,
            "badge_text": badge_text, "features": features}


# --------------------------------------------------------------------------- #
# videos
# --------------------------------------------------------------------------- #
async def parse_videos(page: Page) -> list[dict]:
    videos: list[dict] = []
    seen: set[str] = set()
    for el in await page.locator(
        '#va-related-videos-widget_feature_div div[data-element-id="video-carousel-item"]'
    ).all():
        vid = (await el.get_attribute("data-aci-content-id")
               or await el.get_attribute("data-csa-c-item-id"))
        if not vid or vid in seen:
            continue
        seen.add(vid)
        img = el.locator("img").first
        thumb = None
        if await _count(img):
            thumb = await img.get_attribute("src") or await img.get_attribute("data-src")
        videos.append({
            "position": len(videos) + 1,
            "title": clean(await el.get_attribute("data-title")),
            "link": await el.get_attribute("data-video-url"),
            "thumbnail": thumb,
            "duration": clean(await el.get_attribute("data-duration")),
            "vendor": clean(await el.get_attribute("data-vendor-name")),
            "date": clean(await el.get_attribute("data-video-age")),
            "asin": await el.get_attribute("data-product-asin"),
        })
    return videos


# --------------------------------------------------------------------------- #
# reviews — returns BOTH summary and flat list
# --------------------------------------------------------------------------- #
async def parse_reviews_info(page: Page) -> dict:
    summary_text = await _text(page.locator('[data-testid="overall-summary"]'))
    insights: list[dict] = []

    for tab in await page.locator('[data-testid="aspect-list"] [role="tab"]').all():
        aria = await tab.get_attribute("aria-label") or ""
        m = re.match(
            r"(Positive|Mixed|Negative) aspect,\s*(.+?),\s*([\d,]+)\s*mentions",
            aria, re.I,
        )
        if not m:
            continue
        sentiment = m.group(1).lower()
        title = m.group(2).strip()
        total = int(m.group(3).replace(",", ""))
        pos = neg = None
        panel_summary = None
        examples: list[dict] = []

        panel_id = await tab.get_attribute("aria-controls")
        if panel_id:
            panel = page.locator(f"#{panel_id}")
            panel_summary = await _text(panel.locator('[data-testid="aspect-summary"]'))

            inline = await _text(panel.locator('[data-testid="mentions-inline"]'))
            if inline:
                mm = re.search(
                    r"([\d,]+)\s+customers mention.*?([\d,]+)\s+positive.*?([\d,]+)\s+negative",
                    inline, re.I,
                )
                if mm:
                    total = int(mm.group(1).replace(",", ""))
                    pos = int(mm.group(2).replace(",", ""))
                    neg = int(mm.group(3).replace(",", ""))

            for rm in await panel.locator('a[data-testid="read-more"]').all():
                if len(examples) >= 4:
                    break
                href = await rm.get_attribute("href")
                snippet = clean(await rm.inner_text())
                if snippet:
                    examples.append({
                        "snippet": snippet,
                        "link": urljoin(BASE, href) if href else None,
                    })

        insights.append({
            "title": title,
            "sentiment": sentiment,
            "mentions": {"total": total, "positive": pos, "negative": neg},
            "summary": panel_summary,
            "examples": examples,
        })

    return {"summary": {"text": summary_text, "insights": insights}}


def _parse_review_date(text: str) -> Optional[str]:
    """'Reviewed in the United States on October 9, 2026' → 'October 9, 2026'."""
    if not text:
        return None
    m = re.search(r"on\s+(.+)$", text)
    return m.group(1).strip() if m else text.strip()


def _parse_helpful_count(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = re.search(r"([\d,]+)", text)
    return int(m.group(1).replace(",", "")) if m else None


async def parse_review_cards(page: Page, selector: str) -> list[dict]:
    reviews: list[dict] = []
    for i, rev in enumerate(await page.locator(selector).all(), 1):
        rating_txt = (
            await _text(rev.locator('[data-hook="review-star-rating"] .a-icon-alt'))
            or await _text(rev.locator('i[data-hook="review-star-rating"]'))
        )
        rating = None
        if rating_txt:
            m = re.search(r"([\d.]+)", rating_txt)
            if m:
                rating = float(m.group(1))

        date_txt = await _text(rev.locator('[data-hook="review-date"]'))
        variant = await _text(rev.locator('[data-hook="format-strip"]')) \
                  or await _text(rev.locator('[data-hook="product-variation-attributes"]'))
        body = (
            await _text(rev.locator('[data-hook="review-body"]'))
            or await _text(rev.locator('[data-hook="reviewRichContentContainer"]'))
        )
        helpful_txt = await _text(rev.locator('[data-hook="helpful-vote-statement"]'))

        images: list[str] = []
        for img in await rev.locator('[data-hook="review-image-tile"] img').all():
            src = await img.get_attribute("src")
            if src and src not in images:
                images.append(src)
        for vid in await rev.locator('[data-hook="review-video-tile"] video').all():
            src = await vid.get_attribute("src")
            if src and src not in images:
                images.append(src)

        reviews.append({
            "position": i,
            "rating": rating,
            "title": await _text(rev.locator('[data-hook="reviewTitle"]')),
            "author": await _text(rev.locator(".a-profile-name")),
            "date": _parse_review_date(date_txt) if date_txt else None,
            "date_raw": date_txt,
            "body": body,
            "verified_purchase": await _count(rev.locator('[data-hook="avp-badge"]')) > 0,
            "helpful_votes": _parse_helpful_count(helpful_txt),
            "helpful_votes_text": helpful_txt,
            "variant": variant,
            "images": images,
            "videos": [],
        })
    return reviews


async def parse_top_reviews(page: Page) -> list[dict]:
    return await parse_review_cards(page, '#localTopReviewsList [data-hook="review"]')


# --------------------------------------------------------------------------- #
# related / bought-together
# --------------------------------------------------------------------------- #
async def _parse_carousel(page: Page, sel: str, limit: int = 20) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for card in await page.locator(f"{sel} li.a-carousel-card").all():
        link = card.locator("a[href*='/dp/']").first
        if await _count(link) == 0:
            continue
        href = await link.get_attribute("href") or ""
        m = ASIN_RE.search(href)
        if not m:
            continue
        asin = m.group(1)
        if asin in seen:
            continue
        seen.add(asin)

        img = card.locator("img").first
        title = thumb = None
        if await _count(img):
            title = clean(await img.get_attribute("alt"))
            thumb = await img.get_attribute("src")

        rating = reviews = None
        aria = await _attr(card.locator("a[aria-label*='out of 5 stars']"), "aria-label")
        if aria:
            mm = re.search(r"([\d.]+)\s+out of 5 stars[,\s]*([\d,]*)", aria)
            if mm:
                rating = float(mm.group(1))
                if mm.group(2):
                    reviews = int(mm.group(2).replace(",", ""))

        out.append({
            "position": len(out) + 1,
            "title": title,
            "asin": asin,
            "link": urljoin(BASE, href),
            "link_clean": f"{BASE}/dp/{asin}/",
            "thumbnail": thumb,
            "rating": rating,
            "reviews": reviews,
            "price": await _text(card.locator(".a-price .a-offscreen")),
            "price_unit": await _text(card.locator(".a-size-mini.a-color-base")),
        })
        if len(out) >= limit:
            break
    return out


async def parse_related_products(page: Page) -> list[dict]:
    related: list[dict] = []
    seen: set[str] = set()
    for sel in ("#sims-simsContainer_feature_div_0",
                "#sims-simsContainer_feature_div_1",
                "#sims-consolidated-1_feature_div",
                "#sims-consolidated-2_feature_div",
                "#sims-consolidated-3_feature_div"):
        if await _count(page.locator(sel)) == 0:
            continue
        for item in await _parse_carousel(page, sel):
            if item["asin"] in seen:
                continue
            seen.add(item["asin"])
            item["position"] = len(related) + 1
            related.append(item)
    return related


async def parse_bought_together(page: Page) -> list[dict]:
    for sel in ("#bundleV2_feature_div", "#sims-bundleV2_feature_div"):
        if await _count(page.locator(sel)):
            items = await _parse_carousel(page, sel, limit=10)
            if items:
                return items
    return []


# --------------------------------------------------------------------------- #
# A+ content (extra)
# --------------------------------------------------------------------------- #
async def parse_aplus(page: Page) -> Optional[dict]:
    loc = page.locator("#aplus")
    if await _count(loc) == 0:
        return None
    images: list[str] = []
    for img in await loc.locator("img").all():
        src = await img.get_attribute("src") or await img.get_attribute("data-src")
        if src and src not in images:
            images.append(src)
    return {"text": await _text(loc), "images": images}


# --------------------------------------------------------------------------- #
# top level: ProductResponse-compatible dict
# --------------------------------------------------------------------------- #
async def parse_product_page(page: Page, url: str) -> dict:
    import asyncio
    from ..log import log
    import time as _time

    asin = extract_asin(url)
    _t_all = _time.time()
    log("PARSE", f"asin={asin} === START ===")

    async def _safe(name, coro):
        try:
            return await coro
        except Exception as e:
            log("PARSE", f"asin={asin} {name} ERR {type(e).__name__}: {e}")
            return None

    try:
        page_html = await page.content()
    except Exception:
        page_html = ""

    # -------- phase 1 : everything independent, all at once --------
    _t = _time.time()
    log("PARSE", f"asin={asin} phase1 start")
    (
        price, delivery, stock, variants_result, images,
        coupons_result, details, rating, reviews_count, center_text,
        breadcrumbs, title, badges, brand, bought_last, prime,
        description, about_item, bought_together, related, videos,
        reviews_info, top_reviews, tags, sustainability, ingredients, aplus,
    ) = await asyncio.gather(
        _safe("price",           parse_price(page)),
        _safe("delivery",        parse_delivery(page)),
        _safe("stock",           parse_stock(page)),
        _safe("variants",        parse_variants(page)),
        _safe("images",          parse_images(page, page_html)),
        _safe("coupons",         parse_coupons_promotions(page)),
        _safe("details",         parse_product_details(page)),
        _safe("rating",          parse_rating(page)),
        _safe("review_count",    parse_review_count(page)),
        _safe("center_col",      _text(page.locator("#centerCol"))),
        _safe("breadcrumbs",     parse_breadcrumbs(page)),
        _safe("title",           parse_title(page)),
        _safe("badges",          parse_badges(page)),
        _safe("brand",           parse_brand(page)),
        _safe("bought",          parse_bought_last_month(page)),
        _safe("prime",           parse_prime(page)),
        _safe("description",     parse_description(page)),
        _safe("about_item",      parse_feature_bullets(page)),
        _safe("bought_together", parse_bought_together(page)),
        _safe("related",         parse_related_products(page)),
        _safe("videos",          parse_videos(page)),
        _safe("reviews_info",    parse_reviews_info(page)),
        _safe("top_reviews",     parse_top_reviews(page)),
        _safe("tags",            parse_tags(page)),
        _safe("sustainability",  parse_sustainability(page)),
        _safe("ingredients",     parse_ingredients(page)),
        _safe("aplus",           parse_aplus(page)),
    )
    log("PARSE", f"asin={asin} phase1 done ({_time.time()-_t:.2f}s)")

    variants, unavailable = variants_result or ([], set())
    coupons, promotions, offers, save_with_coupon = (
        coupons_result or ([], [], [], None)
    )
    price = price or {}
    images = images or {"thumbnail": None, "thumbnails": []}
    details = details or {}

    if asin:
        details.setdefault("asin", asin)
    if rating is not None:
        details.setdefault("rating", rating)
    if reviews_count is not None:
        details.setdefault("reviews", reviews_count)

    # -------- phase 2 : the two dependents, in parallel --------
    _t = _time.time()
    log("PARSE", f"asin={asin} phase2 start")
    combos, purchase_options = await asyncio.gather(
        _safe("combos", parse_variant_combinations(page, unavailable, page_html)),
        _safe("purchase_options", parse_purchase_options(page, delivery or [], stock, price)),
    )
    log("PARSE", f"asin={asin} phase2 done ({_time.time()-_t:.2f}s)")

    product_results = {
        "categories": breadcrumbs or [],
        "asin": asin,
        "title": title,
        "link": f"{BASE}/dp/{asin}/" if asin else url,
        "link_clean": f"{BASE}/dp/{asin}/" if asin else url,
        "badges": badges or [],
        "variants": variants,
        "variant_combinations": combos or [],
        "brand": brand,
        "thumbnail": images["thumbnail"],
        "thumbnails": images["thumbnails"],
        "rating": rating,
        "reviews": reviews_count,
        "bought_last_month": bought_last,
        "discount": price.get("discount"),
        "price": price.get("price"),
        "extracted_price": price.get("extracted_price"),
        "price_unit": price.get("price_unit"),
        "prime": bool(prime),
        "delivery": delivery or [],
        "stock": stock,
        "description": description,
    }

    result = {
        "product_results": product_results,
        "purchase_options": purchase_options or {},
        "about_item": about_item or [],
        "bought_together": bought_together or [],
        "related_products": related or [],
        "videos": videos or [],
        "product_details": details,
        "reviews_information": reviews_info or {"summary": {"text": None, "insights": []}},
        "reviews": top_reviews or [],
        "tags": tags or [],
        "coupons": [{"text": c} for c in (coupons or [])],
        "promotions": [{"text": p} for p in (promotions or [])],
        "offers": offers or [],
        "save_with_coupon": save_with_coupon,
        "snap_ebt_eligible": "SNAP EBT" in (center_text or ""),
        "sustainability_features": sustainability,
        "item_ingredients": ingredients or [],
        "aplus_content": aplus,
    }

    log("PARSE", f"asin={asin} === DONE === ({_time.time()-_t_all:.2f}s)")
    return result