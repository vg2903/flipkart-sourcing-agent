from app.marketplaces.base import MarketplaceAdapter
from app.marketplaces.flipkart import FlipkartAdapter

_ADAPTERS: dict[str, MarketplaceAdapter] = {
    "flipkart": FlipkartAdapter(),
}

def get_adapter(source: str) -> MarketplaceAdapter:
    key = (source or "").strip().lower()
    adapter = _ADAPTERS.get(key)
    if adapter is None:
        raise ValueError(f"Unsupported marketplace source: {source}")
    return adapter

def supported_marketplaces() -> list[str]:
    return sorted(_ADAPTERS)
