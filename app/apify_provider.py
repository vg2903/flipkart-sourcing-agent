"""Integration with the user's own Apify Flipkart Sourcing Actor."""
import asyncio
import os
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx
from app.normalization import normalize_product

DEFAULT_ACTOR_ID = "chilly_gannet_8it~flipkart-sourcing-agent"
ACTOR_ID = os.getenv("APIFY_FLIPKART_ACTOR_ID", DEFAULT_ACTOR_ID)
APIFY_API = "https://api.apify.com/v2"


class ApifyConfigurationError(RuntimeError):
    pass


class ApifyActorError(RuntimeError):
    pass


def is_configured() -> bool:
    return bool(os.getenv("APIFY_API_TOKEN"))


def _headers() -> dict[str, str]:
    token = os.getenv("APIFY_API_TOKEN")
    if not token:
        raise ApifyConfigurationError("APIFY_API_TOKEN is not configured on the server.")
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _url_key(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(str(value))
    return (parsed.hostname or "").lower(), parsed.path.rstrip("/").lower()


def normalize_actor_item(item: dict[str, Any], requested_url: str | None = None) -> dict[str, Any]:
    """Map this Actor's output contract to the shared catalogue contract without dropping raw fields."""
    product_id = item.get("product_id") or item.get("productId") or item.get("pid") or item.get("sku")
    url = item.get("canonical_url") or item.get("url") or item.get("productUrl") or item.get("product_url") or requested_url
    images = item.get("images") or item.get("gallery_images") or item.get("imageUrls") or []
    if isinstance(images, str):
        images = [images]
    attrs = item.get("attributes") or item.get("specifications") or {}
    if not isinstance(attrs, dict):
        attrs = {}
    result = dict(item)
    result.update({
        "source": "flipkart",
        "source_product_id": str(product_id) if product_id else None,
        "url": url,
        "canonical_url": item.get("canonical_url") or url,
        "product_id": str(product_id) if product_id else None,
        "name": item.get("name") or item.get("title"),
        "title": item.get("name") or item.get("title"),
        "price": item.get("price") if item.get("price") is not None else item.get("selling_price"),
        "selling_price": item.get("price") if item.get("price") is not None else item.get("selling_price"),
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
        "rating_count": item.get("rating_count") if item.get("rating_count") is not None else item.get("ratingCount"),
        "model": item.get("model_number") or item.get("mpn") or (attrs.get("Model Number") if isinstance(attrs, dict) else None),
        "mpn": item.get("mpn") or item.get("model_number"),
        "description": item.get("description"),
        "description_html": item.get("description_html"),
        "weight": item.get("weight") or attrs.get("Weight"),
        "material": item.get("material") or attrs.get("Material") or attrs.get("Grip Material") or attrs.get("Head Material"),
        "color": item.get("color") or attrs.get("Color") or attrs.get("Colour"),
        "manufacturer_info": item.get("manufacturer_info") or {
            "manufacturer": item.get("manufacturer") or attrs.get("Name and address of the Manufacturer"),
            "country_of_origin": item.get("country_of_origin") or attrs.get("Country of Origin"),
        },
        "discount_percent": item.get("discount_percent"),
        "seller_name": item.get("seller_name"),
        "seller_rating_value": item.get("seller_rating_value"),
        "seller_tenure": item.get("seller_tenure"),
        "warranty": item.get("warranty"),
        "variants": item.get("variants") or [],
        "return_policy": item.get("return_policy"),
        "scraped_at": item.get("scraped_at") or datetime.now(timezone.utc).isoformat(),
        "scrape_status": item.get("scrape_status") or "success",
        "raw_json": item,
    })
    return normalize_product(result, "flipkart", requested_url)


async def _request_error(response: httpx.Response, context: str) -> None:
    if response.status_code in (401, 403):
        raise ApifyConfigurationError(f"Apify rejected the token or access for {context}.")
    if response.status_code == 402:
        raise ApifyActorError("Apify reports insufficient balance or a payment requirement.")
    if response.status_code == 429:
        raise ApifyActorError("Apify API rate limit reached. Wait before retrying.")
    if response.status_code >= 400:
        raise ApifyActorError(f"{context} returned HTTP {response.status_code}: {response.text[:1000]}")


async def run_owned_actor(
    product_urls: list[str],
    max_concurrency: int = 1,
    request_delay_secs: int = 3,
    navigation_timeout_secs: int = 60,
) -> list[dict[str, Any]]:
    """Start our Actor, poll its run, then read every item from its default dataset."""
    headers = _headers()
    if not product_urls:
        return []
    if len(product_urls) > 100:
        raise ApifyActorError("The dashboard's configured Actor batch limit is 100 URLs.")
    max_concurrency = max(1, min(int(max_concurrency), 2))
    actor_input = {
        "productUrls": product_urls,
        "maxProducts": len(product_urls),
        "maxConcurrency": max_concurrency,
        "requestDelaySecs": max(1, min(int(request_delay_secs), 30)),
        "navigationTimeoutSecs": max(10, min(int(navigation_timeout_secs), 120)),
        "proxyConfiguration": {"useApifyProxy": True},
    }
    timeout = httpx.Timeout(45.0, connect=20.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        start = await client.post(
            f"{APIFY_API}/acts/{ACTOR_ID}/runs",
            headers=headers,
            json=actor_input,
            params={"waitForFinish": "0", "timeout": "3600"},
        )
        await _request_error(start, "Apify Actor start")
        try:
            run_data = start.json().get("data", {})
        except ValueError as exc:
            raise ApifyActorError("Apify returned an invalid run response.") from exc
        run_id = run_data.get("id")
        dataset_id = run_data.get("defaultDatasetId")
        if not run_id:
            raise ApifyActorError(f"Apify did not return a run ID: {str(run_data)[:500]}")

        terminal = {"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"}
        status = run_data.get("status", "READY")
        deadline = asyncio.get_running_loop().time() + 1800
        while status not in terminal:
            if asyncio.get_running_loop().time() > deadline:
                raise ApifyActorError(f"Apify run {run_id} exceeded the 30-minute dashboard wait limit.")
            await asyncio.sleep(5)
            poll = await client.get(f"{APIFY_API}/actor-runs/{run_id}", headers=headers)
            await _request_error(poll, "Apify run status")
            run_data = poll.json().get("data", {})
            status = run_data.get("status", status)
            dataset_id = run_data.get("defaultDatasetId") or dataset_id

        if not dataset_id:
            message = run_data.get("statusMessage") or run_data.get("status") or "Unknown Actor failure"
            raise ApifyActorError(f"Our Flipkart Actor run {run_id} ended with {status} and no default dataset: {message}")

        # A run may end as FAILED after writing useful per-URL error/partial records.
        # Read its dataset before deciding whether the batch is wholly unusable.
        items: list[dict[str, Any]] = []
        offset = 0
        page_size = 1000
        while True:
            page = await client.get(
                f"{APIFY_API}/datasets/{dataset_id}/items",
                headers=headers,
                params={"format": "json", "clean": "true", "offset": offset, "limit": page_size},
                timeout=httpx.Timeout(90.0, connect=15.0),
            )
            await _request_error(page, "Apify dataset read")
            payload = page.json()
            if not isinstance(payload, list):
                raise ApifyActorError("Apify dataset response was not a JSON array.")
            items.extend(normalize_actor_item(item) for item in payload if isinstance(item, dict))
            if len(payload) < page_size:
                break
            offset += len(payload)
        if status != "SUCCEEDED" and not items:
            message = run_data.get("statusMessage") or run_data.get("status") or "Unknown Actor failure"
            raise ApifyActorError(f"Our Flipkart Actor run {run_id} ended with {status}: {message}")
        return items


async def fetch_product_details(
    product_urls: list[str],
    include_seller_offers: bool = False,
    pincodes: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible interface used by the existing product-detail API routes.

    The owned Actor currently accepts product URLs and extraction settings only.
    Seller-offer and pincode enrichment are not passed because they are not part
    of its published input schema.
    """
    return await run_owned_actor(
        product_urls,
        max_concurrency=1,
        request_delay_secs=3,
        navigation_timeout_secs=60,
    )


async def fetch_dataset_items(dataset_id: str, offset: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    """Read an existing Apify dataset without starting or billing a new Actor run."""
    headers = _headers()
    if not dataset_id or not re.fullmatch(r"[A-Za-z0-9_-]+", dataset_id):
        raise ApifyActorError("Invalid Apify dataset ID.")
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0)) as client:
        response = await client.get(
            f"{APIFY_API}/datasets/{dataset_id}/items",
            headers=headers,
            params={"format": "json", "clean": "true", "offset": offset, "limit": limit},
        )
    await _request_error(response, "Apify dataset read")
    payload = response.json()
    if not isinstance(payload, list):
        raise ApifyActorError("Unexpected Apify dataset response; expected a JSON array.")
    return [normalize_actor_item(item) for item in payload if isinstance(item, dict)]
