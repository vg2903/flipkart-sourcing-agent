import json
from sqlalchemy import text
from app.db import engine

def save_product(p):
    sql = text("""
        INSERT INTO products (
          source,source_product_id,url,title,brand,rating,review_count,selling_price,mrp,currency,
          model,mpn,description,image_urls,specifications,category_url,scraped_at,scrape_status,raw_json
        ) VALUES (
          :source,:source_product_id,:url,:title,:brand,:rating,:review_count,:selling_price,:mrp,:currency,
          :model,:mpn,:description,:image_urls,:specifications,:category_url,:scraped_at,:scrape_status,:raw_json
        )
        ON CONFLICT(url) DO UPDATE SET
          source=excluded.source, title=excluded.title, brand=excluded.brand, rating=excluded.rating,
          review_count=excluded.review_count, selling_price=excluded.selling_price,
          mrp=excluded.mrp, currency=excluded.currency, model=excluded.model, mpn=excluded.mpn,
          description=excluded.description, image_urls=excluded.image_urls,
          specifications=excluded.specifications, category_url=excluded.category_url,
          scraped_at=excluded.scraped_at, scrape_status=excluded.scrape_status,
          raw_json=excluded.raw_json
        RETURNING id
    """)
    params = {
        "source": p.get("source", "flipkart"),
        "source_product_id": p.get("source_product_id"),
        "url": p["url"], "title": p.get("title"), "brand": p.get("brand"),
        "rating": p.get("rating"), "review_count": p.get("review_count"),
        "selling_price": p.get("selling_price"), "mrp": p.get("mrp"),
        "currency": p.get("currency", "INR"), "model": p.get("model"), "mpn": p.get("mpn"),
        "description": p.get("description"),
        "image_urls": json.dumps(p.get("image_urls", [])),
        "specifications": json.dumps(p.get("specifications", {})),
        "category_url": p.get("category_url"), "scraped_at": p["scraped_at"],
        "scrape_status": p.get("scrape_status", "success"),
        "raw_json": json.dumps(p.get("raw_json", {}))
    }
    with engine.begin() as con:
        row = con.execute(sql, params).fetchone()
        return row[0]

def list_products(limit=100):
    with engine.connect() as con:
        rows = con.execute(
            text("SELECT * FROM products ORDER BY scraped_at DESC LIMIT :limit"),
            {"limit": limit}
        ).mappings().all()
        return [dict(r) for r in rows]
