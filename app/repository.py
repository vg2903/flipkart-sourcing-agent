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
      "size":p.get("size"),"material":p.get("material"),"style":p.get("style"),
      "listing_id":p.get("listing_id"),"rating_count":p.get("rating_count"),
      "discount_percent":p.get("discount_percent"),"special_price":p.get("special_price"),
      "availability":p.get("availability"),"price_with_offers":p.get("price_with_offers"),
      "offer_count":p.get("offer_count"),"seller_id":p.get("seller_id"),
      "seller_products_sold":p.get("seller_products_sold"),
      "seller_quality_score":p.get("seller_quality_score"),"seller_speed_score":p.get("seller_speed_score"),
      "is_flipkart_assured":p.get("is_flipkart_assured"),"is_flipkart_fulfilled":p.get("is_flipkart_fulfilled"),
      "cod_available":p.get("cod_available"),"no_cost_emi":p.get("no_cost_emi"),
      "delivery_by":p.get("delivery_by"),"delivery_days":p.get("delivery_days"),
      "image_count":p.get("image_count"),"video_count":p.get("video_count"),
      "question_count":p.get("question_count"),"answer_count":p.get("answer_count"),
      "rating_histogram":json.dumps(p.get("rating_histogram"),ensure_ascii=False) if p.get("rating_histogram") is not None else None,
      "parameter_ratings":json.dumps(p.get("parameter_ratings"),ensure_ascii=False) if p.get("parameter_ratings") is not None else None,
      "policies":json.dumps(p.get("policies") or [],ensure_ascii=False),
      "offers":json.dumps(p.get("offers") or [],ensure_ascii=False),
      "manufacturer_info":json.dumps(p.get("manufacturer_info") or {},ensure_ascii=False),
      "variant_attributes":json.dumps(p.get("variant_attributes") or {},ensure_ascii=False),
      "return_policy":p.get("return_policy"),"pre_book":p.get("pre_book")
    }
    sql=text("""
      INSERT INTO products (source,source_product_id,url,title,brand,rating,review_count,selling_price,mrp,currency,model,mpn,description,image_urls,specifications,category_url,scraped_at,scrape_status,raw_json,in_stock,category,main_image,description_html,color,weight,features,attributes,seller_name,canonical_url,seller_rating_value,seller_tenure,warranty,sku,gtin,breadcrumbs,breadcrumb_urls,seller_url,variants,size,material,style,listing_id,rating_count,discount_percent,special_price,availability,price_with_offers,offer_count,seller_id,seller_products_sold,seller_quality_score,seller_speed_score,is_flipkart_assured,is_flipkart_fulfilled,cod_available,no_cost_emi,delivery_by,delivery_days,image_count,video_count,question_count,answer_count,rating_histogram,parameter_ratings,policies,offers,manufacturer_info,variant_attributes,return_policy,pre_book)
      VALUES (:source,:source_product_id,:url,:title,:brand,:rating,:review_count,:selling_price,:mrp,:currency,:model,:mpn,:description,:image_urls,:specifications,:category_url,:scraped_at,:scrape_status,:raw_json,:in_stock,:category,:main_image,:description_html,:color,:weight,:features,:attributes,:seller_name,:canonical_url,:seller_rating_value,:seller_tenure,:warranty,:sku,:gtin,:breadcrumbs,:breadcrumb_urls,:seller_url,:variants,:size,:material,:style,:listing_id,:rating_count,:discount_percent,:special_price,:availability,:price_with_offers,:offer_count,:seller_id,:seller_products_sold,:seller_quality_score,:seller_speed_score,:is_flipkart_assured,:is_flipkart_fulfilled,:cod_available,:no_cost_emi,:delivery_by,:delivery_days,:image_count,:video_count,:question_count,:answer_count,:rating_histogram,:parameter_ratings,:policies,:offers,:manufacturer_info,:variant_attributes,:return_policy,:pre_book)
      ON CONFLICT(url) DO UPDATE SET source=excluded.source,source_product_id=excluded.source_product_id,title=excluded.title,brand=excluded.brand,rating=excluded.rating,review_count=excluded.review_count,selling_price=excluded.selling_price,mrp=excluded.mrp,currency=excluded.currency,model=excluded.model,mpn=excluded.mpn,description=excluded.description,image_urls=excluded.image_urls,specifications=excluded.specifications,category_url=excluded.category_url,scraped_at=excluded.scraped_at,scrape_status=excluded.scrape_status,raw_json=excluded.raw_json,in_stock=excluded.in_stock,category=excluded.category,main_image=excluded.main_image,description_html=excluded.description_html,color=excluded.color,weight=excluded.weight,features=excluded.features,attributes=excluded.attributes,seller_name=excluded.seller_name,canonical_url=excluded.canonical_url,seller_rating_value=excluded.seller_rating_value,seller_tenure=excluded.seller_tenure,warranty=excluded.warranty,sku=excluded.sku,gtin=excluded.gtin,breadcrumbs=excluded.breadcrumbs,breadcrumb_urls=excluded.breadcrumb_urls,seller_url=excluded.seller_url,variants=excluded.variants,size=excluded.size,material=excluded.material,style=excluded.style,listing_id=excluded.listing_id,rating_count=excluded.rating_count,discount_percent=excluded.discount_percent,special_price=excluded.special_price,availability=excluded.availability,price_with_offers=excluded.price_with_offers,offer_count=excluded.offer_count,seller_id=excluded.seller_id,seller_products_sold=excluded.seller_products_sold,seller_quality_score=excluded.seller_quality_score,seller_speed_score=excluded.seller_speed_score,is_flipkart_assured=excluded.is_flipkart_assured,is_flipkart_fulfilled=excluded.is_flipkart_fulfilled,cod_available=excluded.cod_available,no_cost_emi=excluded.no_cost_emi,delivery_by=excluded.delivery_by,delivery_days=excluded.delivery_days,image_count=excluded.image_count,video_count=excluded.video_count,question_count=excluded.question_count,answer_count=excluded.answer_count,rating_histogram=excluded.rating_histogram,parameter_ratings=excluded.parameter_ratings,policies=excluded.policies,offers=excluded.offers,manufacturer_info=excluded.manufacturer_info,variant_attributes=excluded.variant_attributes,return_policy=excluded.return_policy,pre_book=excluded.pre_book
      RETURNING id
    """)
    with engine.begin() as con:
        return con.execute(sql,values).fetchone()[0]

def list_products(limit=100):
    with engine.connect() as con:
        return [dict(r) for r in con.execute(text("SELECT * FROM products ORDER BY scraped_at DESC LIMIT :limit"),{"limit":limit}).mappings().all()]
