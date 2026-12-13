import asyncio
from datetime import datetime, timezone
from typing import List
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, HttpUrl, Field
from app.db import init_db, connect
from app.scraper import scrape_category, scrape_product
from app.repository import save_product, list_products

app = FastAPI(title="Flipkart Sourcing Scraper", version="0.2.0",
              description="Category, single-URL and bulk product scraping.")
@app.on_event("startup")
def startup():
    init_db()

class CategoryRequest(BaseModel):
    url: HttpUrl
    max_pages: int = Field(default=2, ge=1, le=10)

class ProductRequest(BaseModel):
    url: HttpUrl
    category_url: HttpUrl | None = None

class BulkProductsRequest(BaseModel):
    urls: List[HttpUrl] = Field(min_length=1, max_length=500)
    category_url: HttpUrl | None = None

def validate_flipkart_url(url: str):
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not (
        parsed.hostname == "flipkart.com" or
        (parsed.hostname and parsed.hostname.endswith(".flipkart.com"))
    ):
        raise HTTPException(status_code=400, detail=f"Not a Flipkart URL: {url}")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/scrape/category")
async def category(req: CategoryRequest):
    validate_flipkart_url(str(req.url))
    try:
        items = await scrape_category(str(req.url), req.max_pages)
        saved = []
        for item in items:
            product = await scrape_product(item["url"], item.get("category_url"))
            saved.append(save_product(product))
        return {"status": "completed", "discovered": len(items), "saved": len(saved), "product_ids": saved}
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))

@app.post("/scrape/product")
async def product(req: ProductRequest):
    validate_flipkart_url(str(req.url))
    try:
        data = await scrape_product(str(req.url), str(req.category_url) if req.category_url else None)
        product_id = save_product(data)
        return {"status": "completed", "product_id": product_id, "product": data}
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))

@app.post("/scrape/products/bulk")
async def bulk_products(req: BulkProductsRequest):
    # Deduplicate while preserving order; validate all URLs before starting.
    urls = list(dict.fromkeys(str(u) for u in req.urls))
    for url in urls:
        validate_flipkart_url(url)

    results = []
    for index, url in enumerate(urls, start=1):
        try:
            data = await scrape_product(url, str(req.category_url) if req.category_url else None)
            product_id = save_product(data)
            results.append({
                "url": url, "status": "success", "product_id": product_id,
                "title": data.get("title"),
                "missing_fields": [
                    field for field in ("title", "brand", "selling_price", "mrp", "rating",
                                        "review_count", "model", "mpn", "description")
                    if data.get(field) in (None, "", [])
                ]
            })
        except Exception as exc:
            results.append({"url": url, "status": "failed", "error": str(exc)})
    success = sum(1 for r in results if r["status"] == "success")
    return {
        "status": "completed_with_errors" if success != len(results) else "completed",
        "submitted": len(req.urls), "unique_urls": len(urls),
        "successful": success, "failed": len(urls) - success, "results": results
    }

@app.get("/products")
def products(limit: int = 100):
    return list_products(max(1, min(limit, 1000)))
