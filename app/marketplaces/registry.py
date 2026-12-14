from app.marketplaces.base import MarketplaceAdapter
from app.marketplaces.flipkart import FlipkartAdapter
from urllib.parse import urlparse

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

def validate_marketplace_url(source: str, url: str) -> None:
    adapter = get_adapter(source)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("A valid HTTP(S) marketplace URL is required.")
    allowed = {
        "flipkart": ("flipkart.com", "www.flipkart.com"),
    }.get(adapter.name, ())
    host = parsed.hostname.lower()
    if not any(host == domain or host.endswith("." + domain) for domain in allowed):
        raise ValueError(f"URL host {host} is not allowed for marketplace {source}.")
