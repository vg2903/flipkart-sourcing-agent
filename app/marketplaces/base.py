from abc import ABC, abstractmethod
from typing import Any

class MarketplaceAdapter(ABC):
    """Contract shared by marketplace-specific extraction adapters."""
    name: str

    @abstractmethod
    async def scrape_product(self, url: str, category_url: str | None = None) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def scrape_listing(self, url: str, max_pages: int = 1) -> list[dict[str, Any]]:
        raise NotImplementedError
