from contextlib import asynccontextmanager
from typing import List, Optional, Union

from fastapi import FastAPI, HTTPException, Path, Query
from pydantic import BaseModel, Field, field_validator

from . import db

from .browser import start_browser, stop_browser
from .jobs import start_worker, stop_worker, enqueue
from .config import ensure_dirs
from .scraper.waits import normalize_wait_until

# --------------------------------------------------------------------------- #
# 1. Configuration (in-memory, editable via endpoint)
# --------------------------------------------------------------------------- #
class Config(BaseModel):
    model_config = {"validate_assignment": True}

    zip_code: str = "10001"
    save_html: bool = True
    save_json: bool = True
    wait_until: str = "domcontentloaded"
    goto_timeout_ms: int = 60000
    settle_seconds: float = 0.25
    scroll_max_steps: int = 80
    scroll_pause: float = 0.25

    @field_validator("wait_until", mode="before")
    @classmethod
    def _w(cls, v):
        return normalize_wait_until(v)


class ConfigUpdate(BaseModel):
    """All fields optional — only the ones you send get applied."""
    zip_code: Optional[str] = None
    save_html: Optional[bool] = None
    save_json: Optional[bool] = None
    wait_until: Optional[Union[str, float]] = None   # <-- string OR seconds
    goto_timeout_ms: Optional[int] = None
    settle_seconds: Optional[float] = None
    scroll_max_steps: Optional[int] = None
    scroll_pause: Optional[float] = None


app_config = Config()

VALID_WAIT_UNTIL = {"commit", "domcontentloaded", "load", "networkidle"}
def _normalize_wait_until(v):
    try:
        return normalize_wait_until(v)
    except ValueError as e:
        raise ValueError(str(e))
app_config = Config()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_dirs()
    db.init_db()
    await start_browser()
    await start_worker()
    try:
        yield
    finally:
        await stop_worker()
        await stop_browser()


app = FastAPI(
    title="Amazon Scraper API",
    version="4.1.0",
    description=(
        "A simple service to scrape Amazon product pages. "
        "You give it product IDs (ASINs), it fetches the data and saves it.\n\n"
        "**How to use:**\n"
        "1. (Optional) Change settings via `/config`.\n"
        "2. Start a scrape:\n"
        "   - `GET /scrape/{asin}` → one product\n"
        "   - `POST /scrape` → list of products\n"
        "   - `POST /jobs/search` → search results page\n"
        "3. You get a `job_id` immediately.\n"
        "4. Poll `GET /jobs/{job_id}` for progress.\n"
        "5. Read `GET /products/{asin}` for product data.\n"
        "6. Browse everything with `GET /jobs` and `GET /products`."
    ),
    lifespan=lifespan,
)

from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
# --------------------------------------------------------------------------- #
# 2. Configuration
# --------------------------------------------------------------------------- #
@app.get("/config", tags=["Configuration"], summary="View current settings")
async def get_config():
    """See the current default settings used for every new scrape job."""
    return app_config

@app.get("/config", tags=["Configuration"], summary="View current settings")
async def get_config():
    """See the current default settings used for every new scrape job."""
    return app_config


@app.put("/config", tags=["Configuration"], summary="Update settings")
async def update_config(body: ConfigUpdate):
    """
    Change the default settings. Send only the fields you want to change.

    - `zip_code`: US ZIP code to simulate a location (affects price/stock).
    - `save_html`: Whether to save the raw web page as an HTML file.
    - `save_json`: Whether to save the full data as a JSON file.
    - `wait_until`: Playwright page-load condition: `commit` | `domcontentloaded` | `load` | `networkidle`.
    - `goto_timeout_ms`: Navigation timeout in milliseconds.
    - `settle_seconds`: Seconds to wait after reaching the page bottom before parsing.
    - `scroll_max_steps`: Maximum scroll steps when driving the page to the footer.
    - `scroll_pause`: Seconds to pause between scroll steps.
    """
    data = body.model_dump(exclude_unset=True, exclude_none=True)


    if "goto_timeout_ms" in data and data["goto_timeout_ms"] <= 0:
        raise HTTPException(400, detail="goto_timeout_ms must be > 0")
    if "settle_seconds" in data and data["settle_seconds"] < 0:
        raise HTTPException(400, detail="settle_seconds must be >= 0")
    if "scroll_max_steps" in data and data["scroll_max_steps"] < 1:
        raise HTTPException(400, detail="scroll_max_steps must be >= 1")
    if "scroll_pause" in data and data["scroll_pause"] < 0:
        raise HTTPException(400, detail="scroll_pause must be >= 0")

    for key, value in data.items():
        setattr(app_config, key, value)
    return app_config
# --------------------------------------------------------------------------- #
# 3. Request / response schemas
# --------------------------------------------------------------------------- #
class ProductJobBody(BaseModel):
    asins: List[str] = Field(
        ...,
        min_length=1,
        description="The list of Amazon product IDs (ASINs) to scrape.",
        examples=[["B08P4TW5FD", "B07XYZ1234"]],
    )


class JobResponse(BaseModel):
    job_id: str = Field(..., description="Use this ID to check progress.")
    status: str = Field(..., description="Always starts as 'queued'.")


class SearchJobResponse(BaseModel):
    job_id: str
    status: str



# --------------------------------------------------------------------------- #
# 2b. Browser management (pause / resume / status)
# --------------------------------------------------------------------------- #
from .browser import is_disabled, set_disabled, is_browser_connected


@app.get(
    "/browser/status",
    tags=["Browser"],
    summary="Show browser + worker state",
)
async def browser_status():
    return {
        "connected": is_browser_connected(),
        "disabled": is_disabled(),
    }

from .scraper import proxy as proxy_module


@app.get(
    "/proxy/status",
    tags=["Browser"],
    summary="Show the proxy pool state",
    description=(
        "Total proxies, which ones are marked as failed, and which ones are "
        "currently healthy. Use this after a failed job to confirm your "
        "proxy was the problem."
    ),
)
async def proxy_status():
    return {
        "total": len(proxy_module._proxy_pool),
        "failed": sorted(proxy_module._failed),
        "available": [
            p["server"] for p in proxy_module._proxy_pool
            if p["server"] not in proxy_module._failed
        ],
    }


@app.post(
    "/browser/disable",
    tags=["Browser"],
    summary="Pause job processing (block input)",
    description=(
        "While disabled, no new jobs are picked up from the queue. "
        "The current job (if any) finishes normally. Use this when you "
        "want to interact with the browser window manually or freeze the scraper."
    ),
)
async def browser_disable():
    set_disabled(True)
    return {"disabled": True}


@app.post(
    "/browser/enable",
    tags=["Browser"],
    summary="Resume job processing",
)
async def browser_enable():
    set_disabled(False)
    return {"disabled": False}
# --------------------------------------------------------------------------- #
# 4. Scrape endpoints
# --------------------------------------------------------------------------- #
@app.get(
    "/scrape/{asin}",
    response_model=JobResponse,
    tags=["Scraping"],
    summary="Scrape one product (by putting the ASIN in the URL)",
    description=(
        "A quick way to start scraping a single product. "
        "The ASIN goes directly in the address, like `/scrape/B08P4TW5FD`."
    ),
)
async def scrape_single(
    asin: str = Path(..., description="The 10-character Amazon product ID."),
):
    """Start a background scrape for one product."""
    job_id = enqueue(
        "product",
        {
            "asins": [asin],
            "review_pages": 0,
            "zip_code": app_config.zip_code,
            "save_html": app_config.save_html,
            "save_json": app_config.save_json,
            "wait_until": app_config.wait_until,
            "goto_timeout_ms": app_config.goto_timeout_ms,
            "settle_seconds": app_config.settle_seconds,
            "scroll_max_steps": app_config.scroll_max_steps,
            "scroll_pause": app_config.scroll_pause,

        },
        asins=[asin],
    )
    return {"job_id": job_id, "status": "queued"}


@app.post(
    "/scrape",
    response_model=JobResponse,
    tags=["Scraping"],
    summary="Scrape multiple products at once",
    description=(
        "Send a list of product IDs in the request body. "
        "The scraper will process them one by one in the background."
    ),
)
async def scrape_bulk(body: ProductJobBody):
    """Start a background scrape for a list of products."""
    job_id = enqueue(
        "product",
        {
            "asins": body.asins,    
            "review_pages": 0,
            "zip_code": app_config.zip_code,
            "save_html": app_config.save_html,
            "save_json": app_config.save_json,
            "wait_until": app_config.wait_until,
            "goto_timeout_ms": app_config.goto_timeout_ms,
            "settle_seconds": app_config.settle_seconds,
            "scroll_max_steps": app_config.scroll_max_steps,
            "scroll_pause": app_config.scroll_pause,

        },
        asins=body.asins,
    )
    return {"job_id": job_id, "status": "queued"}


@app.post(
    "/jobs/search",
    response_model=SearchJobResponse,
    tags=["Scraping"],
    summary="Search Amazon and scrape the results",
    description=(
        "Instead of a specific product, you give us a search term "
        "(like `'colombia coffee'`) and we'll fetch the search results page "
        "and tell you what products showed up.\n\n"
        "This is different from product scraping — you don't get full product "
        "details, just the list of results (titles, prices, ratings, etc.)."
    ),
    response_description="Your job ID. Check it later to get the search results.",
)
async def job_search(
    q: str = Query(..., description="What you want to search for on Amazon.", examples=["colombia coffee"]),
    offset: int = Query(0, ge=0, description="Skip this many results (for pagination)."),
    limit: int = Query(10, ge=1, le=60, description="How many results to grab from the page."),
):
    """Search Amazon and grab the results."""
    job_id = enqueue("search", {
            "query": q,
            "offset": offset,
            "limit": limit,
            "wait_until": app_config.wait_until,
            "goto_timeout_ms": app_config.goto_timeout_ms,
            "settle_seconds": app_config.settle_seconds,
            "scroll_max_steps": app_config.scroll_max_steps,
            "scroll_pause": app_config.scroll_pause,
        })
    return {"job_id": job_id, "status": "queued"}


# --------------------------------------------------------------------------- #
# 5. Single-resource endpoints
# --------------------------------------------------------------------------- #
@app.get(
    "/jobs/{job_id}",
    tags=["Results"],
    summary="Check how a scrape job is doing",
    description=(
        "Returns the job status (`queued`, `running`, `completed`, `partial`, `failed`) "
        "and, for product jobs, an entry for each ASIN with its own status and data."
    ),
)
async def job_status(
    job_id: str = Path(..., description="The job ID you received when starting the scrape."),
):
    """Get the current state of a job."""
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, detail="Job not found.")
    return job


@app.get(
    "/products/{asin}",
    tags=["Results"],
    summary="Look up a product you've scraped before",
    description=(
        "Returns the latest data we have for this product. "
        "It is updated every time you scrape this ASIN again."
    ),
)
async def product_get(
    asin: str = Path(..., description="The Amazon product ID."),
):
    """Get the most recent snapshot of a product."""
    p = db.get_product(asin)
    if not p:
        raise HTTPException(404, detail="This product has not been scraped yet.")
    return p


# --------------------------------------------------------------------------- #
# 6. Listing endpoints
# --------------------------------------------------------------------------- #
@app.get(
    "/jobs",
    tags=["Listing"],
    summary="List all jobs (newest first)",
    description=(
        "Browse every job you've ever created. Supports filtering by status "
        "and type, and pagination via `limit` and `offset`.\n\n"
        "Each entry is the job header (id, type, params, status, timestamps). "
        "Use `GET /jobs/{job_id}` to see per-product details."
    ),
)
async def list_jobs(
    status: Optional[str] = Query(
        None,
        description="Filter by status: `queued`, `running`, `completed`, `partial`, `failed`.",
    ),
    type: Optional[str] = Query(
        None,
        description="Filter by job type: `product` or `search`.",
    ),
    limit: int = Query(20, ge=1, le=200, description="Max number of jobs to return."),
    offset: int = Query(0, ge=0, description="Skip this many jobs."),
):
    """List jobs with optional filters."""
    return db.list_jobs(status=status, type=type, limit=limit, offset=offset)


@app.get(
    "/products",
    tags=["Listing"],
    summary="List all products you've scraped",
    description=(
        "Browse every product you have data for. Supports filtering by brand "
        "and a free-text search across the title, plus pagination.\n\n"
        "Each entry is the latest-known snapshot: title, price, rating, etc."
    ),
)
async def list_products(
    q: Optional[str] = Query(
        None,
        description="Search for this text in the product title.",
    ),
    brand: Optional[str] = Query(
        None,
        description="Filter by exact brand name (case-insensitive).",
    ),
    limit: int = Query(20, ge=1, le=200, description="Max number of products to return."),
    offset: int = Query(0, ge=0, description="Skip this many products."),
):
    """List products with optional filters."""
    return db.list_products(q=q, brand=brand, limit=limit, offset=offset)