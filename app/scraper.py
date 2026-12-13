import asyncio, json, re, time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
from playwright.async_api import async_playwright
from app.config import settings

PRODUCT_PATH = re.compile(r"/p/[a-zA-Z0-9]+")

def clean_text(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return str(value)
    return re.sub(r"\\s+", " ", str(value)).strip() or None

def number(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[\\d,]+(?:\\.\\d+)?", str(value).replace(",", ""))
    try:
        return float(match.group()) if match else None
    except ValueError:
        return None

def walk_jsonld(obj):
    if isinstance(obj, list):
        for item in obj:
            yield from walk_jsonld(item)
    elif isinstance(obj, dict):
        typ = obj.get("@type")
        if typ == "Product" or (isinstance(typ, list) and "Product" in typ):
            yield obj
        for value in obj.values():
            if isinstance(value, (dict, list)):
                yield from walk_jsonld(value)

async def open_page(browser, url):
    page = await browser.new_page(user_agent=settings.user_agent, viewport={"width": 1440, "height": 1000})
    response = await page.goto(url, wait_until="domcontentloaded", timeout=settings.navigation_timeout_ms)
    await page.wait_for_timeout(1800)
    return page, response

async def scrape_category(url, max_pages=3):
    found = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=settings.headless)
        try:
            for page_no in range(max(1, min(max_pages, 10))):
                page_url = url if page_no == 0 else add_page(url, page_no + 1)
                page, response = await open_page(browser, page_url)
                try:
                    if response and response.status in (403, 429):
                        raise RuntimeError(f"Flipkart returned HTTP {response.status}; stopping to respect access controls.")
                    links = await page.locator("a[href*='/p/']").evaluate_all(
                        "(els) => els.map(a => a.href).filter(Boolean)"
                    )
                    for link in links:
                        clean = link.split("?")[0]
                        if urlparse(clean).netloc.endswith("flipkart.com") and PRODUCT_PATH.search(urlparse(clean).path):
                            found[clean] = {"url": clean, "category_url": url}
                finally:
                    await page.close()
                await asyncio.sleep(settings.request_delay_seconds)
        finally:
            await browser.close()
    return list(found.values())

def add_page(url, page_no):
    sep = "&" if "?" in url else "?"
    return f"{url}{sep} page={page_no}".replace(" ", "")

async def scrape_product(url, category_url=None):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=settings.headless)
        try:
            page, response = await open_page(browser, url)
            try:
                if response and response.status in (403, 429):
                    raise RuntimeError(f"Flipkart returned HTTP {response.status}; stopping to respect access controls.")
                payload = await page.evaluate("""() => {
                  const metas = {};
                  document.querySelectorAll('meta').forEach(m => {
                    const k = m.getAttribute('property') || m.getAttribute('name');
                    if (k && m.content) metas[k] = m.content;
                  });
                  const jsonld = [...document.querySelectorAll('script[type="application/ld+json"]')]
                    .map(s => { try { return JSON.parse(s.textContent); } catch(e) { return null; } }).filter(Boolean);
                  return {title: document.title, metas, jsonld, bodyText: document.body.innerText.slice(0, 12000)};
                }""")
                product = next(walk_jsonld(payload["jsonld"]), {})
                offers = product.get("offers", {})
                if isinstance(offers, list):
                    offers = offers[0] if offers else {}
                aggregate = product.get("aggregateRating", {})
                title = clean_text(product.get("name")) or payload["metas"].get("og:title") or payload["title"]
                image = product.get("image") or payload["metas"].get("og:image")
                if isinstance(image, str): images = [image]
                else: images = image or []
                description = clean_text(product.get("description")) or payload["metas"].get("og:description")
                price = number(offers.get("price") if isinstance(offers, dict) else None)
                rating = number(aggregate.get("ratingValue"))
                reviews = number(aggregate.get("reviewCount") or aggregate.get("ratingCount"))
                return {
                    "source": "flipkart",
                    "source_product_id": None,
                    "url": url.split("?")[0],
                    "title": title,
                    "brand": clean_text(product.get("brand", {}).get("name") if isinstance(product.get("brand"), dict) else product.get("brand")),
                    "rating": rating,
                    "review_count": int(reviews) if reviews is not None else None,
                    "selling_price": price,
                    "mrp": None,
                    "currency": clean_text(offers.get("priceCurrency") if isinstance(offers, dict) else None) or "INR",
                    "model": clean_text(product.get("model")),
                    "mpn": clean_text(product.get("mpn") or product.get("sku")),
                    "description": description,
                    "image_urls": images,
                    "specifications": {},
                    "category_url": category_url,
                    "scraped_at": datetime.now(timezone.utc).isoformat(),
                    "scrape_status": "success",
                    "raw_json": payload
                }
            finally:
                await page.close()
        finally:
            await browser.close()
