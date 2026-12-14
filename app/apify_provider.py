import os
from datetime import datetime, timezone
from typing import Any
import httpx
from app.normalization import normalize_product

ACTOR_ID = "piotrv1001/flipkart-product-details-scraper"
RUN_URL = "https://api.apify.com/v2/acts/piotrv1001~flipkart-product-details-scraper/run-sync-get-dataset-items"

class ApifyConfigurationError(RuntimeError): pass
class ApifyActorError(RuntimeError): pass

def is_configured() -> bool:
    return bool(os.getenv("APIFY_API_TOKEN"))

def normalize_actor_item(item: dict[str, Any]) -> dict[str, Any]:
    """Preserve the full product JSON while adding internal normalized aliases."""
    product_id = item.get("product_id") or item.get("productId") or item.get("pid") or item.get("sku")
    url = item.get("canonical_url") or item.get("url") or item.get("productUrl") or item.get("product_url")
    images = item.get("images") or item.get("fullImages") or item.get("imageUrls") or []
    if isinstance(images, str): images = [images]
    attrs = item.get("attributes") or item.get("specifications") or {}
    result = dict(item)
    result.update({
        "source": "flipkart",
        "source_product_id": str(product_id) if product_id else None,
        "url": url,
        "canonical_url": item.get("canonical_url") or url,
        "product_id": str(product_id) if product_id else None,
        "name": item.get("name") or item.get("title"),
        "title": item.get("name") or item.get("title"),
        "price": item.get("price"),
        "selling_price": item.get("price"),
        "regular_price": item.get("regular_price") if item.get("regular_price") is not None else item.get("mrp"),
        "mrp": item.get("regular_price") if item.get("regular_price") is not None else item.get("mrp"),
        "currency": item.get("currency") or "INR",
        "sku": item.get("sku") or (str(product_id) if product_id else None),
        "brand": item.get("brand"),
        "main_image": item.get("main_image") or (images[0] if images else None),
        "images": images,
        "image_urls": images,
        "attributes": attrs,
        "specifications": attrs,
        "rating_value": item.get("rating_value") if item.get("rating_value") is not None else item.get("rating"),
        "rating": item.get("rating_value") if item.get("rating_value") is not None else item.get("rating"),
        "review_count": item.get("review_count") if item.get("review_count") is not None else item.get("reviewCount"),
        "scraped_at": item.get("scraped_at") or item.get("scrapedAt") or datetime.now(timezone.utc).isoformat(),
        "model": item.get("mpn") or (attrs.get("Model Number") if isinstance(attrs, dict) else None),
        "description": item.get("description"),
        "category_url": item.get("category_url"),
        "scrape_status": item.get("scrape_status") or "success",
        "raw_json": item,
    })
    return normalize_product(result, "flipkart")

async def fetch_product_details(product_urls: list[str], include_seller_offers: bool = False, pincodes: list[str] | None = None) -> list[dict[str, Any]]:
    token = os.getenv("APIFY_API_TOKEN")
    if not token: raise ApifyConfigurationError("APIFY_API_TOKEN is not configured on the server.")
    actor_input = {"productUrls": product_urls, "maxItems": len(product_urls), "proxyConfiguration": {"useApifyProxy": True}}
    if include_seller_offers:
        actor_input["includeSellerOffers"] = True
        if pincodes: actor_input["pincodes"] = pincodes[:3]
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    timeout = httpx.Timeout(330.0, connect=20.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(RUN_URL, params={"waitForFinish": "300"}, headers=headers, json=actor_input)
    if response.status_code in (401, 403): raise ApifyConfigurationError("Apify rejected the token or Actor access.")
    if response.status_code == 402: raise ApifyActorError("Apify reports insufficient balance or a payment requirement.")
    if response.status_code == 429: raise ApifyActorError("Apify API rate limit reached. Wait before retrying.")
    if response.status_code >= 400: raise ApifyActorError(f"Apify API returned HTTP {response.status_code}: {response.text[:1000]}")
    try: payload = response.json()
    except ValueError as exc: raise ApifyActorError("Apify returned a non-JSON response.") from exc
    if not isinstance(payload, list): raise ApifyActorError(f"Unexpected Apify dataset response: {str(payload)[:1000]}")
    return [normalize_actor_item(item) for item in payload if isinstance(item, dict)]


async def fetch_dataset_items(dataset_id: str, offset: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    """Read existing Actor dataset items without starting or billing a new Actor run."""
    token = os.getenv("APIFY_API_TOKEN")
    if not token:
        raise ApifyConfigurationError("APIFY_API_TOKEN is not configured on the server.")
    if not dataset_id or not all(ch.isalnum() or ch in "_-" for ch in dataset_id):
        raise ApifyActorError("Invalid Apify dataset ID.")
    url = f"https://api.apify.com/v2/datasets/{dataset_id}/items"
    headers = {"Authorization": f"Bearer {token}"}
    params = {"format": "json", "clean": "true", "offset": offset, "limit": limit}
    timeout = httpx.Timeout(90.0, connect=15.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(url, params=params, headers=headers)
    if response.status_code in (401, 403):
        raise ApifyConfigurationError("Apify rejected the token or dataset access.")
    if response.status_code == 404:
        raise ApifyActorError("Apify dataset was not found or is not accessible.")
    if response.status_code == 429:
        raise ApifyActorError("Apify API rate limit reached. Wait before retrying.")
    if response.status_code >= 400:
        raise ApifyActorError(f"Apify dataset API returned HTTP {response.status_code}: {response.text[:1000]}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ApifyActorError("Apify dataset returned a non-JSON response.") from exc
    if not isinstance(payload, list):
        raise ApifyActorError("Unexpected Apify dataset response; expected a JSON array.")
    return [normalize_actor_item(item) for item in payload if isinstance(item, dict)]
