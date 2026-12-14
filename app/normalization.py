"""Canonical product contract shared by all marketplace adapters.

Unknown source fields are retained in raw_json; missing values remain None.
"""
from datetime import datetime, timezone
from typing import Any

CANONICAL_FIELDS = (
    "source", "url", "canonical_url", "product_id", "sku", "mpn", "gtin",
    "name", "brand", "category", "breadcrumbs", "breadcrumb_urls",
    "price", "regular_price", "currency", "in_stock", "main_image", "images",
    "description", "description_html", "color", "size", "weight", "material",
    "style", "features", "attributes", "rating_value", "review_count",
    "seller_name", "seller_url", "seller_rating_value", "seller_tenure",
    "warranty", "variants", "scraped_at", "raw_json"
)

def normalize_product(item: dict[str, Any], source: str, input_url: str | None = None) -> dict[str, Any]:
    result = dict(item or {})
    url = result.get("canonical_url") or result.get("url") or input_url
    images = result.get("images") or result.get("image_urls") or []
    if isinstance(images, str):
        images = [images]
    attrs = result.get("attributes") or result.get("specifications") or {}
    if not isinstance(attrs, dict):
        attrs = {}
    name = result.get("name") or result.get("title")
    price = result.get("price")
    if price is None:
        price = result.get("selling_price")
    regular = result.get("regular_price")
    if regular is None:
        regular = result.get("mrp")
    rating = result.get("rating_value")
    if rating is None:
        rating = result.get("rating")
    result.update({
        "source": source,
        "url": url,
        "canonical_url": url,
        "product_id": str(result.get("product_id") or result.get("source_product_id") or result.get("sku") or "") or None,
        "sku": result.get("sku") or result.get("product_id") or result.get("source_product_id"),
        "name": name,
        "title": name,
        "price": price,
        "selling_price": price,
        "regular_price": regular,
        "mrp": regular,
        "currency": result.get("currency") or "INR",
        "images": images,
        "image_urls": images,
        "main_image": result.get("main_image") or (images[0] if images else None),
        "attributes": attrs,
        "specifications": attrs,
        "rating_value": rating,
        "rating": rating,
        "review_count": result.get("review_count"),
        "scraped_at": result.get("scraped_at") or datetime.now(timezone.utc).isoformat(),
        "scrape_status": result.get("scrape_status") or "success",
        "raw_json": result.get("raw_json") if result.get("raw_json") is not None else dict(item or {}),
    })
    for field in CANONICAL_FIELDS:
        result.setdefault(field, None)
    result.setdefault("features", [])
    result.setdefault("breadcrumbs", [])
    result.setdefault("breadcrumb_urls", [])
    result.setdefault("variants", [])
    return result
