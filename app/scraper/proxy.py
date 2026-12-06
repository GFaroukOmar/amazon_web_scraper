import random
from ..config import PROXIES, HOME_IP_FALLBACK

_proxy_pool = list(PROXIES)
_failed = set()

def get_proxy():
    """Return a healthy proxy dict or None for home IP."""
    available = [p for p in _proxy_pool if p["server"] not in _failed]
    if not available:
        if HOME_IP_FALLBACK:
            return None
        raise RuntimeError("No working proxies and home IP fallback disabled")
    return random.choice(available)

def mark_failed(proxy):
    if proxy:
        _failed.add(proxy["server"])

def mark_ok(proxy):
    if proxy:
        _failed.discard(proxy["server"])