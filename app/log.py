# app/log.py
import os
import threading
from datetime import datetime, timezone

from .config import DATA_DIR

LOG_PATH = os.path.join(DATA_DIR, "scraper.log")
_lock = threading.Lock()


def log(tag: str, msg: str) -> None:
    """Append one line to data/scraper.log (and stdout). Never raises."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"{ts} | {tag:<8} | {msg}\n"
        with _lock:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line)
        print(line, end="")
    except Exception:
        pass