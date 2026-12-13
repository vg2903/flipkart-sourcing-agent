import json
from app.db import connect

def save_product(p):
    with connect() as con:
        con.execute("""
        INSERT INTO products (
          source_product_id,url,title,brand,rating,review_count,selling_price,mrp,currency,
          model,mpn,description,image_urls,specifications,category_url,scraped_at,scrape_status,raw_json
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(url) DO UPDATE SET
          title=excluded.title, brand=excluded.brand, rating=excluded.rating,
          review_count=excluded.review_count, selling_price=excluded.selling_price,
          mrp=excluded.mrp, model=excluded.model, mpn=excluded.mpn,
          description=excluded.description, image_urls=excluded.image_urls,
          specifications=excluded.specifications, category_url=excluded.category_url,
          scraped_at=excluded.scraped_at, scrape_status=excluded.scrape_status,
          raw_json=excluded.raw_json
        """, (
          p.get("source_product_id"),p["url"],p.get("title"),p.get("brand"),p.get("rating"),
          p.get("review_count"),p.get("selling_price"),p.get("mrp"),p.get("currency","INR"),
          p.get("model"),p.get("mpn"),p.get("description"),json.dumps(p.get("image_urls",[])),
          json.dumps(p.get("specifications",{})),p.get("category_url"),p["scraped_at"],
          p.get("scrape_status","success"),json.dumps(p.get("raw_json",{}))
        ))
        row = con.execute("SELECT id FROM products WHERE url=?", (p["url"],)).fetchone()
        return row["id"]

def list_products(limit=100):
    with connect() as con:
        rows = con.execute("SELECT * FROM products ORDER BY scraped_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
