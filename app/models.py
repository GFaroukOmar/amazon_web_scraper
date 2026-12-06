from pydantic import BaseModel
from typing import Any, Dict, List, Optional


class Metadata(BaseModel):
    status: str
    amazon_product_url: Optional[str] = None
    asin: str
    total_time_taken: Optional[float] = None
    created_at: Optional[str] = None
    processed_at: Optional[str] = None
    html_file: Optional[str] = None


class SearchParams(BaseModel):
    engine: str = "amazon_product"
    asin: str
    amazon_domain: str = "amazon.com"
    device: str = "desktop"


class VariantItem(BaseModel):
    position: int
    asin: Optional[str] = None
    name: Optional[str] = None
    image: Optional[str] = None
    selected: bool = False
    serpapi_link: Optional[str] = None


class Variant(BaseModel):
    title: str
    items: List[VariantItem] = []


class VariantCombination(BaseModel):
    dimensions: Dict[str, str]
    asin: Optional[str] = None
    unavailable: bool = False
    serpapi_link: Optional[str] = None


class ReviewInsight(BaseModel):
    title: str
    sentiment: Optional[str] = None
    mentions: Dict[str, Optional[int]] = {}
    summary: Optional[str] = None
    examples: List[Dict[str, Any]] = []


class ReviewSummary(BaseModel):
    text: Optional[str] = None
    insights: List[ReviewInsight] = []


class ReviewsInformation(BaseModel):
    summary: ReviewSummary = ReviewSummary()


class ProductResult(BaseModel):
    """
    Everything product-related now lives here — matches your reference JSON.
    """
    categories: List[Dict[str, Any]] = []
    asin: Optional[str] = None
    title: Optional[str] = None
    link: Optional[str] = None
    link_clean: Optional[str] = None
    serpapi_link: Optional[str] = None

    tags: List[str] = []
    badges: List[str] = []

    variants: List[Variant] = []
    variant_combinations: List[VariantCombination] = []

    brand: Optional[str] = None
    thumbnail: Optional[str] = None
    thumbnails: List[str] = []

    rating: Optional[float] = None
    reviews: Optional[int] = None
    bought_last_month: Optional[str] = None

    discount: Optional[str] = None
    price: Optional[str] = None
    extracted_price: Optional[float] = None
    price_unit: Optional[str] = None
    save_with_coupon: Optional[str] = None

    coupons: List[Dict[str, Any]] = []
    promotions: List[Dict[str, Any]] = []
    offers: List[str] = []

    snap_ebt_eligible: bool = False
    delivery: List[str] = []
    stock: Optional[str] = None
    prime: bool = False
    description: Optional[str] = None

    purchase_options: Dict[str, Any] = {}
    item_ingredients: List[str] = []
    about_item: List[str] = []
    bought_together: List[Dict[str, Any]] = []
    related_products: List[Dict[str, Any]] = []
    sustainability_features: Optional[Dict[str, Any]] = None
    videos: List[Dict[str, Any]] = []
    product_details: Dict[str, Any] = {}
    reviews_information: ReviewsInformation = ReviewsInformation()
    aplus_content: Optional[Dict[str, Any]] = None


class Review(BaseModel):
    position: int
    rating: Optional[float] = None
    title: Optional[str] = None
    author: Optional[str] = None
    date: Optional[str] = None
    date_raw: Optional[str] = None
    body: Optional[str] = None
    verified_purchase: bool = False
    helpful_votes: Optional[int] = None
    helpful_votes_text: Optional[str] = None
    variant: Optional[str] = None
    images: List[str] = []
    videos: List[str] = []


class ProductResponse(BaseModel):
    search_metadata: Metadata
    search_parameters: SearchParams
    product_results: ProductResult
    reviews: List[Review] = []          # flat list — stays at top level
    schema_version: int = 2


# ---------------- search ----------------

class SearchMetadata(BaseModel):
    status: str
    search_url: Optional[str] = None
    total_time_taken: Optional[float] = None
    created_at: Optional[str] = None
    processed_at: Optional[str] = None


class SearchParameters(BaseModel):
    engine: str = "amazon"
    q: str
    offset: int = 0
    limit: int = 10
    amazon_domain: str = "amazon.com"
    device: str = "desktop"


class SearchResultItem(BaseModel):
    position: int
    asin: Optional[str] = None
    title: Optional[str] = None
    link: Optional[str] = None
    link_clean: Optional[str] = None
    thumbnail: Optional[str] = None
    price: Optional[str] = None
    rating: Optional[float] = None
    reviews: Optional[str] = None
    sponsored: bool = False
    prime: bool = False


class SearchResponse(BaseModel):
    search_metadata: SearchMetadata
    search_parameters: SearchParameters
    search_results: List[SearchResultItem] = []
    schema_version: int = 2