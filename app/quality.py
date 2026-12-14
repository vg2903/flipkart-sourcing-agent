"""Product completeness checks shared by all sourcing providers."""
from typing import Any

CORE_FIELDS = {
    "product_id": ("product_id", "source_product_id", "pid"),
    "title": ("title", "name"),
    "brand": ("brand",),
    "product_url": ("url", "canonical_url"),
    "category": ("category", "breadcrumbs"),
    "selling_price": ("selling_price", "price"),
    "mrp": ("mrp", "regular_price"),
    "discount": ("discount_percent",),
    "rating": ("rating_value", "rating"),
    "rating_count": ("rating_count",),
    "review_count": ("review_count",),
    "seller": ("seller_name",),
    "seller_rating": ("seller_rating_value",),
    "model_or_mpn": ("mpn", "model"),
    "description": ("description",),
    "images": ("images", "image_urls", "main_image"),
    "specifications": ("specifications", "attributes"),
    "availability": ("availability", "in_stock"),
    "scraped_at": ("scraped_at",),
    "raw_source_data": ("raw_json",),
}

def _present(value: Any) -> bool:
    if value is None or value == "":
        return False
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) > 0
    return True

def product_completeness(product: dict[str, Any]) -> dict[str, Any]:
    """Return a transparent missing-field report; never infer or fabricate values."""
    missing = []
    present = []
    for label, aliases in CORE_FIELDS.items():
        value = next((product.get(key) for key in aliases if _present(product.get(key))), None)
        (present if _present(value) else missing).append(label)
    total = len(CORE_FIELDS)
    count = len(present)
    return {
        "checked_fields": total,
        "present_fields": count,
        "missing_fields": missing,
        "completeness_percent": round(count * 100 / total, 1),
        "is_complete": not missing,
    }
