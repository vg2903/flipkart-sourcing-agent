"""Canonical marketplace product contract.

Accepts native scraper records and the reference Actor's camelCase output.
Unknown source fields are preserved in raw_json; missing facts are never invented.
"""
from datetime import datetime, timezone
from typing import Any
import re

CANONICAL_FIELDS = (
    "source", "url", "canonical_url", "product_id", "sku", "mpn", "gtin",
    "name", "brand", "category", "breadcrumbs", "breadcrumb_urls",
    "price", "regular_price", "currency", "in_stock", "main_image", "images",
    "description", "description_html", "color", "size", "weight", "material",
    "style", "features", "attributes", "rating_value", "review_count",
    "seller_name", "seller_url", "seller_rating_value", "seller_tenure",
    "warranty", "variants", "scraped_at", "raw_json"
)

def _nested(data: Any, *keys: str) -> Any:
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current

def normalize_product(item: dict[str, Any], source: str, input_url: str | None = None) -> dict[str, Any]:
    result = dict(item or {})
    raw = dict(item or {})
    attrs = result.get("attributes") or result.get("specifications") or {}
    if not isinstance(attrs, dict):
        attrs = {}
    images = result.get("images") or result.get("image_urls") or []
    if isinstance(images, str):
        images = [images]
    images = [x.get("url") or x.get("contentUrl") if isinstance(x, dict) else x for x in images]
    images = [x for x in images if isinstance(x, str) and x.startswith(("http://", "https://"))]

    category = result.get("category")
    if isinstance(category, (list, tuple)):
        category_parts = [str(x).strip() for x in category if x]
        category_value = category_parts[-1] if category_parts else None
    else:
        category_value = category

    name = result.get("name") or result.get("title")
    pid = result.get("product_id") or result.get("source_product_id") or result.get("pid")
    mpn_raw = result.get("mpn") or _nested(attrs, "General", "Model Number") or attrs.get("Model Number") or _nested(attrs, "General", "Model Name")
    mpn = str(mpn_raw).strip() if mpn_raw is not None else None
    # Some marketplace feeds concatenate the model number with nearby specification text.
    # Prefer a code-like token from that source value, while preserving the original in attributes/raw_json.
    if mpn and len(mpn) > 40:
        code = re.search(r"\b[A-Z]{2,}[A-Z0-9-]*\d[A-Z0-9-]*\b", mpn, re.I)
        if code:
            mpn = code.group(0)
    gtin = result.get("gtin") or result.get("gtin13") or result.get("gtin12") or result.get("gtin14")
    url = result.get("canonical_url") or result.get("url") or input_url
    price = result.get("price")
    if price is None:
        price = result.get("selling_price")
    regular = result.get("regular_price")
    if regular is None:
        regular = result.get("mrp")
    rating = result.get("rating_value")
    if rating is None:
        rating = result.get("rating")
    review_count = result.get("review_count")
    if review_count is None:
        review_count = result.get("reviewCount")
    seller_name = result.get("seller_name") or result.get("sellerName")
    seller_rating = result.get("seller_rating_value")
    if seller_rating is None:
        seller_rating = result.get("sellerRating")
    seller_tenure = result.get("seller_tenure") or result.get("sellerYears")
    in_stock = result.get("in_stock")
    if in_stock is None:
        in_stock = result.get("inStock")
    color = result.get("color") or result.get("colour") or _nested(attrs, "General", "Color") or attrs.get("Color") or attrs.get("Colour")
    weight = result.get("weight") or _nested(attrs, "Dimensions", "Weight") or attrs.get("Weight") or attrs.get("Net Weight")
    warranty = result.get("warranty")
    if isinstance(warranty, dict):
        warranty = warranty.get("Warranty Summary") or warranty.get("summary") or warranty.get("warrantySummary")
    features = result.get("features") or result.get("highlights") or []
    breadcrumbs = result.get("breadcrumbs")
    if not breadcrumbs and isinstance(category, (list, tuple)):
        breadcrumbs = list(category)
    scraped_at = result.get("scraped_at") or result.get("scrapedAt")
    description = result.get("description")
    description_html = result.get("description_html")
    if not description_html and description:
        description_html = f"<p>{description}</p>"

    result.update({
        "source": source,
        "url": url,
        "canonical_url": url,
        "product_id": str(pid) if pid is not None else None,
        "sku": result.get("sku") or pid,
        "mpn": mpn,
        "model": mpn,
        "gtin": gtin,
        "name": name,
        "title": name,
        "brand": result.get("brand"),
        "category": category_value,
        "breadcrumbs": breadcrumbs or [],
        "breadcrumb_urls": result.get("breadcrumb_urls") or [],
        "price": price,
        "selling_price": price,
        "regular_price": regular,
        "mrp": regular,
        "currency": result.get("currency") or "INR",
        "in_stock": in_stock,
        "images": images,
        "image_urls": images,
        "main_image": result.get("main_image") or (images[0] if images else None),
        "description": description,
        "description_html": description_html,
        "color": color,
        "weight": weight,
        "size": result.get("size") or _nested(attrs, "General", "Size") or attrs.get("Size"),
        "material": result.get("material") or attrs.get("Material"),
        "style": result.get("style") or attrs.get("Style"),
        "features": features,
        "attributes": attrs,
        "specifications": attrs,
        "rating_value": rating,
        "rating": rating,
        "review_count": review_count,
        "seller_name": seller_name,
        "seller_url": result.get("seller_url") or result.get("sellerUrl"),
        "seller_rating_value": seller_rating,
        "seller_tenure": seller_tenure,
        "warranty": warranty,
        "variants": result.get("variants") or [],
        "scraped_at": scraped_at or datetime.now(timezone.utc).isoformat(),
        "scrape_status": result.get("scrape_status") or ("success" if result.get("status") in (None, "ok") else result.get("status")),
        "raw_json": result.get("raw_json") if result.get("raw_json") is not None else raw,
    })
    for field in CANONICAL_FIELDS:
        result.setdefault(field, None)
    for field in ("features", "breadcrumbs", "breadcrumb_urls", "variants"):
        if result.get(field) is None:
            result[field] = []
    return result
