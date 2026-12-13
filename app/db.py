import sqlite3
from pathlib import Path
from app.config import settings

DB_PATH = settings.database_url.replace("sqlite:///", "", 1)

def connect():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL DEFAULT 'flipkart',
            source_product_id TEXT UNIQUE,
            url TEXT NOT NULL UNIQUE,
            title TEXT,
            brand TEXT,
            rating REAL,
            review_count INTEGER,
            selling_price REAL,
            mrp REAL,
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
        """)
        con.execute("""
        CREATE TABLE IF NOT EXISTS scrape_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            input_url TEXT NOT NULL,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL,
            products_found INTEGER DEFAULT 0,
            error TEXT,
            created_at TEXT NOT NULL
        )
        """)
