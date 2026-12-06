import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .config import DB_PATH

CURRENT_SCHEMA_VERSION = 3


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


# --------------------------------------------------------------------------- #
# schema
# --------------------------------------------------------------------------- #
def init_db() -> None:
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id             TEXT PRIMARY KEY,
                type           TEXT NOT NULL,
                params         TEXT NOT NULL,
                status         TEXT NOT NULL DEFAULT 'queued',
                result         TEXT,
                error          TEXT,
                schema_version INTEGER NOT NULL DEFAULT 1,
                duration_seconds REAL,
                created_at     TEXT NOT NULL,
                updated_at     TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS products (
                asin           TEXT PRIMARY KEY,
                title          TEXT,
                brand          TEXT,
                url            TEXT,
                image          TEXT,
                price          TEXT,
                extracted_price REAL,
                currency       TEXT,
                rating         REAL,
                reviews        INTEGER,
                stock          TEXT,
                categories     TEXT,
                product_details TEXT,
                about_item     TEXT,
                variants       TEXT,
                variant_combinations TEXT,
                bought_together TEXT,
                related_products TEXT,
                videos         TEXT,
                coupons        TEXT,
                promotions     TEXT,
                offers         TEXT,
                sustainability TEXT,
                aplus_content  TEXT,
                item_ingredients TEXT,
                reviews_information TEXT,
                raw            TEXT,
                first_seen_at  TEXT NOT NULL,
                last_seen_at   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS job_products (
                job_id     TEXT NOT NULL,
                asin       TEXT NOT NULL,
                status     TEXT NOT NULL DEFAULT 'queued',
                error      TEXT,
                result     TEXT,
                html_path  TEXT,
                json_path  TEXT,
                duration_seconds REAL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (job_id, asin),
                FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE,
                FOREIGN KEY (asin)   REFERENCES products(asin) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS product_html (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id        TEXT NOT NULL,
                asin          TEXT NOT NULL,
                path          TEXT,
                html          BLOB,
                bytes         INTEGER,
                created_at    TEXT NOT NULL,
                FOREIGN KEY (job_id, asin) REFERENCES job_products(job_id, asin) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS product_reviews (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id        TEXT NOT NULL,
                asin          TEXT NOT NULL,
                position      INTEGER NOT NULL,
                rating        REAL,
                title         TEXT,
                author        TEXT,
                date          TEXT,
                date_raw      TEXT,
                body          TEXT,
                verified_purchase INTEGER NOT NULL DEFAULT 0,
                helpful_votes INTEGER,
                helpful_votes_text TEXT,
                variant       TEXT,
                images        TEXT,
                videos        TEXT,
                created_at    TEXT NOT NULL,
                FOREIGN KEY (job_id, asin) REFERENCES job_products(job_id, asin) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_jp_asin ON job_products(asin);
            CREATE INDEX IF NOT EXISTS idx_jp_job  ON job_products(job_id);
            CREATE INDEX IF NOT EXISTS idx_rev_jp  ON product_reviews(job_id, asin);
            CREATE INDEX IF NOT EXISTS idx_jobs_status  ON jobs(status);
            CREATE INDEX IF NOT EXISTS idx_jobs_type    ON jobs(type);
            CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);
            CREATE INDEX IF NOT EXISTS idx_prod_brand   ON products(brand);
            CREATE INDEX IF NOT EXISTS idx_prod_seen    ON products(last_seen_at);
            """
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        if "schema_version" not in cols:
            conn.execute(
                "ALTER TABLE jobs ADD COLUMN schema_version INTEGER NOT NULL DEFAULT 1"
            )
        jp_cols = {r[1] for r in conn.execute("PRAGMA table_info(job_products)").fetchall()}
        if "duration_seconds" not in jp_cols:
            conn.execute("ALTER TABLE job_products ADD COLUMN duration_seconds REAL")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        if "schema_version" not in cols:
            conn.execute(
                "ALTER TABLE jobs ADD COLUMN schema_version INTEGER NOT NULL DEFAULT 1"
            )
        jp_cols = {r[1] for r in conn.execute("PRAGMA table_info(job_products)").fetchall()}
        if "duration_seconds" not in jp_cols:
            conn.execute("ALTER TABLE job_products ADD COLUMN duration_seconds REAL")

        # 👇 NEW: backfill jobs.duration_seconds for existing DBs
        job_cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        if "duration_seconds" not in job_cols:
            conn.execute("ALTER TABLE jobs ADD COLUMN duration_seconds REAL")

        conn.commit()
        conn.commit()


# --------------------------------------------------------------------------- #
# jobs
# --------------------------------------------------------------------------- #
def create_job(
    job_type: str,
    params: Dict[str, Any],
    asins: List[str],
) -> str:
    """
    Create a job row. For product jobs, also create one job_products row per
    ASIN plus a stub row in `products` (so the FK exists).

    `asins` may be empty for search jobs.
    """
    asins = list(dict.fromkeys(a for a in asins if a))
    if job_type == "product" and not asins:
        raise ValueError("product job requires at least one ASIN")

    job_id = str(uuid.uuid4())
    now = _now()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO jobs (id, type, params, status, schema_version, created_at, updated_at) "
            "VALUES (?, ?, ?, 'queued', ?, ?, ?)",
            (job_id, job_type, json.dumps(params), CURRENT_SCHEMA_VERSION, now, now),
        )
        for asin in asins:
            conn.execute(
                "INSERT OR IGNORE INTO products (asin, first_seen_at, last_seen_at) "
                "VALUES (?, ?, ?)",
                (asin, now, now),
            )
            conn.execute(
                "INSERT INTO job_products (job_id, asin, status, created_at, updated_at) "
                "VALUES (?, ?, 'queued', ?, ?)",
                (job_id, asin, now, now),
            )
        conn.commit()
    return job_id


def set_job_status(job_id: str, status: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now(), job_id),
        )
        conn.commit()


def set_job_error(job_id: str, error: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'failed', error = ?, updated_at = ? WHERE id = ?",
            (error, _now(), job_id),
        )
        conn.commit()


def finish_job(job_id: str) -> None:
    """
    Aggregate job_products.status → jobs.status
    AND sum per-product durations into jobs.duration_seconds.
    """
    with _connect() as conn:
        rows = conn.execute(
            "SELECT status, duration_seconds FROM job_products WHERE job_id = ?",
            (job_id,),
        ).fetchall()

        statuses = {r["status"] for r in rows}
        if not statuses:
            final = "failed"
        elif statuses == {"completed"}:
            final = "completed"
        elif statuses <= {"completed", "failed"}:
            final = "partial" if "completed" in statuses else "failed"
        else:
            final = "running"

        durations = [r["duration_seconds"] for r in rows if r["duration_seconds"] is not None]
        total_duration = round(sum(durations), 2) if durations else None

        conn.execute(
            "UPDATE jobs SET status = ?, duration_seconds = ?, updated_at = ? WHERE id = ?",
            (final, total_duration, _now(), job_id),
        )
        conn.commit()

def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        job = dict(row)
        job["params"] = json.loads(job["params"])
        job["result"] = json.loads(job["result"]) if job["result"] else None

        products_rows = conn.execute(
            "SELECT * FROM job_products WHERE job_id = ? ORDER BY created_at",
            (job_id,),
        ).fetchall()
        job["products"] = []
        for r in products_rows:
            entry = dict(r)
            entry["result"] = json.loads(entry["result"]) if entry["result"] else None
            job["products"].append(entry)
        return job


# --------------------------------------------------------------------------- #
# job_products
# --------------------------------------------------------------------------- #
def set_job_product_status(
    job_id: str,
    asin: str,
    status: str,
    error: Optional[str] = None,
) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE job_products SET status = ?, error = ?, updated_at = ? "
            "WHERE job_id = ? AND asin = ?",
            (status, error, _now(), job_id, asin),
        )
        conn.commit()

def save_job_product_result(
    job_id: str,
    asin: str,
    product_results: Dict[str, Any],
    reviews: List[Dict[str, Any]],
    html_path: Optional[str] = None,
    json_path: Optional[str] = None,
    html_bytes: Optional[bytes] = None,
    duration_seconds: Optional[float] = None,
) -> None:
    """Persist one product's scrape snapshot for this job."""
    now = _now()
    pr = product_results
    full_response = {"product_results": pr, "reviews": reviews}

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO products (
                asin, title, brand, url, image, price, extracted_price,
                rating, reviews, stock,
                categories, product_details, about_item,
                variants, variant_combinations, bought_together,
                related_products, videos, coupons, promotions, offers,
                sustainability, aplus_content, item_ingredients,
                reviews_information, raw,
                first_seen_at, last_seen_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?,
                ?, ?
            )
            ON CONFLICT(asin) DO UPDATE SET
                title           = excluded.title,
                brand           = excluded.brand,
                url             = excluded.url,
                image           = excluded.image,
                price           = excluded.price,
                extracted_price = excluded.extracted_price,
                rating          = excluded.rating,
                reviews         = excluded.reviews,
                stock           = excluded.stock,
                categories      = excluded.categories,
                product_details = excluded.product_details,
                about_item      = excluded.about_item,
                variants        = excluded.variants,
                variant_combinations = excluded.variant_combinations,
                bought_together = excluded.bought_together,
                related_products= excluded.related_products,
                videos          = excluded.videos,
                coupons         = excluded.coupons,
                promotions      = excluded.promotions,
                offers          = excluded.offers,
                sustainability  = excluded.sustainability,
                aplus_content   = excluded.aplus_content,
                item_ingredients= excluded.item_ingredients,
                reviews_information = excluded.reviews_information,
                raw             = excluded.raw,
                last_seen_at    = excluded.last_seen_at
            """,
            (
                asin,
                pr.get("title"),
                pr.get("brand"),
                pr.get("link_clean"),
                pr.get("thumbnail"),
                pr.get("price"),
                pr.get("extracted_price"),
                pr.get("rating"),
                pr.get("reviews"),
                pr.get("stock"),
                json.dumps(pr.get("categories") or []),
                json.dumps(pr.get("product_details") or {}),
                json.dumps(pr.get("about_item") or []),
                json.dumps(pr.get("variants") or []),
                json.dumps(pr.get("variant_combinations") or []),
                json.dumps(pr.get("bought_together") or []),
                json.dumps(pr.get("related_products") or []),
                json.dumps(pr.get("videos") or []),
                json.dumps(pr.get("coupons") or []),
                json.dumps(pr.get("promotions") or []),
                json.dumps(pr.get("offers") or []),
                json.dumps(pr.get("sustainability_features")),
                json.dumps(pr.get("aplus_content")),
                json.dumps(pr.get("item_ingredients") or []),
                json.dumps(pr.get("reviews_information") or {}),
                json.dumps(full_response, ensure_ascii=False),
                now, now,
            ),
        )

        conn.execute(
            """
            UPDATE job_products
               SET status = 'completed',
                   error = NULL,
                   result = ?,
                   html_path = ?,
                   json_path = ?,
                   duration_seconds = ?,
                   updated_at = ?
             WHERE job_id = ? AND asin = ?
            """,
            (
                json.dumps(full_response, ensure_ascii=False),
                html_path,
                json_path,
                duration_seconds,
                now,
                job_id,
                asin,
            ),
        )

        if html_path or html_bytes:
            conn.execute(
                "INSERT INTO product_html (job_id, asin, path, html, bytes, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    job_id,
                    asin,
                    html_path,
                    html_bytes if html_bytes is not None else None,
                    len(html_bytes) if html_bytes is not None else None,
                    now,
                ),
            )

        conn.execute(
            "DELETE FROM product_reviews WHERE job_id = ? AND asin = ?",
            (job_id, asin),
        )
        for r in reviews:
            conn.execute(
                """
                INSERT INTO product_reviews (
                    job_id, asin, position, rating, title, author,
                    date, date_raw, body, verified_purchase,
                    helpful_votes, helpful_votes_text, variant,
                    images, videos, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    asin,
                    r.get("position", 0),
                    r.get("rating"),
                    r.get("title"),
                    r.get("author"),
                    r.get("date"),
                    r.get("date_raw"),
                    r.get("body"),
                    1 if r.get("verified_purchase") else 0,
                    r.get("helpful_votes"),
                    r.get("helpful_votes_text"),
                    r.get("variant"),
                    json.dumps(r.get("images") or []),
                    json.dumps(r.get("videos") or []),
                    now,
                ),
            )
        conn.commit()
# --------------------------------------------------------------------------- #
# products (read)
# --------------------------------------------------------------------------- #
def get_product(asin: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM products WHERE asin = ?", (asin,)).fetchone()
        if not row:
            return None
        p = dict(row)
        p["raw"] = json.loads(p["raw"]) if p["raw"] else None

        latest = conn.execute(
            "SELECT duration_seconds FROM job_products "
            "WHERE asin = ? AND status = 'completed' "
            "ORDER BY updated_at DESC LIMIT 1",
            (asin,),
        ).fetchone()
        p["last_duration_seconds"] = latest["duration_seconds"] if latest else None
        return p

def get_product_scrapes(asin: str, limit: int = 20) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM job_products WHERE asin = ? "
            "ORDER BY created_at DESC LIMIT ?",
            (asin, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_product_reviews(job_id: str, asin: str) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM product_reviews WHERE job_id = ? AND asin = ? "
            "ORDER BY position",
            (job_id, asin),
        ).fetchall()
        return [dict(r) for r in rows]


def get_product_html(job_id: str, asin: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM product_html WHERE job_id = ? AND asin = ? "
            "ORDER BY id DESC LIMIT 1",
            (job_id, asin),
        ).fetchone()
        return dict(row) if row else None


# --------------------------------------------------------------------------- #
# listing
# --------------------------------------------------------------------------- #
def list_jobs(
    status: Optional[str] = None,
    type: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM jobs"
    where, params = [], []
    if status:
        where.append("status = ?")
        params.append(status)
    if type:
        where.append("type = ?")
        params.append(type)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with _connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    out = []
    for r in rows:
        job = dict(r)
        job["params"] = json.loads(job["params"])
        job.pop("result", None)  # keep listing responses small
        out.append(job)
    return out


def list_products(
    q: Optional[str] = None,
    brand: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    sql = (
        "SELECT asin, title, brand, url, image, price, extracted_price, "
        "rating, reviews, stock, first_seen_at, last_seen_at "
        "FROM products"
    )
    where, params = [], []
    if q:
        where.append("title LIKE ?")
        params.append(f"%{q}%")
    if brand:
        where.append("LOWER(brand) = LOWER(?)")
        params.append(brand)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY last_seen_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with _connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- #
# legacy aliases (used by search jobs)
# --------------------------------------------------------------------------- #
def set_result(job_id: str, result: Any) -> None:
    """For job types without job_products rows (search jobs)."""
    duration = None
    if isinstance(result, dict):
        duration = (result.get("search_metadata") or {}).get("total_time_taken")
    with _connect() as conn:
        try:
            conn.execute(
                "UPDATE jobs SET status = 'completed', result = ?, "
                "duration_seconds = ?, updated_at = ? WHERE id = ?",
                (json.dumps(result), duration, _now(), job_id),
            )
        except sqlite3.OperationalError:
            # column missing on an old DB — fall back without duration
            conn.execute(
                "UPDATE jobs SET status = 'completed', result = ?, "
                "updated_at = ? WHERE id = ?",
                (json.dumps(result), _now(), job_id),
            )
        conn.commit()

def set_error(job_id: str, error: str) -> None:
    set_job_error(job_id, error)