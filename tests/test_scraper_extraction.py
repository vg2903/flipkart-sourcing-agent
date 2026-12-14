import unittest
from app.scraper import extract_product_page

class MockProductPage:
    async def evaluate(self, script):
        return {
            "title": "Sample Product | Flipkart",
            "metas": {"og:title": "Sample Product", "og:description": "A useful product description", "og:image": "https://img.example/main.jpg"},
            "jsonld": [{
                "@type": "Product",
                "name": "Sample Product",
                "brand": {"name": "Sample Brand"},
                "sku": "SKU-123",
                "mpn": "MODEL-123",
                "category": "Power Tools",
                "image": ["https://img.example/main.jpg", "https://img.example/second.jpg"],
                "description": "A useful product description",
                "offers": {"price": "1234", "priceCurrency": "INR", "availability": "https://schema.org/InStock"},
                "mrp": 1800,
                "aggregateRating": {"ratingValue": "4.4", "reviewCount": "125"},
                "gtin13": "1234567890123"
            }],
            "embedded": [],
            "specs": {"Model Number": "MODEL-123", "Color": "Black", "Weight": "2 kg", "Warranty Summary": "1 year"},
            "images": ["https://img.example/main.jpg", "https://img.example/second.jpg"],
            "breadcrumbs": [{"name": "Home", "url": "https://www.flipkart.com/"}, {"name": "Power Tools", "url": "https://www.flipkart.com/power-tools"}],
            "features": ["1200 W motor", "Variable speed"],
            "bodyText": "Sold By\nSample Seller\n6 years with Flipkart\nSeller rating 4.5\nAdd to cart",
            "bodyHtml": "<p>A useful product description</p>",
            "canonical": "https://www.flipkart.com/sample-product/p/itm123"
        }

class ScraperSchemaTests(unittest.IsolatedAsyncioTestCase):
    async def test_extracts_all_27_actor_detail_fields(self):
        product = await extract_product_page(MockProductPage(), "https://www.flipkart.com/sample-product/p/itm123")
        expected = {
            "url", "product_id", "name", "price", "regular_price", "currency", "in_stock",
            "sku", "mpn", "brand", "category", "main_image", "images", "description",
            "description_html", "color", "weight", "features", "attributes", "rating_value",
            "review_count", "seller_name", "canonical_url", "scraped_at",
            "seller_rating_value", "seller_tenure", "warranty"
        }
        self.assertTrue(expected <= product.keys(), sorted(expected - product.keys()))
        self.assertEqual(product["name"], "Sample Product")
        self.assertEqual(product["price"], 1234)
        self.assertEqual(product["regular_price"], 1800)
        self.assertEqual(product["in_stock"], True)
        self.assertEqual(product["brand"], "Sample Brand")
        self.assertEqual(product["rating_value"], 4.4)
        self.assertEqual(product["review_count"], 125)
        self.assertEqual(product["seller_name"], "Sample Seller")
        self.assertEqual(product["seller_tenure"], "6 years with Flipkart")
        self.assertEqual(product["seller_rating_value"], 4.5)
        self.assertEqual(product["warranty"], "1 year")
        self.assertEqual(product["gtin"], "1234567890123")
        self.assertEqual(product["features"], ["1200 W motor", "Variable speed"])
        self.assertEqual(product["breadcrumbs"], ["Home", "Power Tools"])
        self.assertEqual(product["main_image"], "https://img.example/main.jpg")

if __name__ == "__main__":
    unittest.main()
