import os
import re
"""
64.137.96.74:6641:iwnucjfm:jexe4ky5r1hh
198.23.243.226:6361:iwnucjfm:jexe4ky5r1hh
38.154.185.97:6370:iwnucjfm:jexe4ky5r1hh
84.247.60.125:6095:iwnucjfm:jexe4ky5r1hh
191.96.254.138:6185:iwnucjfm:jexe4ky5r1hh
198.46.161.42:5092:iwnucjfm:jexe4ky5r1hh
64.137.10.153:5803:iwnucjfm:jexe4ky5r1hh
104.164.49.38:7693:iwnucjfm:jexe4ky5r1hh
23.26.71.145:5628:iwnucjfm:jexe4ky5r1hh
45.38.107.97:6014:iwnucjfm:jexe4ky5r1hh
"""

PROXY_LIST_RAW = """
""".strip().splitlines()


def parse_proxies():
    proxies = []
    for line in PROXY_LIST_RAW:
        parts = line.strip().split(":")
        if len(parts) == 4:
            host, port, user, pwd = parts
            proxies.append({
                "server": f"http://{host}:{port}",
                "username": user,
                "password": pwd,
            })
    return proxies


PROXIES = parse_proxies()
HOME_IP_FALLBACK = True
HEADLESS = False

# ---- scraping timing ----

# How the page is considered "loaded" by Playwright:
#   "commit" | "domcontentloaded" | "load" | "networkidle"
GOTO_WAIT_UNTIL = "domcontentloaded"
GOTO_TIMEOUT_MS = 60000
# Seconds to wait after reaching the bottom of the page (lazy content settles).
PAGE_SETTLE_SECONDS = 0.2
# Max scroll steps before giving up on reaching the footer.
SCROLL_MAX_STEPS = 20
# Pause between scroll steps (small; keeps lazy loading happy).
SCROLL_PAUSE = 0.25

# ---- paths ----
_BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(_BASE, "data")
PRODUCTS_HTML_DIR = os.path.join(DATA_DIR, "products")
PRODUCTS_JSON_DIR = os.path.join(DATA_DIR, "json")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
DB_PATH = os.path.join(_BASE, "jobs.db")

# ---- persistence toggles ----
SAVE_HTML = True            # archive raw HTML per scrape
SAVE_JSON = True            # write a {asin}.json per scrape next to the HTML
SAVE_HTML_TO_DB = False     # if True, also store html bytes inside product_html.html


def ensure_dirs() -> None:
    for p in (DATA_DIR, PRODUCTS_HTML_DIR, PRODUCTS_JSON_DIR, SESSIONS_DIR):
        os.makedirs(p, exist_ok=True)


def proxy_slug(proxy: dict | None) -> str:
    """(unchanged — see previous reply)"""
    if not proxy:
        return "home-ip"
    server = proxy.get("server", "")
    host_port = re.sub(r"^https?://", "", server)
    m = re.match(r"^([\d.]+):(\d+)$", host_port)
    if not m:
        return re.sub(r"[^a-zA-Z0-9]+", "-", host_port).strip("-").lower() or "unknown"
    raw = f"{m.group(1)}.{m.group(2)}"
    trans = str.maketrans(
        {"0": "f", "1": "a", "2": "b", "3": "c", "4": "d",
         "5": "e", "6": "g", "7": "h", "8": "i", "9": "j", ".": "-"}
    )
    return raw.translate(trans)