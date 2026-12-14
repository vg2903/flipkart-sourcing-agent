from typing import Any
from app.marketplaces.base import MarketplaceAdapter
from app.scraper import scrape_product, scrape_category

class FlipkartAdapter(MarketplaceAdapter):
    name = "flipkart"

    async def scrape_product(self, url: str, category_url: str | None = None) -> dict[str, Any]:
        return await scrape_product(url, category_url)

    async def scrape_listing(self, url: str, max_pages: int = 1) -> list[dict[str, Any]]:
        return await scrape_category(url, max_pages)
