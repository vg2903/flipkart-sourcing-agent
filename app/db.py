import os
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.engine import Engine

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./flipkart_scraper.db")

# Render may provide postgres://; SQLAlchemy's psycopg 3 driver uses this scheme.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

_engine_args = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    _engine_args["connect_args"] = {"check_same_thread": False}

engine: Engine = create_engine(DATABASE_URL, **_engine_args)

def connect():
    """Return a SQLAlchemy connection. Prefer engine.begin() for writes."""
    return engine.connect()

def init_db(target_engine: Engine | None = None):
    target_engine = target_engine or engine
    if target_engine.dialect.name == "sqlite":
        product_id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
        job_id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
    else:
        product_id_type = "BIGSERIAL PRIMARY KEY"
        job_id_type = "BIGSERIAL PRIMARY KEY"

    with target_engine.begin() as con:
        con.execute(text(f"""
        CREATE TABLE IF NOT EXISTS products (
            id {product_id_type},
            source TEXT NOT NULL DEFAULT 'flipkart',
            source_product_id TEXT UNIQUE,
            url TEXT NOT NULL UNIQUE,
            title TEXT,
            brand TEXT,
            rating DOUBLE PRECISION,
            review_count INTEGER,
            selling_price DOUBLE PRECISION,
            mrp DOUBLE PRECISION,
            currency TEXT DEFAULT 'INR',
            model TEXT,
            mpn TEXT,
            description TEXT,
            image_urls TEXT,
            specifications TEXT,
            category_url TEXT,
            scraped_at TEXT NOT NULL,
            scrape_status TEXT NOT NULL DEFAULT 'success',
            raw_json TEXT
        )
        """))
        con.execute(text("""
        CREATE TABLE IF NOT EXISTS bulk_jobs (
            id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            total_urls INTEGER NOT NULL,
            processed_urls INTEGER NOT NULL DEFAULT 0,
            successful INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0,
            skipped INTEGER NOT NULL DEFAULT 0,
            batch_size INTEGER NOT NULL DEFAULT 20,
            concurrency INTEGER NOT NULL DEFAULT 2,
            category_url TEXT,
            source TEXT NOT NULL DEFAULT 'flipkart',
            error TEXT,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT
        )
        """))
        con.execute(text(f"""
        CREATE TABLE IF NOT EXISTS bulk_job_items (
            id {job_id_type},
            job_id TEXT NOT NULL REFERENCES bulk_jobs(id) ON DELETE CASCADE,
            url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            product_id BIGINT,
            error TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            UNIQUE(job_id, url)
        )
        """))
        con.execute(text("CREATE INDEX IF NOT EXISTS ix_bulk_job_items_status ON bulk_job_items(job_id, status, id)"))
        job_columns = {"concurrency": "INTEGER NOT NULL DEFAULT 2", "category_url": "TEXT", "source": "TEXT NOT NULL DEFAULT 'flipkart'", "provider": "TEXT NOT NULL DEFAULT 'native'"}
        existing_job_columns = {column["name"] for column in inspect(con).get_columns("bulk_jobs")}
        for column_name, column_type in job_columns.items():
            if column_name not in existing_job_columns:
                con.execute(text(f"ALTER TABLE bulk_jobs ADD COLUMN {column_name} {column_type}"))
        # Additive migration: preserve existing rows while adding complete Actor fields.
        product_columns = {
            "in_stock": "BOOLEAN", "category": "TEXT", "main_image": "TEXT",
            "description_html": "TEXT", "color": "TEXT", "weight": "TEXT",
            "features": "TEXT", "attributes": "TEXT", "seller_name": "TEXT",
            "canonical_url": "TEXT", "seller_rating_value": "DOUBLE PRECISION",
            "seller_tenure": "TEXT", "warranty": "TEXT", "sku": "TEXT",
            "gtin": "TEXT", "breadcrumbs": "TEXT", "breadcrumb_urls": "TEXT",
            "seller_url": "TEXT", "variants": "TEXT", "size": "TEXT",
            "material": "TEXT", "style": "TEXT",
            "listing_id": "TEXT", "rating_count": "INTEGER", "discount_percent": "DOUBLE PRECISION",
            "special_price": "BOOLEAN", "availability": "TEXT", "price_with_offers": "DOUBLE PRECISION",
            "offer_count": "INTEGER", "seller_id": "TEXT", "seller_products_sold": "TEXT",
            "seller_quality_score": "TEXT", "seller_speed_score": "TEXT",
            "is_flipkart_assured": "BOOLEAN", "is_flipkart_fulfilled": "BOOLEAN",
            "cod_available": "BOOLEAN", "no_cost_emi": "BOOLEAN", "delivery_by": "TEXT",
            "delivery_days": "INTEGER", "image_count": "INTEGER", "video_count": "INTEGER",
            "question_count": "INTEGER", "answer_count": "INTEGER", "rating_histogram": "TEXT",
            "parameter_ratings": "TEXT", "policies": "TEXT", "offers": "TEXT",
            "manufacturer_info": "TEXT", "variant_attributes": "TEXT",
            "return_policy": "TEXT", "pre_book": "BOOLEAN"
        }
        existing_columns = {column["name"] for column in inspect(con).get_columns("products")}
        for column_name, column_type in product_columns.items():
            if column_name not in existing_columns:
                con.execute(text(f"ALTER TABLE products ADD COLUMN {column_name} {column_type}"))

        con.execute(text(f"""
        CREATE TABLE IF NOT EXISTS scrape_jobs (
            id {job_id_type},
            input_url TEXT NOT NULL,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL,
            products_found INTEGER DEFAULT 0,
            error TEXT,
            created_at TEXT NOT NULL
        )
        """))
