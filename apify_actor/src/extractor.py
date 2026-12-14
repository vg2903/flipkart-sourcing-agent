"""Conservative Flipkart product-page extraction.

Reads shopper-visible page content and structured metadata. It does not solve CAPTCHAs,
spoof identities, rotate through third-party proxies, or bypass access controls.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from typing import Any

PRICE_RE = re.compile(r"(?:₹|Rs\.?\s*)([\d,]+(?:\.\d{1,2})?)", re.I)


def clean(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return str(value)
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value or None


def number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"\d[\d,]*(?:\.\d+)?", str(value))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return None


def product_id_from_url(url: str) -> str | None:
    query = parse_qs(urlparse(url).query)
    pid = (query.get("pid") or [None])[0]
    if pid:
        return pid
    match = re.search(r"/p/([A-Za-z0-9]+)", urlparse(url).path)
    return match.group(1) if match else None


def walk_products(node: Any):
    if isinstance(node, list):
        for item in node:
            yield from walk_products(item)
    elif isinstance(node, dict):
        kind = node.get("@type")
        if kind == "Product" or (isinstance(kind, list) and "Product" in kind):
            yield node
        for value in node.values():
            if isinstance(value, (dict, list)):
                yield from walk_products(value)


def find_product_like(node: Any, found: list[dict]):
    if isinstance(node, dict):
        keys = {str(k).lower() for k in node}
        if ({"name", "title"} & keys) and ({"price", "sellingprice", "mrp", "images", "image"} & keys):
            found.append(node)
        for value in node.values():
            find_product_like(value, found)
    elif isinstance(node, list):
        for value in node:
            find_product_like(value, found)


async def extract_page(page, requested_url: str) -> dict:
    data = await page.evaluate("""() => {
      const meta = {};
      document.querySelectorAll('meta').forEach(m => {
        const k = m.getAttribute('property') || m.getAttribute('name');
        if (k && m.content) meta[k] = m.content;
      });
      const jsonld = [...document.querySelectorAll('script[type="application/ld+json"]')]
        .map(s => { try { return JSON.parse(s.textContent); } catch (_) { return null; } }).filter(Boolean);
      const embedded = [];
      for (const s of document.scripts) {
        const t = s.textContent || '';
        if (t.length > 100 && /(productInfo|sellingPrice|productData|mrp)/i.test(t)) {
          try { embedded.push(JSON.parse(t)); } catch (_) {}
        }
      }
      const attributes = {};
      document.querySelectorAll('table tr').forEach(tr => {
        const cells = [...tr.querySelectorAll('th,td')].map(x => (x.innerText || '').trim()).filter(Boolean);
        if (cells.length >= 2) attributes[cells[0]] = cells.slice(1).join(' ');
      });
      const images = [...document.querySelectorAll('img')]
        .map(i => i.getAttribute('src') || i.getAttribute('data-src'))
        .filter(x => x && /rukmini|flixcart/i.test(x));
      const breadcrumbs = [...document.querySelectorAll('nav a,[aria-label*="breadcrumb" i] a')]
        .map(a => ({name:(a.innerText || a.title || '').trim(), url:a.href})).filter(x => x.name && x.url);
      const features = [...document.querySelectorAll('li')]
        .map(x => (x.innerText || '').trim()).filter(x => x && x.length < 500);
      return {
        title: document.title, meta, jsonld, embedded, attributes,
        images: [...new Set(images)], breadcrumbs, features: [...new Set(features)].slice(0,80),
        bodyText: (document.body?.innerText || '').slice(0,40000),
        canonical: document.querySelector('link[rel="canonical"]')?.href || location.href
      };
    }""")

    products = list(walk_products(data.get("jsonld", [])))
    if not products:
        candidates: list[dict] = []
        for state in data.get("embedded", []):
            find_product_like(state, candidates)
        products = candidates
    product = products[0] if products else {}
    offers = product.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        offers = {}
    aggregate = product.get("aggregateRating") or {}
    if not isinstance(aggregate, dict):
        aggregate = {}

    meta = data.get("meta", {})
    body = data.get("bodyText", "")
    name = clean(product.get("name") or product.get("title")) or clean(meta.get("og:title")) or clean(data.get("title"))
    brand = product.get("brand")
    if isinstance(brand, dict):
        brand = brand.get("name")
    attrs = dict(data.get("attributes") or {})
    additional = product.get("additionalProperty") or []
    if isinstance(additional, dict):
        additional = [additional]
    for prop in additional:
        if isinstance(prop, dict) and prop.get("name"):
            attrs[clean(prop["name"])] = clean(prop.get("value"))

    images = product.get("image") or data.get("images") or []
    if isinstance(images, str):
        images = [images]
    images = [x.get("url") or x.get("contentUrl") if isinstance(x, dict) else x for x in images]
    images = list(dict.fromkeys(x for x in images if isinstance(x, str) and x.startswith(("http://", "https://"))))
    main_image = clean(meta.get("og:image")) or (images[0] if images else None)
    if main_image and main_image not in images:
        images.insert(0, main_image)

    price = number(offers.get("price")) or number(product.get("price") or product.get("sellingPrice"))
    if price is None:
        match = PRICE_RE.search(body)
        price = number(match.group(1)) if match else None
    mrp = number(product.get("mrp") or product.get("regularPrice") or product.get("listPrice"))
    rating = number(aggregate.get("ratingValue") or product.get("ratingValue"))
    rating_count = number(aggregate.get("ratingCount"))
    review_count = number(aggregate.get("reviewCount"))
    if rating is None:
        m = re.search(r"(\d(?:\.\d)?)\s*★", body)
        rating = number(m.group(1)) if m else None
    if review_count is None:
        m = re.search(r"([\d,]+)\s*Reviews?", body, re.I)
        review_count = number(m.group(1)) if m else None
    in_stock = None
    availability_text = str(offers.get("availability", "")).lower()
    if "instock" in availability_text:
        in_stock = True
    elif "outofstock" in availability_text or re.search(r"out of stock|sold out|currently unavailable", body, re.I):
        in_stock = False
    elif re.search(r"add to cart|buy now|in stock", body, re.I):
        in_stock = True

    seller_match = re.search(r"Sold By\s*([^\n]+)", body, re.I)
    seller_rating_match = re.search(r"(?:seller rating|seller score)[^0-9]{0,20}([0-5](?:\.\d)?)", body, re.I)
    seller_tenure_match = re.search(r"(\d+\s+(?:year|month)s?\s+with\s+Flipkart)", body, re.I)
    breadcrumb_names = [x["name"] for x in data.get("breadcrumbs", [])]
    pid = product_id_from_url(requested_url)
    description = clean(product.get("description")) or clean(meta.get("og:description"))
    variants = product.get("hasVariant") or product.get("isVariantOf") or []

    result = {
        "url": requested_url,
        "canonical_url": clean(data.get("canonical")) or requested_url.split("?")[0],
        "product_id": pid,
        "sku": clean(product.get("sku") or pid),
        "mpn": clean(product.get("mpn") or attrs.get("Model Number") or attrs.get("Model Name")),
        "gtin": clean(product.get("gtin13") or product.get("gtin12") or product.get("gtin14") or product.get("gtin")),
        "name": name,
        "brand": clean(brand),
        "category": clean(product.get("category")) or (breadcrumb_names[-1] if breadcrumb_names else None),
        "breadcrumbs": breadcrumb_names,
        "breadcrumb_urls": [x["url"] for x in data.get("breadcrumbs", [])],
        "price": price,
        "regular_price": mrp,
        "currency": clean(offers.get("priceCurrency")) or "INR",
        "in_stock": in_stock,
        "main_image": main_image,
        "images": images,
        "description": description,
        "description_html": f"<p>{description}</p>" if description else None,
        "color": clean(attrs.get("Color") or attrs.get("Colour")),
        "size": clean(attrs.get("Size")),
        "weight": clean(attrs.get("Weight") or attrs.get("Net Weight")),
        "material": clean(attrs.get("Material")),
        "style": clean(attrs.get("Style")),
        "features": data.get("features") or [],
        "attributes": attrs,
        "rating_value": rating,
        "rating_count": int(rating_count) if rating_count is not None else None,
        "review_count": int(review_count) if review_count is not None else None,
        "seller_name": clean(seller_match.group(1)) if seller_match else None,
        "seller_rating_value": number(seller_rating_match.group(1)) if seller_rating_match else None,
        "seller_tenure": clean(seller_tenure_match.group(1)) if seller_tenure_match else None,
        "warranty": clean(attrs.get("Warranty Summary") or attrs.get("Warranty")),
        "variants": variants if isinstance(variants, list) else [variants],
        "discount_percent": round((1 - price / mrp) * 100, 2) if price and mrp and mrp > 0 and price <= mrp else None,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "scrape_status": "success" if name else "partial",
        "raw_json": {"page_meta": meta, "jsonld": data.get("jsonld"), "embedded_state": data.get("embedded")}
    }
    return result
