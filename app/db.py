import os
from sqlalchemy import create_engine, text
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

def init_db():
    if engine.dialect.name == "sqlite":
        product_id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
        job_id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
    else:
        product_id_type = "BIGSERIAL PRIMARY KEY"
        job_id_type = "BIGSERIAL PRIMARY KEY"

    with engine.begin() as con:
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
