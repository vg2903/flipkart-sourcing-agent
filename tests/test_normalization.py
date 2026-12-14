import unittest
from sqlalchemy import create_engine, text, inspect
from app.normalization import normalize_product
from app.marketplaces.registry import supported_marketplaces, validate_marketplace_url
from app.db import init_db

class ProductNormalizationTests(unittest.TestCase):
    def test_maps_actor_fields_and_preserves_unknown_fields(self):
        source={"url":"https://www.flipkart.com/p/itm123","product_id":"SKU123","name":"Test drill",
                "price":1250,"regular_price":1800,"images":["https://example.test/1.jpg"],
                "attributes":{"Power":"600 W"},"rating_value":4.2,"review_count":19,
                "gtin":"1234567890123","custom_actor_field":"keep-me"}
        result=normalize_product(source,"flipkart")
        self.assertEqual(result["title"],"Test drill")
        self.assertEqual(result["selling_price"],1250)
        self.assertEqual(result["mrp"],1800)
        self.assertEqual(result["main_image"],"https://example.test/1.jpg")
        self.assertEqual(result["gtin"],"1234567890123")
        self.assertEqual(result["raw_json"]["custom_actor_field"],"keep-me")

    def test_missing_values_are_not_fabricated(self):
        result=normalize_product({"url":"https://www.flipkart.com/p/itm123"},"flipkart")
        self.assertIsNone(result["seller_tenure"])
        self.assertIsNone(result["mpn"])
        self.assertEqual(result["features"],[])


    def test_maps_reference_actor_camel_case_fields(self):
        actor = {
            "url": "https://www.flipkart.com/sample/p/itm123?pid=ABC123",
            "pid": "ABC123",
            "title": "Sample drill",
            "price": 3488,
            "mrp": 10330,
            "currency": "INR",
            "inStock": True,
            "brand": "Hillgrove",
            "category": ["Home Improvement", "Tools", "Power Tools", "Power Drills"],
            "images": ["https://images.example/1.jpg", "https://images.example/2.jpg"],
            "sellerName": "WalkersTechnologies",
            "sellerRating": 3.9,
            "sellerYears": "6 years with Flipkart",
            "rating": 4.2,
            "reviewCount": 125,
            "highlights": ["1200 W motor"],
            "specifications": {"General": {"Model Number": "HYC22", "Color": "Black"},
                               "Dimensions": {"Weight": "5.5 kg"}},
            "warranty": {"Warranty Summary": "1 year"},
            "scrapedAt": "2026-12-14T07:00:00Z",
            "variants": [{"pid": "ABC123"}],
            "unknownActorField": "preserve"
        }
        result = normalize_product(actor, "flipkart")
        self.assertEqual(result["product_id"], "ABC123")
        self.assertEqual(result["name"], "Sample drill")
        self.assertEqual(result["selling_price"], 3488)
        self.assertEqual(result["mrp"], 10330)
        self.assertTrue(result["in_stock"])
        self.assertEqual(result["category"], "Power Drills")
        self.assertEqual(result["breadcrumbs"], actor["category"])
        self.assertEqual(result["seller_name"], "WalkersTechnologies")
        self.assertEqual(result["seller_rating_value"], 3.9)
        self.assertEqual(result["seller_tenure"], "6 years with Flipkart")
        self.assertEqual(result["mpn"], "HYC22")
        self.assertEqual(result["color"], "Black")
        self.assertEqual(result["weight"], "5.5 kg")
        self.assertEqual(result["warranty"], "1 year")
        self.assertEqual(result["scraped_at"], actor["scrapedAt"])
        self.assertEqual(result["raw_json"]["unknownActorField"], "preserve")

class MarketplaceRegistryTests(unittest.TestCase):
    def test_only_implemented_marketplaces_are_advertised(self):
        self.assertEqual(supported_marketplaces(),["flipkart"])
    def test_rejects_non_marketplace_hosts(self):
        with self.assertRaises(ValueError):
            validate_marketplace_url("flipkart","https://example.com/product")
    def test_accepts_flipkart_product_url(self):
        validate_marketplace_url("flipkart","https://www.flipkart.com/product/p/itm123")

class DatabaseMigrationTests(unittest.TestCase):
    def test_legacy_schema_migrates_additively_and_is_idempotent(self):
        test_engine=create_engine("sqlite:///:memory:")
        with test_engine.begin() as con:
            con.execute(text("""CREATE TABLE products (
                id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL DEFAULT 'flipkart',
                source_product_id TEXT UNIQUE, url TEXT NOT NULL UNIQUE, title TEXT, brand TEXT,
                rating DOUBLE PRECISION, review_count INTEGER, selling_price DOUBLE PRECISION,
                mrp DOUBLE PRECISION, currency TEXT DEFAULT 'INR', model TEXT, mpn TEXT,
                description TEXT, image_urls TEXT, specifications TEXT, category_url TEXT,
                scraped_at TEXT NOT NULL, scrape_status TEXT NOT NULL DEFAULT 'success', raw_json TEXT)"""))
            con.execute(text("INSERT INTO products (url,title,scraped_at) VALUES ('https://example.test/p/1','Legacy product','2026-01-01')"))
            con.execute(text("""CREATE TABLE bulk_jobs (
                id TEXT PRIMARY KEY,status TEXT NOT NULL,total_urls INTEGER NOT NULL,
                processed_urls INTEGER NOT NULL DEFAULT 0,successful INTEGER NOT NULL DEFAULT 0,
                failed INTEGER NOT NULL DEFAULT 0,skipped INTEGER NOT NULL DEFAULT 0,
                batch_size INTEGER NOT NULL DEFAULT 20,concurrency INTEGER NOT NULL DEFAULT 2,
                category_url TEXT,error TEXT,created_at TEXT NOT NULL,started_at TEXT,finished_at TEXT)"""))
        init_db(test_engine)
        init_db(test_engine)
        inspector=inspect(test_engine)
        product_cols={c["name"] for c in inspector.get_columns("products")}
        job_cols={c["name"] for c in inspector.get_columns("bulk_jobs")}
        self.assertTrue({"gtin","breadcrumbs","breadcrumb_urls","seller_url","variants","size","material","style"} <= product_cols)
        self.assertIn("source",job_cols)
        with test_engine.connect() as con:
            self.assertEqual(con.execute(text("SELECT title FROM products WHERE url='https://example.test/p/1'")).scalar_one(),"Legacy product")
        test_engine.dispose()

if __name__ == "__main__":
    unittest.main()
