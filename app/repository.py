import json
from sqlalchemy import text
from app.db import engine

def save_product(p):
    attrs = p.get("attributes") or p.get("specifications") or {}
    if not isinstance(attrs, dict): attrs = {}
    images = p.get("images") or p.get("image_urls") or []
    if isinstance(images, str): images = [images]
    pid = p.get("product_id") or p.get("source_product_id")
    url = p.get("canonical_url") or p.get("url")
    values = {
      "source":p.get("source","flipkart"),"source_product_id":(str(p.get("source","flipkart")) + ":" + str(pid)) if pid else None,"url":url,
      "title":p.get("name") or p.get("title"),"brand":p.get("brand"),
      "rating":p.get("rating_value") if p.get("rating_value") is not None else p.get("rating"),
      "review_count":p.get("review_count"),
      "selling_price":p.get("price") if p.get("price") is not None else p.get("selling_price"),
      "mrp":p.get("regular_price") if p.get("regular_price") is not None else p.get("mrp"),
      "currency":p.get("currency","INR"),
      "model":p.get("mpn") or attrs.get("Model Number"),
      "mpn":p.get("mpn"),"description":p.get("description"),
      "image_urls":json.dumps(images,ensure_ascii=False),"specifications":json.dumps(attrs,ensure_ascii=False),
      "category_url":p.get("category_url"),"scraped_at":p.get("scraped_at"),
      "scrape_status":p.get("scrape_status","success"),
      "raw_json":json.dumps(p.get("raw_json",p),ensure_ascii=False),"in_stock":p.get("in_stock"),
      "category":p.get("category"),"main_image":p.get("main_image") or (images[0] if images else None),
      "description_html":p.get("description_html"),"color":p.get("color"),"weight":p.get("weight"),
      "features":json.dumps(p.get("features") or [],ensure_ascii=False),
      "attributes":json.dumps(attrs,ensure_ascii=False),"seller_name":p.get("seller_name"),
      "canonical_url":p.get("canonical_url") or url,"seller_rating_value":p.get("seller_rating_value"),
      "seller_tenure":p.get("seller_tenure"),"warranty":p.get("warranty"),
      "sku":p.get("sku") or (str(pid) if pid else None),"gtin":p.get("gtin"),
      "breadcrumbs":json.dumps(p.get("breadcrumbs") or [],ensure_ascii=False),
      "breadcrumb_urls":json.dumps(p.get("breadcrumb_urls") or [],ensure_ascii=False),
      "seller_url":p.get("seller_url"),"variants":json.dumps(p.get("variants") or [],ensure_ascii=False),
      "size":p.get("size"),"material":p.get("material"),"style":p.get("style")
    }
    sql=text("""
      INSERT INTO products (source,source_product_id,url,title,brand,rating,review_count,selling_price,mrp,currency,model,mpn,description,image_urls,specifications,category_url,scraped_at,scrape_status,raw_json,in_stock,category,main_image,description_html,color,weight,features,attributes,seller_name,canonical_url,seller_rating_value,seller_tenure,warranty,sku,gtin,breadcrumbs,breadcrumb_urls,seller_url,variants,size,material,style)
      VALUES (:source,:source_product_id,:url,:title,:brand,:rating,:review_count,:selling_price,:mrp,:currency,:model,:mpn,:description,:image_urls,:specifications,:category_url,:scraped_at,:scrape_status,:raw_json,:in_stock,:category,:main_image,:description_html,:color,:weight,:features,:attributes,:seller_name,:canonical_url,:seller_rating_value,:seller_tenure,:warranty,:sku,:gtin,:breadcrumbs,:breadcrumb_urls,:seller_url,:variants,:size,:material,:style)
      ON CONFLICT(url) DO UPDATE SET source=excluded.source,source_product_id=excluded.source_product_id,title=excluded.title,brand=excluded.brand,rating=excluded.rating,review_count=excluded.review_count,selling_price=excluded.selling_price,mrp=excluded.mrp,currency=excluded.currency,model=excluded.model,mpn=excluded.mpn,description=excluded.description,image_urls=excluded.image_urls,specifications=excluded.specifications,category_url=excluded.category_url,scraped_at=excluded.scraped_at,scrape_status=excluded.scrape_status,raw_json=excluded.raw_json,in_stock=excluded.in_stock,category=excluded.category,main_image=excluded.main_image,description_html=excluded.description_html,color=excluded.color,weight=excluded.weight,features=excluded.features,attributes=excluded.attributes,seller_name=excluded.seller_name,canonical_url=excluded.canonical_url,seller_rating_value=excluded.seller_rating_value,seller_tenure=excluded.seller_tenure,warranty=excluded.warranty,sku=excluded.sku,gtin=excluded.gtin,breadcrumbs=excluded.breadcrumbs,breadcrumb_urls=excluded.breadcrumb_urls,seller_url=excluded.seller_url,variants=excluded.variants,size=excluded.size,material=excluded.material,style=excluded.style
      RETURNING id
    """)
    with engine.begin() as con:
        return con.execute(sql,values).fetchone()[0]

def list_products(limit=100):
    with engine.connect() as con:
        return [dict(r) for r in con.execute(text("SELECT * FROM products ORDER BY scraped_at DESC LIMIT :limit"),{"limit":limit}).mappings().all()]
