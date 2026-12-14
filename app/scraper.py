import asyncio
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
from playwright.async_api import async_playwright
from app.config import settings

PRODUCT_PATH = re.compile(r"/p/[a-zA-Z0-9]+")
PRICE_RE = re.compile(r"(?:₹|Rs\.?\s*)([\d,]+(?:\.\d{1,2})?)", re.I)

def clean_text(value):
    if value is None: return None
    if isinstance(value, (int, float)): return str(value)
    return re.sub(r"\s+", " ", str(value)).strip() or None

def number(value):
    if value is None: return None
    if isinstance(value, (int, float)): return float(value)
    raw = str(value).replace(",", "")
    match = re.search(r"\d+(?:\.\d+)?", raw)
    try: return float(match.group()) if match else None
    except ValueError: return None

def walk_jsonld(obj):
    if isinstance(obj, list):
        for item in obj: yield from walk_jsonld(item)
    elif isinstance(obj, dict):
        typ = obj.get("@type")
        if typ == "Product" or (isinstance(typ, list) and "Product" in typ): yield obj
        for value in obj.values():
            if isinstance(value, (dict, list)): yield from walk_jsonld(value)

def deep_find_products(obj):
    """Find product-like objects in embedded application state without assuming one framework."""
    found = []
    if isinstance(obj, dict):
        keys = {str(k).lower() for k in obj}
        if ({"title", "name"} & keys) and ({"price", "sellingprice", "mrp", "images", "image"} & keys):
            found.append(obj)
        for v in obj.values():
            found.extend(deep_find_products(v))
    elif isinstance(obj, list):
        for v in obj: found.extend(deep_find_products(v))
    return found

def product_id_from_url(url):
    query = parse_qs(urlparse(url).query)
    pid = (query.get("pid") or [None])[0]
    if pid: return pid
    match = re.search(r"/p/([a-zA-Z0-9]+)", urlparse(url).path)
    return match.group(1) if match else None

def category_from_url(url):
    # Product URL slugs are not trustworthy category labels.
    parts = [p for p in urlparse(url).path.split("/") if p]
    if "p" in parts:
        return None
    return parts[-1] if parts else None

async def open_page(browser, url):
    page = await browser.new_page(user_agent=settings.user_agent, viewport={"width": 1440, "height": 1000})
    response = await page.goto(url, wait_until="domcontentloaded", timeout=settings.navigation_timeout_ms)
    if response and response.status in (403, 429):
        await page.close()
        raise RuntimeError(f"Flipkart returned HTTP {response.status}; stopping to respect access controls.")
    await page.wait_for_timeout(1500)
    return page, response

async def extract_product_page(page, url, category_url=None):
    payload = await page.evaluate("""() => {
      const metas = {};
      document.querySelectorAll('meta').forEach(m => {
        const k = m.getAttribute('property') || m.getAttribute('name');
        if (k && m.content) metas[k] = m.content;
      });
      const jsonld = [...document.querySelectorAll('script[type="application/ld+json"]')]
        .map(s => { try { return JSON.parse(s.textContent); } catch(e) { return null; } }).filter(Boolean);
      const embedded = [];
      for (const s of document.scripts) {
        const t = s.textContent || '';
        if (t.length > 100 && (t.includes('productInfo') || t.includes('sellingPrice') || t.includes('mrp') || t.includes('productData'))) {
          try { embedded.push(JSON.parse(t)); } catch(e) {}
        }
      }
      const specs = {};
      document.querySelectorAll('table tr').forEach(tr => {
        const cells = [...tr.querySelectorAll('th,td')].map(x => (x.innerText || '').trim()).filter(Boolean);
        if (cells.length >= 2) specs[cells[0]] = cells.slice(1).join(' ');
      });
      document.querySelectorAll('._1h-YnS, ._3k-BhJ, ._14cfIKO, ._2RngUh').forEach(section => {
        const heading = section.querySelector('div,span');
        const label = (heading?.innerText || '').trim();
        if (label) {
          const pairs = [...section.querySelectorAll('tr')];
          pairs.forEach(tr => {
            const c = [...tr.querySelectorAll('td,th')].map(x => (x.innerText || '').trim()).filter(Boolean);
            if (c.length >= 2) specs[c[0]] = c.slice(1).join(' ');
          });
        }
      });
      const images = [...document.querySelectorAll('img')].map(i => i.getAttribute('src') || i.getAttribute('data-src'))
        .filter(x => x && /rukmini|flixcart|image/i.test(x));
      const breadcrumbs = [...document.querySelectorAll('nav a, [aria-label*="breadcrumb" i] a')].map(a => ({
        name:(a.innerText || a.getAttribute('title') || '').trim(), url:a.href
      })).filter(x => x.name && x.url);
      const featureNodes = [...document.querySelectorAll('._2cM9lP li, ._2418kt li, [class*="feature"] li')];
      const features = featureNodes.map(x => (x.innerText || '').trim()).filter(Boolean);
      const text = document.body?.innerText || '';
      return {title:document.title, metas, jsonld, embedded, specs, images:[...new Set(images)], breadcrumbs, features, bodyText:text.slice(0,30000),
        bodyHtml:document.querySelector('meta[property="og:description"]')?.content || null,
        canonical:document.querySelector('link[rel="canonical"]')?.href || location.href};
    }""")
    jsonld_products = list(walk_jsonld(payload.get("jsonld", [])))
    embedded_products = []
    for state in payload.get("embedded", []): embedded_products.extend(deep_find_products(state))
    product = jsonld_products[0] if jsonld_products else (embedded_products[0] if embedded_products else {})
    offers = product.get("offers", {}) if isinstance(product, dict) else {}
    if isinstance(offers, list): offers = offers[0] if offers else {}
    aggregate = product.get("aggregateRating", {}) if isinstance(product, dict) else {}
    if not isinstance(aggregate, dict): aggregate = {}
    metas = payload.get("metas", {})
    body = payload.get("bodyText", "")
    name = clean_text(product.get("name") or product.get("title")) or metas.get("og:title") or payload.get("title")
    brand = product.get("brand")
    if isinstance(brand, dict): brand = brand.get("name")
    brand = clean_text(brand)
    attrs = dict(payload.get("specs") or {})
    additional = product.get("additionalProperty") or []
    if isinstance(additional, dict): additional = [additional]
    for prop in additional:
        if isinstance(prop, dict) and prop.get("name"):
            attrs[clean_text(prop["name"])] = clean_text(prop.get("value"))
    images = product.get("image") or payload.get("images") or []
    if isinstance(images, str): images = [images]
    images = [x.get("url") or x.get("contentUrl") if isinstance(x, dict) else x for x in images]
    images = list(dict.fromkeys([x for x in images if isinstance(x, str) and x.startswith(("http://", "https://"))]))
    main_image = metas.get("og:image") or (images[0] if images else None)
    if main_image and main_image not in images: images.insert(0, main_image)
    price = number(offers.get("price") if isinstance(offers, dict) else None)
    if price is None:
        price = number(product.get("price") or product.get("sellingPrice"))
    if price is None:
        match = PRICE_RE.search(body)
        price = number(match.group(1)) if match else None
    mrp = number(product.get("mrp") or product.get("regularPrice") or product.get("listPrice"))
    rating = number(aggregate.get("ratingValue") or product.get("ratingValue"))
    reviews = number(aggregate.get("reviewCount") or aggregate.get("ratingCount") or product.get("reviewCount"))
    description = clean_text(product.get("description")) or metas.get("og:description")
    description_html = f"<p>{description}</p>" if description else None
    availability = str(offers.get("availability", "")).lower() if isinstance(offers, dict) else ""
    in_stock = True if "instock" in availability else (False if "outofstock" in availability else None)
    if in_stock is None:
        if re.search(r"out of stock|currently unavailable|sold out", body, re.I):
            in_stock = False
        elif re.search(r"add to cart|buy now|in stock", body, re.I):
            in_stock = True
    pid = product_id_from_url(url)
    sku = clean_text(product.get("sku") or product.get("productId") or pid)
    mpn = clean_text(product.get("mpn") or attrs.get("Model Number") or attrs.get("Model Name"))
    warranty = clean_text(attrs.get("Warranty Summary") or attrs.get("Warranty"))
    color = clean_text(attrs.get("Color") or attrs.get("Colour"))
    weight = clean_text(attrs.get("Weight") or attrs.get("Net Weight"))
    rating_match = re.search(r"(\d(?:\.\d)?)\s*★", body)
    if rating is None and rating_match: rating = number(rating_match.group(1))
    review_match = re.search(r"([\d,]+)\s*(?:Ratings|Reviews)", body, re.I)
    if reviews is None and review_match: reviews = number(review_match.group(1))
    seller = None
    seller_match = re.search(r"Sold By\s*([^\n]+)", body, re.I)
    if seller_match: seller = clean_text(seller_match.group(1))
    tenure_match = re.search(r"(\d+\s+(?:year|month)s?\s+with\s+Flipkart)", body, re.I)
    seller_tenure = clean_text(tenure_match.group(1)) if tenure_match else None
    seller_rating_match = re.search(r"(?:seller rating|seller score)[^0-9]{0,20}([0-5](?:\.\d)?)", body, re.I)
    seller_rating = number(seller_rating_match.group(1)) if seller_rating_match else None
    return {
      "url": url.split("?")[0], "product_id": pid, "name": clean_text(name),
      "price": price, "regular_price": mrp, "currency": clean_text(offers.get("priceCurrency") if isinstance(offers,dict) else None) or "INR",
      "in_stock": in_stock, "sku": sku, "mpn": mpn, "brand": brand,
      "category": clean_text(product.get("category")) or (clean_text(payload.get("breadcrumbs", [])[-1].get("name")) if payload.get("breadcrumbs") else category_from_url(url)), "main_image": main_image, "images": images,
      "description": description, "description_html": description_html, "color": color,
      "weight": weight, "features": payload.get("features") or [], "attributes": attrs,
      "gtin": product.get("gtin13") or product.get("gtin12") or product.get("gtin14") or product.get("gtin"),
      "size": clean_text(attrs.get("Size")),
      "material": clean_text(attrs.get("Material")),
      "style": clean_text(attrs.get("Style")),
      "breadcrumbs": [x.get("name") for x in payload.get("breadcrumbs", [])],
      "breadcrumb_urls": [x.get("url") for x in payload.get("breadcrumbs", [])],
      "variants": product.get("isVariantOf") or product.get("hasVariant") or [],
      "seller_url": None,
      "rating_value": rating, "review_count": int(reviews) if reviews is not None else None,
      "seller_name": seller, "canonical_url": payload.get("canonical") or url.split("?")[0],
      "scraped_at": datetime.now(timezone.utc).isoformat(),
      "seller_rating_value": seller_rating, "seller_tenure": seller_tenure, "warranty": warranty,
      "source": "flipkart", "source_product_id": pid, "title": clean_text(name),
      "selling_price": price, "mrp": mrp, "rating": rating, "model": mpn,
      "mpn": mpn, "description_text": description, "image_urls": images,
      "specifications": attrs, "category_url": category_url, "scrape_status": "success",
      "raw_json": {"page_meta": metas, "jsonld": payload.get("jsonld"), "embedded_state": payload.get("embedded")}
    }

async def scrape_category(url, max_pages=1):
    """Return list-level product records from category, search, brand and filtered pages."""
    found = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=settings.headless)
        try:
            for page_no in range(max(1, min(max_pages, 10))):
                page_url = url if page_no == 0 else add_page(url, page_no + 1)
                page, _ = await open_page(browser, page_url)
                try:
                    cards = await page.locator("a[href*='/p/']").evaluate_all("""(els) => {
                      const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
                      return els.map(a => {
                        let node = a;
                        for (let i = 0; i < 6 && node && clean(node.innerText).length < 18; i++) node = node.parentElement;
                        const cardText = clean(node?.innerText || a.innerText);
                        const img = node?.querySelector('img') || a.querySelector('img');
                        const image = img?.getAttribute('src') || img?.getAttribute('data-src') || img?.getAttribute('srcset')?.split(',')[0]?.trim().split(' ')[0] || null;
                        const title = clean(a.getAttribute('title') || a.innerText || img?.getAttribute('alt'));
                        const price = cardText.match(/(?:₹|Rs\.?\s*)([\d,]+(?:\.\d{1,2})?)/i);
                        const rating = cardText.match(/([0-5](?:\.\d)?)\s*★/);
                        const reviews = cardText.match(/([\d,]+)\s*(?:Ratings|Reviews)/i);
                        return {url:a.href, title, image, cardText:cardText.slice(0,1600),
                          price:price ? Number(price[1].replace(/,/g,'')) : null,
                          rating:rating ? Number(rating[1]) : null,
                          reviews:reviews ? Number(reviews[1].replace(/,/g,'')) : null};
                      }).filter(x => x.url);
                    }""")
                    for card in cards:
                        clean_url = card["url"].split("?")[0]
                        parsed = urlparse(clean_url)
                        if parsed.hostname and (parsed.hostname == "flipkart.com" or parsed.hostname.endswith(".flipkart.com")) and PRODUCT_PATH.search(parsed.path):
                            pid = product_id_from_url(card["url"])
                            found[clean_url] = {
                                "url": clean_url, "canonical_url": clean_url, "product_id": pid,
                                "name": clean_text(card.get("title")), "price": card.get("price"),
                                "regular_price": None, "currency": "INR", "in_stock": None,
                                "sku": pid, "brand": None, "main_image": card.get("image"),
                                "images": [card["image"]] if card.get("image") else [],
                                "rating_value": card.get("rating"), "review_count": card.get("reviews"),
                                "category_url": url, "scraped_at": datetime.now(timezone.utc).isoformat(),
                                "scrape_status": "listing", "raw_json": {"listing_text": card.get("cardText")}
                            }
                finally:
                    await page.close()
                await asyncio.sleep(max(0, settings.request_delay_seconds))
        finally:
            await browser.close()
    return list(found.values())

def add_page(url, page_no):
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}page={page_no}"

async def scrape_product_with_browser(browser, url, category_url=None):
    page, _ = await open_page(browser, url)
    try:
        return await extract_product_page(page, url, category_url)
    finally:
        await page.close()

async def scrape_products_batch(urls, category_url=None, concurrency=2):
    """Reuse one Chromium process for a bounded batch; never evade source access controls."""
    semaphore = asyncio.Semaphore(max(1, min(int(concurrency), 3)))
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=settings.headless)
        async def one(url):
            async with semaphore:
                try:
                    data = await scrape_product_with_browser(browser, url, category_url)
                    await asyncio.sleep(max(0, settings.request_delay_seconds))
                    return {"url": url, "data": data, "error": None, "blocked": False}
                except Exception as exc:
                    message = str(exc)
                    blocked = "HTTP 403" in message or "HTTP 429" in message
                    return {"url": url, "data": None, "error": message[:1000], "blocked": blocked}
        try:
            return await asyncio.gather(*(one(url) for url in urls))
        finally:
            await browser.close()

async def scrape_product(url, category_url=None):
    results = await scrape_products_batch([url], category_url=category_url, concurrency=1)
    result = results[0]
    if result["error"]:
        raise RuntimeError(result["error"])
    return result["data"]
