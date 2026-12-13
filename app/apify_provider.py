import os
from datetime import datetime, timezone
from typing import Any
import httpx

ACTOR_ID = "piotrv1001/flipkart-product-details-scraper"
RUN_URL = "https://api.apify.com/v2/acts/piotrv1001~flipkart-product-details-scraper/run-sync-get-dataset-items"

class ApifyConfigurationError(RuntimeError):
    pass

class ApifyActorError(RuntimeError):
    pass

def is_configured() -> bool:
    return bool(os.getenv("APIFY_API_TOKEN"))

def normalize_actor_item(item: dict[str, Any]) -> dict[str, Any]:
    pid = item.get("pid") or item.get("productId") or item.get("product_id")
    url = item.get("url") or item.get("productUrl") or item.get("product_url")
    images = item.get("images") or item.get("fullImages") or item.get("imageUrls") or []
    if isinstance(images, str):
        images = [images]
    specs = item.get("specifications") or {}
    general = specs.get("General", {}) if isinstance(specs, dict) else {}
    return {
        "source": "flipkart", "source_product_id": str(pid) if pid else None,
        "url": url, "title": item.get("title"), "brand": item.get("brand"),
        "rating": item.get("rating"), "review_count": item.get("reviewCount") or item.get("ratingCount"),
        "selling_price": item.get("price"), "mrp": item.get("mrp"),
        "currency": item.get("currency") or "INR",
        "model": item.get("model") or item.get("modelNumber") or general.get("Model Number") or general.get("Model Name"),
        "mpn": item.get("mpn") or item.get("sku") or item.get("pid"),
        "description": item.get("description"), "image_urls": images,
        "specifications": specs, "category_url": None,
        "scraped_at": item.get("scrapedAt") or datetime.now(timezone.utc).isoformat(),
        "scrape_status": item.get("status", "success"), "raw_json": item,
    }

async def fetch_product_details(product_urls: list[str], include_seller_offers: bool = False, pincodes: list[str] | None = None) -> list[dict[str, Any]]:
    token = os.getenv("APIFY_API_TOKEN")
    if not token:
        raise ApifyConfigurationError("APIFY_API_TOKEN is not configured on the server.")
    actor_input = {"productUrls": product_urls, "maxItems": len(product_urls)}
    actor_input["proxyConfiguration"] = {"useApifyProxy": True}
    if include_seller_offers:
        actor_input["includeSellerOffers"] = True
        if pincodes:
            actor_input["pincodes"] = pincodes[:3]
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    timeout = httpx.Timeout(330.0, connect=20.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(RUN_URL, params={"waitForFinish": "300"}, headers=headers, json=actor_input)
    if response.status_code in (401, 403):
        raise ApifyConfigurationError("Apify rejected the token or Actor access. Check your token and Actor access.")
    if response.status_code == 402:
        raise ApifyActorError("Apify reports insufficient balance or a payment requirement. Check your Apify account.")
    if response.status_code == 429:
        raise ApifyActorError("Apify API rate limit reached. Wait before retrying.")
    if response.status_code >= 400:
        raise ApifyActorError(f"Apify API returned HTTP {response.status_code}: {response.text[:1000]}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ApifyActorError("Apify returned a non-JSON response.") from exc
    if not isinstance(payload, list):
        raise ApifyActorError(f"Unexpected Apify dataset response: {str(payload)[:1000]}")
    return [normalize_actor_item(item) for item in payload if isinstance(item, dict)]
