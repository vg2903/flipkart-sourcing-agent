from typing import List
import asyncio, contextlib
import os, secrets
from fastapi import FastAPI, HTTPException, Header, Depends, Query
from fastapi.responses import HTMLResponse, Response
import csv, io, json, re
from pydantic import BaseModel, HttpUrl, Field
from app.db import init_db, engine
from app.scraper import scrape_category, scrape_product
from app.repository import save_product, list_products
from app.apify_provider import fetch_product_details, fetch_dataset_items, is_configured, ApifyConfigurationError, ApifyActorError
from app.jobs import create_bulk_job, get_bulk_job, worker_loop
from app.marketplaces.registry import get_adapter, supported_marketplaces, validate_marketplace_url
from app.quality import product_completeness

_worker_task = None

async def _run_worker_supervisor():
    while True:
        try:
            await worker_loop()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print('Background worker crashed; restarting in 5 seconds: ' + str(exc), flush=True)
            await asyncio.sleep(5)

app = FastAPI(
    title="Flipkart Sourcing Agent API",
    version="0.3.0",
    description="Flipkart category, product and bulk sourcing API."
)

@app.on_event("startup")
async def startup():
    global _worker_task
    init_db()
    _worker_task = asyncio.create_task(_run_worker_supervisor())

@app.on_event("shutdown")
async def shutdown():
    global _worker_task
    if _worker_task:
        _worker_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await _worker_task
        _worker_task = None

class CategoryRequest(BaseModel):
    url: HttpUrl
    max_pages: int = Field(default=2, ge=1, le=10)

class ProductRequest(BaseModel):
    url: HttpUrl
    category_url: HttpUrl | None = None

class BulkProductsRequest(BaseModel):
    urls: List[HttpUrl] = Field(min_length=1, max_length=500)
    category_url: HttpUrl | None = None

class ApifyProductDetailsRequest(BaseModel):
    urls: List[HttpUrl] = Field(min_length=1, max_length=50)
    include_seller_offers: bool = False
    pincodes: List[str] = Field(default_factory=list, max_length=3)

class BulkJobRequest(BaseModel):
    urls: List[HttpUrl] = Field(min_length=1, max_length=30000)
    batch_size: int = Field(default=100, ge=1, le=100)
    concurrency: int = Field(default=2, ge=1, le=3)
    category_url: HttpUrl | None = None
    provider: str = Field(default="apify", pattern=r"^(native|apify)$")

class ApifyDatasetImportRequest(BaseModel):
    dataset_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=1000)

class ListingRequest(BaseModel):
    url: HttpUrl
    max_pages: int = Field(default=1, ge=1, le=10)

def require_api_key(api_key: str | None = Header(default=None, alias="X-API-Key")):
    expected = os.getenv("API_KEY")
    # Local development can run without a key. Render Blueprint generates one.
    if expected and (not api_key or not secrets.compare_digest(api_key, expected)):
        raise HTTPException(status_code=401, detail="Missing or invalid API key")

def validate_flipkart_url(url: str):
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not (
        parsed.hostname == "flipkart.com" or
        (parsed.hostname and parsed.hostname.endswith(".flipkart.com"))
    ):
        raise HTTPException(status_code=400, detail=f"Not a Flipkart URL: {url}")

@app.get("/")
def root():
    return {"name": "Flipkart Sourcing Agent API", "docs": "/docs", "health": "/health"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/health/database")
def database_health():
    from sqlalchemy import inspect, text
    try:
        with engine.connect() as con:
            con.execute(text("SELECT 1"))
            inspector = inspect(con)
            product_columns = {c["name"] for c in inspector.get_columns("products")}
            job_columns = {c["name"] for c in inspector.get_columns("bulk_jobs")}
            required_products = {"source", "source_product_id", "url", "title", "brand", "rating", "review_count", "selling_price", "mrp", "currency", "model", "mpn", "description", "image_urls", "specifications", "category_url", "scraped_at", "scrape_status", "raw_json", "in_stock", "category", "main_image", "description_html", "color", "weight", "features", "attributes", "seller_name", "canonical_url", "seller_rating_value", "seller_tenure", "warranty", "sku", "gtin", "breadcrumbs", "breadcrumb_urls", "seller_url", "variants", "size", "material", "style",
                "listing_id", "rating_count", "discount_percent", "special_price", "availability",
                "price_with_offers", "offer_count", "seller_id", "seller_products_sold",
                "seller_quality_score", "seller_speed_score", "is_flipkart_assured",
                "is_flipkart_fulfilled", "cod_available", "no_cost_emi", "delivery_by",
                "delivery_days", "image_count", "video_count", "question_count", "answer_count",
                "rating_histogram", "parameter_ratings", "policies", "offers",
                "manufacturer_info", "variant_attributes", "return_policy", "pre_book"}
            required_jobs = {"id", "status", "total_urls", "processed_urls", "successful", "failed", "skipped", "batch_size", "concurrency", "category_url", "source", "provider", "error", "created_at", "started_at", "finished_at"}
            missing = sorted((required_products - product_columns) | (required_jobs - job_columns))
            return {"status": "ok" if not missing else "schema_incomplete", "dialect": engine.dialect.name,
                    "missing_columns": missing, "product_column_count": len(product_columns),
                    "job_column_count": len(job_columns)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"status":"unavailable","error":str(exc)[:300]})


@app.post("/scrape/category")
async def category(req: CategoryRequest, _auth=Depends(require_api_key)):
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
async def product(req: ProductRequest, _auth=Depends(require_api_key)):
    validate_flipkart_url(str(req.url))
    try:
        data = await scrape_product(str(req.url), str(req.category_url) if req.category_url else None)
        product_id = save_product(data)
        return {"status": "completed", "product_id": product_id, "product": data}
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))

@app.post("/scrape/products/bulk")
async def bulk_products(req: BulkProductsRequest, _auth=Depends(require_api_key)):
    urls = list(dict.fromkeys(str(u) for u in req.urls))
    for url in urls:
        validate_flipkart_url(url)

    results = []
    for index, url in enumerate(urls):
        try:
            data = await scrape_product(url, str(req.category_url) if req.category_url else None)
            product_id = save_product(data)
            results.append({
                "url": url, "status": "success", "product_id": product_id,
                "title": data.get("title"),
                "missing_fields": product_completeness(data)["missing_fields"],
                "completeness": product_completeness(data)
            })
        except Exception as exc:
            error = str(exc)
            if "HTTP 429" in error or "HTTP 403" in error:
                results.append({
                    "url": url,
                    "status": "blocked",
                    "error": error,
                    "message": "The source site refused this request. The batch was stopped; remaining URLs were not requested."
                })
                for remaining_url in urls[index + 1:]:
                    results.append({
                        "url": remaining_url,
                        "status": "skipped",
                        "reason": "Earlier URL received an access restriction response; no further requests were sent."
                    })
                break
            results.append({"url": url, "status": "failed", "error": error})

    success = sum(1 for r in results if r["status"] == "success")
    blocked = sum(1 for r in results if r["status"] == "blocked")
    skipped = sum(1 for r in results if r["status"] == "skipped")
    failed = sum(1 for r in results if r["status"] == "failed")
    return {
        "status": "blocked_by_source" if blocked else ("completed_with_errors" if failed or skipped else "completed"),
        "submitted": len(req.urls), "unique_urls": len(urls),
        "successful": success, "failed": failed, "blocked": blocked,
        "skipped": skipped, "results": results
    }

@app.get("/providers/apify/status")
def apify_status(_auth=Depends(require_api_key)):
    return {"provider": "apify", "actor": "piotrv1001/flipkart-product-details-scraper", "configured": is_configured()}

@app.get("/providers/apify/test")
async def apify_readonly_test(
    urls: List[HttpUrl] = Query(..., min_length=1, max_length=5),
    _auth=Depends(require_api_key)
):
    """Authenticated, read-only smoke test. Calls the configured Actor but does not save products."""
    normalized_urls = list(dict.fromkeys(str(url) for url in urls))
    for url in normalized_urls:
        validate_flipkart_url(url)
    try:
        products = await fetch_product_details(normalized_urls, include_seller_offers=False)
        return {
            "provider": "apify",
            "mode": "read_only_test",
            "submitted": len(normalized_urls),
            "returned": len(products),
            "results": products
        }
    except ApifyConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ApifyActorError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Apify test failed: {str(exc)}")

@app.post("/providers/apify/flipkart/product-details")
async def apify_flipkart_product_details(req: ApifyProductDetailsRequest, _auth=Depends(require_api_key)):
    urls = list(dict.fromkeys(str(u) for u in req.urls))
    for url in urls:
        validate_flipkart_url(url)
    try:
        products = await fetch_product_details(urls, req.include_seller_offers, req.pincodes)
        saved, errors = [], []
        for item in products:
            if not item.get('url'):
                errors.append({'pid': item.get('source_product_id'), 'error': 'Actor result missing product URL'})
                continue
            try:
                product_id = save_product(item)
                saved.append({'product_id': product_id, 'title': item.get('title'), 'price': item.get('selling_price'), 'mrp': item.get('mrp'), 'completeness': product_completeness(item)})
            except Exception as exc:
                errors.append({'url': item.get('url'), 'error': str(exc)})
        return {'provider': 'apify', 'actor': 'piotrv1001/flipkart-product-details-scraper', 'status': 'completed' if not errors else 'completed_with_errors', 'submitted': len(urls), 'returned': len(products), 'saved': len(saved), 'errors': errors, 'results': saved}
    except ApifyConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ApifyActorError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Apify integration failed: {str(exc)}")

@app.post("/providers/apify/dataset/import")
async def apify_import_dataset(req: ApifyDatasetImportRequest, _auth=Depends(require_api_key)):
    """Import an existing Apify dataset; does not start another Actor run."""
    try:
        products = await fetch_dataset_items(req.dataset_id, req.offset, req.limit)
        saved, errors = [], []
        for item in products:
            if not item.get("url"):
                errors.append({"pid": item.get("source_product_id"), "error": "Dataset item is missing product URL"})
                continue
            try:
                product_id = save_product(item)
                saved.append({
                    "product_id": product_id,
                    "title": item.get("title"),
                    "price": item.get("selling_price"),
                    "mrp": item.get("mrp"),
                    "source_product_id": item.get("source_product_id"),
                    "completeness": product_completeness(item),
                })
            except Exception as exc:
                errors.append({"url": item.get("url"), "error": str(exc)[:500]})
        return {
            "provider": "apify_dataset_import",
            "dataset_id": req.dataset_id,
            "status": "completed" if not errors else "completed_with_errors",
            "returned": len(products),
            "saved": len(saved),
            "errors_count": len(errors),
            "errors": errors,
            "results": saved,
            "note": "Re-importing the same product URLs updates existing records; it does not create URL duplicates.",
        }
    except ApifyConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ApifyActorError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Apify dataset import failed: {str(exc)}")

@app.get("/marketplaces")
def marketplaces(_auth=Depends(require_api_key)):
    return {"supported": supported_marketplaces()}

@app.post("/scrape/listing/{source}")
async def scrape_listing(source: str, req: ListingRequest, _auth=Depends(require_api_key)):
    try:
        adapter = get_adapter(source)
        validate_marketplace_url(source, str(req.url))
        items = await adapter.scrape_listing(str(req.url), req.max_pages)
        return {"source": source, "discovered": len(items), "items": items}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))

@app.post("/jobs/{source}")
def submit_native_bulk_job(source: str, req: BulkJobRequest, _auth=Depends(require_api_key)):
    try:
        get_adapter(source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    urls = list(dict.fromkeys(str(u) for u in req.urls))
    for url in urls:
        try:
            validate_marketplace_url(source, url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    if req.provider == "apify" and not is_configured():
        raise HTTPException(status_code=503, detail="Apify is selected but APIFY_API_TOKEN is not configured on the server.")
    job_id = create_bulk_job(urls, req.batch_size, req.concurrency,
                             str(req.category_url) if req.category_url else None, source=source, provider=req.provider)
    return {"provider": req.provider, "source": source, "job_id": job_id, "status": "queued",
            "submitted_urls": len(req.urls), "unique_urls": len(urls),
            "batch_size": req.batch_size, "concurrency": req.concurrency,
            "status_url": f"/jobs/{job_id}"}


@app.post("/jobs/{job_id}/retry")
def retry_bulk_job(job_id: str, include_blocked: bool = False, _auth=Depends(require_api_key)):
    """Requeue failed items; blocked items require explicit operator opt-in."""
    from sqlalchemy import text
    with engine.begin() as con:
        job = con.execute(text("SELECT id,status FROM bulk_jobs WHERE id=:id"), {"id": job_id}).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        statuses = ["failed"]
        if include_blocked:
            statuses.append("blocked")
        placeholders = ",".join(f":s{i}" for i in range(len(statuses)))
        params = {"id": job_id, "t": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}
        params.update({f"s{i}": value for i, value in enumerate(statuses)})
        result = con.execute(text(f"UPDATE bulk_job_items SET status='queued',error=NULL,updated_at=:t WHERE job_id=:id AND status IN ({placeholders})"), params)
        retried = result.rowcount or 0
        if retried:
            con.execute(text("UPDATE bulk_jobs SET status='queued',finished_at=NULL,error=NULL WHERE id=:id"), {"id": job_id})
    return {"job_id": job_id, "requeued": retried, "include_blocked": include_blocked, "status": "queued" if retried else "no_retryable_items"}

@app.get("/jobs/{job_id}/export")
def export_bulk_job(job_id: str, format: str = Query(default="json", pattern=r"^(json|csv|xlsx)$"),
                    include_failed: bool = False, _auth=Depends(require_api_key)):
    """Export saved products for this job, with optional failed URL/error rows."""
    from sqlalchemy import text
    with engine.connect() as con:
        job = con.execute(text("SELECT id,status,total_urls FROM bulk_jobs WHERE id=:id"), {"id": job_id}).mappings().first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        rows = con.execute(text("""
            SELECT i.url AS input_url, i.status AS item_status, i.error,
                   p.source,p.source_product_id,p.url,p.canonical_url,p.title,p.brand,p.category,
                   p.sku,p.mpn,p.gtin,p.selling_price,p.mrp,p.discount_percent,p.currency,p.in_stock,
                   p.main_image,p.image_urls,p.description,p.description_html,p.color,p.size,p.weight,
                   p.material,p.style,p.features,p.attributes,p.specifications,p.rating,p.rating_count,
                   p.review_count,p.seller_name,p.seller_url,p.seller_rating_value,p.seller_tenure,
                   p.warranty,p.variants,p.breadcrumbs,p.breadcrumb_urls,p.scrape_status,p.scraped_at,p.raw_json
            FROM bulk_job_items i
            LEFT JOIN products p ON p.id=i.product_id
            WHERE i.job_id=:id
            ORDER BY i.id
        """), {"id": job_id}).mappings().all()
    records = []
    for row in rows:
        item = dict(row)
        status = item.pop("item_status")
        input_url = item.pop("input_url")
        error = item.pop("error")
        if status != "success" and not include_failed:
            continue
        item["input_url"] = input_url
        item["job_item_status"] = status
        if error:
            item["error"] = error
        for key in ("image_urls","features","attributes","specifications","variants","breadcrumbs","breadcrumb_urls","raw_json"):
            value = item.get(key)
            if isinstance(value, str):
                try: item[key] = json.loads(value)
                except (ValueError, TypeError): pass
        records.append(item)
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "", job_id)
    if format == "json":
        payload = json.dumps({"job": dict(job), "count": len(records), "items": records}, ensure_ascii=False, default=str)
        return Response(payload, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="flipkart-job-{safe_id}.json"'})
    if format == "csv":
        keys = sorted({key for item in records for key in item})
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        for item in records:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict,list)) else v for k,v in item.items()})
        return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="flipkart-job-{safe_id}.csv"'})
    try:
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter
    except ImportError:
        raise HTTPException(status_code=501, detail="XLSX export dependency is unavailable.")
    keys = sorted({key for item in records for key in item})
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Products"
    sheet.append(keys)
    for item in records:
        sheet.append([json.dumps(item.get(k), ensure_ascii=False, default=str) if isinstance(item.get(k), (dict,list)) else item.get(k) for k in keys])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for index, key in enumerate(keys, 1):
        sheet.column_dimensions[get_column_letter(index)].width = min(max(len(key)+2, 14), 36)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return Response(buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="flipkart-job-{safe_id}.xlsx"'})

@app.get("/jobs/{job_id}")
def bulk_job_status(job_id: str, offset: int = 0, limit: int = 100, _auth=Depends(require_api_key)):
    job = get_bulk_job(job_id, max(0, offset), max(1, min(limit, 500)))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job

@app.get("/products")
def products(limit: int = 100, offset: int = 0, q: str | None = None,
             category: str | None = None, status: str | None = None,
             _auth=Depends(require_api_key)):
    from sqlalchemy import text
    clauses = []
    params = {"limit": max(1, min(limit, 500)), "offset": max(0, offset)}
    if q:
        clauses.append("(LOWER(title) LIKE LOWER(:q) OR LOWER(brand) LIKE LOWER(:q) OR LOWER(url) LIKE LOWER(:q) OR LOWER(source_product_id) LIKE LOWER(:q))")
        params["q"] = f"%{q[:200]}%"
    if category:
        clauses.append("category = :category")
        params["category"] = category[:200]
    if status:
        clauses.append("scrape_status = :status")
        params["status"] = status[:40]
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with engine.connect() as con:
        total = con.execute(text("SELECT COUNT(*) FROM products" + where), params).scalar_one()
        rows = con.execute(text("SELECT id,source,source_product_id,url,title,brand,rating,review_count,selling_price,mrp,currency,category,main_image,scrape_status,scraped_at,in_stock FROM products" + where + " ORDER BY id DESC LIMIT :limit OFFSET :offset"), params).mappings().all()
        return {"total": total, "limit": params["limit"], "offset": params["offset"], "items": [dict(r) for r in rows]}

@app.get("/dashboard/summary")
def dashboard_summary(_auth=Depends(require_api_key)):
    from sqlalchemy import text
    with engine.connect() as con:
        total = con.execute(text("SELECT COUNT(*) FROM products")).scalar_one()
        by_source = con.execute(text("SELECT source, COUNT(*) AS count FROM products GROUP BY source ORDER BY count DESC")).mappings().all()
        by_category = con.execute(text("SELECT COALESCE(category,'Uncategorised') AS category, COUNT(*) AS count FROM products GROUP BY category ORDER BY count DESC LIMIT 30")).mappings().all()
        quality = con.execute(text("SELECT COUNT(*) FILTER (WHERE title IS NOT NULL AND title <> '') AS with_title, COUNT(*) FILTER (WHERE brand IS NOT NULL AND brand <> '') AS with_brand, COUNT(*) FILTER (WHERE main_image IS NOT NULL AND main_image <> '') AS with_image, COUNT(*) FILTER (WHERE rating IS NOT NULL) AS with_rating, COUNT(*) FILTER (WHERE specifications IS NOT NULL AND specifications NOT IN ('{}','')) AS with_specs FROM products")).mappings().one()
        jobs = con.execute(text("SELECT status, COUNT(*) AS count FROM bulk_jobs GROUP BY status ORDER BY count DESC")).mappings().all()
        recent = con.execute(text("SELECT id,status,total_urls,processed_urls,successful,failed,created_at FROM bulk_jobs ORDER BY created_at DESC LIMIT 10")).mappings().all()
    return {"total_products": total, "by_source": [dict(x) for x in by_source], "by_category": [dict(x) for x in by_category], "quality": dict(quality), "job_counts": [dict(x) for x in jobs], "recent_jobs": [dict(x) for x in recent]}

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    from pathlib import Path
    page = Path(__file__).parent / "dashboard.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="Dashboard assets are not installed")
    return HTMLResponse(page.read_text(encoding="utf-8"))