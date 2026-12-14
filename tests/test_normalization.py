import unittest
from app.normalization import normalize_product
from app.marketplaces.registry import supported_marketplaces, validate_marketplace_url

class ProductNormalizationTests(unittest.TestCase):
    def test_maps_actor_style_fields_and_preserves_unknown_source_fields(self):
        source = {
            "url": "https://www.flipkart.com/p/itm123",
            "product_id": "SKU123",
            "name": "Test drill",
            "price": 1250,
            "regular_price": 1800,
            "images": ["https://example.test/1.jpg"],
            "attributes": {"Power": "600 W"},
            "rating_value": 4.2,
            "review_count": 19,
            "gtin": "1234567890123",
            "custom_actor_field": "keep-me"
        }
        result = normalize_product(source, "flipkart")
        self.assertEqual(result["title"], "Test drill")
        self.assertEqual(result["selling_price"], 1250)
        self.assertEqual(result["mrp"], 1800)
        self.assertEqual(result["main_image"], "https://example.test/1.jpg")
        self.assertEqual(result["attributes"]["Power"], "600 W")
        self.assertEqual(result["gtin"], "1234567890123")
        self.assertEqual(result["custom_actor_field"], "keep-me")
        self.assertEqual(result["raw_json"]["custom_actor_field"], "keep-me")

    def test_unknown_fields_are_null_not_fabricated(self):
        result = normalize_product({"url": "https://www.flipkart.com/p/itm123"}, "flipkart")
        self.assertIsNone(result["seller_tenure"])
        self.assertIsNone(result["mpn"])
        self.assertEqual(result["features"], [])

class MarketplaceRegistryTests(unittest.TestCase):
    def test_only_flipkart_is_advertised_until_other_adapters_exist(self):
        self.assertEqual(supported_marketplaces(), ["flipkart"])

    def test_rejects_non_marketplace_hosts(self):
        with self.assertRaises(ValueError):
            validate_marketplace_url("flipkart", "https://example.com/product")

    def test_accepts_flipkart_product_url(self):
        validate_marketplace_url("flipkart", "https://www.flipkart.com/product/p/itm123")

if __name__ == "__main__":
    unittest.main()
