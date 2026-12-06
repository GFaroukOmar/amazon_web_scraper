import re
from datetime import datetime
from typing import Optional


def parse_price(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"[\d,]+\.?\d*", text.replace(",", ""))
    if not m:
        return None
    try:
        return float(m.group())
    except ValueError:
        return None


def parse_int(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def parse_rating(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"([\d.]+)\s*out of", text)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    # Fallback to plain number
    try:
        return float(text.strip())
    except ValueError:
        return None


def normalize_amazon_date(text: Optional[str]) -> Optional[str]:
    """Convert 'Reviewed in the United States on October 15, 2026' -> '2026-10-15'."""
    if not text:
        return None
    m = re.search(r"on\s+([A-Z][a-z]+ \d{1,2}, \d{4})", text)
    if not m:
        return None
    try:
        dt = datetime.strptime(m.group(1), "%B %d, %Y")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def clean_asin_from_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    m = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", url)
    return m.group(1) if m else None