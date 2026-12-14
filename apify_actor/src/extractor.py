"""Conservative Flipkart product-page extraction.

Prefers structured product data and shopper-visible specification sections. It does not
solve CAPTCHAs, spoof identities, or bypass source access controls.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

PRICE_RE = re.compile(r"(?:₹|Rs\.?\s*)([\d,]+(?:\.\d{1,2})?)", re.I)
NOISE_FEATURE_RE = re.compile(
    r"^(my profile|flipkart plus zone|orders|wishlist|become a seller|rewards|gift cards|"
    r"notification preferences|24x7 customer care|advertise|download app|notification settings)$",
    re.I,
)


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


def _first_attr(attrs: dict, *names: str) -> str | None:
    normalized = {re.sub(r"[^a-z0-9]", "", str(k).lower()): v for k, v in attrs.items()}
    for name in names:
        value = normalized.get(re.sub(r"[^a-z0-9]", "", name.lower()))
        if clean(value):
            return clean(value)
    return None


def _best_image(urls: list[str]) -> str | None:
    candidates = [u for u in urls if isinstance(u, str) and u.startswith(("http://", "https://"))]
    if not candidates:
        return None

    def score(url: str) -> int:
        match = re.search(r"/image/(\d+)/(\d+)/", url)
        return int(match.group(1)) * int(match.group(2)) if match else 0

    return max(candidates, key=score)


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
        if (t.length > 100 && /(productInfo|sellingPrice|productData|mrp|productAttributes)/i.test(t)) {
          try { embedded.push(JSON.parse(t)); } catch (_) {}
        }
      }

      const attributes = {};
      const put = (key, value) => {
        key = (key || '').replace(/\s+/g, ' ').trim();
        value = (value || '').replace(/\s+/g, ' ').trim();
        if (key && value && key.length < 120 && value.length < 2000 &&
            key.toLowerCase() !== value.toLowerCase()) attributes[key] = value;
      };
      const txt = el => (el?.innerText || el?.textContent || '').replace(/\s+/g, ' ').trim();
      document.querySelectorAll('table tr').forEach(tr => {
        const cells = [...tr.querySelectorAll('th,td')].map(txt).filter(Boolean);
        if (cells.length >= 2) put(cells[0], cells.slice(1).join(' | '));
      });
      document.querySelectorAll('dt').forEach(dt => {
        const dd = dt.nextElementSibling;
        if (dd && dd.tagName === 'DD') put(txt(dt), txt(dd));
      });
      // Flipkart specification layouts vary by category and release. Inspect compact
      // row-like containers, retaining only plausible label/value pairs.
      const knownLabels = /^(sales package|brand|model number|model name|model|rivet gun style|grip material|swivel head|head material|rivets included|number of rivets included|suitable for|number of nose pieces|operation type|cordless|compatible rivet size|color|colour|net quantity|case included|spring loaded handle|other features|length|weight|operating power|manufacturer|name and address of the manufacturer|name and address of the importer|name and address of the packer|country of origin|generic name|material|dimensions|product dimensions|warranty|warranty summary|mrp|maximum retail price)$/i;
      const rowSelectors = [
        '[class*="row"]','[class*="Row"]','[class*="spec"]','[class*="Spec"]',
        '[data-testid*="spec"]','[role="row"]'
      ].join(',');
      document.querySelectorAll(rowSelectors).forEach(row => {
        const leaves = [...row.querySelectorAll('div,span,td,th,p')]
          .filter(el => el.children.length === 0).map(txt).filter(Boolean);
        if (leaves.length >= 2 && leaves.length <= 5 && knownLabels.test(leaves[0])) {
          put(leaves[0], leaves.slice(1).join(' | '));
        }
      });
      // Fallback for Flipkart's two-column attribute rows even when CSS class names change.
      document.querySelectorAll('div').forEach(row => {
        if (row.children.length < 2 || row.children.length > 4) return;
        const direct = [...row.children].map(txt).filter(Boolean);
        if (direct.length >= 2 && knownLabels.test(direct[0])) put(direct[0], direct.slice(1).join(' | '));
      });
      const imageCandidates = [];
      const addImage = value => {
        if (!value || !/^https?:/i.test(value) || !/rukmini|flixcart/i.test(value)) return;
        if (/\.svg(?:\?|$)/i.test(value) || /static-assets-web|batman-returns|promos\//i.test(value)) return;
        if (!/\/image\/\d+\/\d+\//i.test(value)) return;
        imageCandidates.push(value);
      };
      const galleryRoots = [...document.querySelectorAll('[class*="gallery"],[class*="Gallery"],[class*="slider"],[class*="Slider"],[class*="productImage"],[class*="ProductImage"]')];
      const imageRoots = galleryRoots.length ? galleryRoots : [document];
      imageRoots.forEach(root => root.querySelectorAll('img').forEach(i => {
        addImage(i.getAttribute('src'));
        addImage(i.getAttribute('data-src'));
        (i.getAttribute('srcset') || '').split(',').forEach(part => addImage(part.trim().split(/\s+/)[0]));
        addImage(i.getAttribute('data-zoom-image') || i.getAttribute('data-image'));
      }));
      const breadcrumbs = [...document.querySelectorAll('nav a,[aria-label*="breadcrumb" i] a')]
        .map(a => ({name:(a.innerText || a.title || '').trim(), url:a.href})).filter(x => x.name && x.url);

      const excluded = /^(my profile|flipkart plus zone|orders|wishlist|become a seller|rewards|gift cards|notification preferences|24x7 customer care|advertise|download app|notification settings)$/i;
      const features = [...document.querySelectorAll('li')]
        .map(x => (x.innerText || '').replace(/\\s+/g, ' ').trim())
        .filter(x => x && x.length > 12 && x.length < 700 && !excluded.test(x));
      const bodyText = (document.body?.innerText || '').slice(0, 60000);
      const textPrice = (label) => {
        const re = new RegExp(label + "\\s*[:\\-]?\\s*(?:₹|Rs\\.?\\s*)?([\\d,]+(?:\\.\\d{1,2})?)", 'i');
        const match = bodyText.match(re);
        return match ? Number(match[1].replace(/,/g, '')) : null;
      };
      const reviewBlocks = [...document.querySelectorAll('[class*="review"], [data-testid*="review"]')]
        .map(el => (el.innerText || '').replace(/\\s+/g, ' ').trim())
        .filter(x => x && x.length > 20 && x.length < 1500).slice(0, 30);
      const sellerText = bodyText.match(/Sold By\\s*([^\\n]+)/i);
      const warrantyMatch = bodyText.match(/(?:warranty|warrantee)[^\\n]{0,160}/i);
      const shippingMatch = bodyText.match(/(?:delivery|delivery by|free delivery|shipping)[^\\n]{0,180}/i);
      return {
        title: document.title, meta, jsonld, embedded, attributes,
        images: [...new Set(imageCandidates)], breadcrumbs,
        features: [...new Set(features)].slice(0, 100),
        bodyText,
        canonical: document.querySelector('link[rel="canonical"]')?.href || location.href,
        mrpText: textPrice('MRP|Maximum Retail Price|List Price'),
        sellerText: sellerText ? sellerText[1].trim() : null,
        warrantyText: warrantyMatch ? warrantyMatch[0] : null,
        shippingText: shippingMatch ? shippingMatch[0] : null,
        reviewBlocks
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

    product_images = product.get("image") or []
    if isinstance(product_images, str):
        product_images = [product_images]
    product_images = [x.get("url") or x.get("contentUrl") if isinstance(x, dict) else x for x in product_images]
    # Product JSON-LD images are explicitly tied to this product and must be retained.
    # DOM gallery images are fallback candidates; og:image is a final single-image fallback.
    gallery_images = product_images or data.get("images", [])
    if not gallery_images and meta.get("og:image"):
        gallery_images = [meta.get("og:image")]
    all_images = list(dict.fromkeys(
        x for x in gallery_images
        if isinstance(x, str) and x.startswith(("http://", "https://"))
        and re.search(r"/image/\d+/\d+/", x)
        and not re.search(r"\.svg(?:\?|$)|static-assets-web|batman-returns|promos/", x, re.I)
    ))
    main_image = _best_image(all_images)

    price = number(offers.get("price")) or number(product.get("price") or product.get("sellingPrice"))
    if price is None:
        match = PRICE_RE.search(body)
        price = number(match.group(1)) if match else None

    # Prefer explicit structured MRP fields, then visible labelled/struck-through price.
    mrp = number(product.get("mrp") or product.get("regularPrice") or product.get("listPrice"))
    mrp_source = "structured_product_field" if mrp is not None else None
    if mrp is None:
        mrp = number(data.get("mrpText"))
        if mrp is not None:
            mrp_source = "labelled_page_price"
    if mrp is None:
        mrp = _first_attr(attrs, "MRP", "Maximum Retail Price", "List Price")
        if mrp is not None:
            mrp = number(mrp)
            mrp_source = "specification_attribute"
    # Description fallback is explicitly marked: it may represent a cached or stale claim,
    # so downstream systems can distinguish it from a live visible MRP.
    if mrp is None:
        desc = clean(product.get("description")) or clean(meta.get("og:description")) or ""
        desc_match = re.search(r"for\s+(?:₹|Rs\.?\s*)([\d,]+(?:\.\d{1,2})?)\s+online", desc, re.I)
        if desc_match:
            candidate = number(desc_match.group(1))
            if candidate is not None and (price is None or candidate >= price):
                mrp = candidate
                mrp_source = "description_claim_unverified"
    if mrp is not None and price is not None and mrp < price:
        mrp = None
        mrp_source = None

    rating = number(aggregate.get("ratingValue") or product.get("ratingValue"))
    rating_count = number(aggregate.get("ratingCount"))
    review_count = number(aggregate.get("reviewCount"))
    if rating is None:
        m = re.search(r"(\\d(?:\\.\\d)?)\\s*★", body)
        rating = number(m.group(1)) if m else None
    if review_count is None:
        m = re.search(r"([\\d,]+)\\s*Reviews?", body, re.I)
        review_count = number(m.group(1)) if m else None

    in_stock = None
    availability_text = str(offers.get("availability", "")).lower()
    if "instock" in availability_text:
        in_stock = True
    elif "outofstock" in availability_text or re.search(r"out of stock|sold out|currently unavailable", body, re.I):
        in_stock = False
    elif re.search(r"add to cart|buy now|in stock", body, re.I):
        in_stock = True

    seller_name = clean(data.get("sellerText"))
    if not seller_name:
        seller_match = re.search(r"Sold By\\s*([^\\n]+)", body, re.I)
        seller_name = clean(seller_match.group(1)) if seller_match else None
    seller_rating_match = re.search(r"(?:seller rating|seller score)[^0-9]{0,20}([0-5](?:\\.\\d)?)", body, re.I)
    seller_tenure_match = re.search(r"(\\d+\\s+(?:year|month)s?\\s+with\\s+Flipkart)", body, re.I)
    breadcrumb_names = [x["name"] for x in data.get("breadcrumbs", [])]
    pid = product_id_from_url(requested_url)
    description = clean(product.get("description")) or clean(meta.get("og:description"))

    variants = product.get("hasVariant") or product.get("isVariantOf") or []
    if isinstance(variants, dict):
        variants = [variants]
    if not isinstance(variants, list):
        variants = []

    reviews = []
    raw_reviews = product.get("review") or product.get("reviews") or []
    if isinstance(raw_reviews, dict):
        raw_reviews = [raw_reviews]
    for review in raw_reviews:
        if isinstance(review, dict):
            review_rating = review.get("reviewRating") or {}
            author = review.get("author")
            reviews.append({
                "title": clean(review.get("name")),
                "text": clean(review.get("reviewBody") or review.get("description")),
                "rating": number(review_rating.get("ratingValue")) if isinstance(review_rating, dict) else None,
                "author": clean(author.get("name")) if isinstance(author, dict) else clean(author),
                "date": clean(review.get("datePublished"))
            })

    color = _first_attr(attrs, "Color", "Colour")
    weight = _first_attr(attrs, "Weight", "Net Weight", "Item Weight")
    material = _first_attr(attrs, "Material", "Body Material", "Grip Material")
    size = _first_attr(attrs, "Size", "Dimensions", "Product Dimensions")
    model_number = _first_attr(attrs, "Model Number", "Model Name", "Model")
    mpn = clean(product.get("mpn")) or model_number
    manufacturer = _first_attr(attrs, "Manufacturer", "Name and address of the Manufacturer")
    country_origin = _first_attr(attrs, "Country of Origin", "Country/Region of Origin")
    warranty = _first_attr(attrs, "Warranty Summary", "Warranty", "Warranty Service Type")
    discount = round((1 - price / mrp) * 100, 2) if price and mrp and mrp > 0 and price <= mrp else None

    # Completeness measures availability of the core sourcing fields, not whether
    # optional information (such as warranty or variants) exists on every listing.
    required_checks = {
        "name": bool(name),
        "brand": bool(clean(brand) or _first_attr(attrs, "Brand")),
        "selling_price": price is not None,
        "main_image": bool(main_image),
        "product_id": bool(pid),
        "attributes": bool(attrs),
        "mrp": mrp is not None,
        "model_number": bool(model_number),
        "seller_name": bool(seller_name),
    }
    missing_fields = [key for key, present in required_checks.items() if not present]
    completeness_score = round(sum(required_checks.values()) / len(required_checks) * 100, 1)
    core_ok = all(required_checks[k] for k in ("name", "brand", "selling_price", "main_image", "product_id"))

    return {
        "url": requested_url,
        "canonical_url": clean(data.get("canonical")) or requested_url.split("?")[0],
        "product_id": pid,
        "sku": clean(product.get("sku") or pid),
        "mpn": mpn,
        "model_number": model_number,
        "gtin": clean(product.get("gtin13") or product.get("gtin12") or product.get("gtin14") or product.get("gtin")),
        "name": name,
        "brand": clean(brand) or _first_attr(attrs, "Brand"),
        "category": clean(product.get("category")) or (breadcrumb_names[-1] if breadcrumb_names else None) or _first_attr(attrs, "Generic Name"),
        "breadcrumbs": breadcrumb_names,
        "breadcrumb_urls": [x["url"] for x in data.get("breadcrumbs", [])],
        "price": price,
        "regular_price": mrp,
        "regular_price_source": mrp_source,
        "discount_percent": discount,
        "discount_amount": round(mrp - price, 2) if mrp is not None and price is not None and mrp >= price else None,
        "currency": clean(offers.get("priceCurrency")) or "INR",
        "in_stock": in_stock,
        "main_image": main_image,
        "images": all_images,
        "description": description,
        "description_html": f"<p>{description}</p>" if description else None,
        "color": color,
        "size": size,
        "weight": weight,
        "material": material,
        "style": _first_attr(attrs, "Style", "Product Style"),
        "manufacturer": manufacturer,
        "country_of_origin": country_origin,
        "features": [
            feature for feature in (data.get("features") or [])
            if feature and not NOISE_FEATURE_RE.match(feature.strip())
            and not re.search(r"advertise on flipkart|my profile|wishlist|orders|gift cards|download app", feature, re.I)
        ],
        "attributes": attrs,
        "rating_value": rating,
        "rating_count": int(rating_count) if rating_count is not None else None,
        "review_count": int(review_count) if review_count is not None else None,
        "reviews": reviews,
        "review_snippets": data.get("reviewBlocks") or [],
        "seller_name": seller_name,
        "seller_rating_value": number(seller_rating_match.group(1)) if seller_rating_match else None,
        "seller_tenure": clean(seller_tenure_match.group(1)) if seller_tenure_match else None,
        "warranty": warranty or clean(data.get("warrantyText")),
        "shipping_information": clean(data.get("shippingText")) or clean(offers.get("shippingDetails")),
        "shipping": {
            "shipping_cost": number(((offers.get("shippingDetails") or {}).get("shippingRate") or {}).get("value"))
                if isinstance(offers.get("shippingDetails"), dict) else None,
            "currency": clean((((offers.get("shippingDetails") or {}).get("shippingRate") or {}).get("currency")))
                if isinstance(offers.get("shippingDetails"), dict) else None,
            "destination": clean((((offers.get("shippingDetails") or {}).get("shippingDestination") or {}).get("addressCountry")))
                if isinstance(offers.get("shippingDetails"), dict) else None
        },
        "return_policy": {
            "return_days": number(((offers.get("hasMerchantReturnPolicy") or {}).get("merchantReturnDays")))
                if isinstance(offers.get("hasMerchantReturnPolicy"), dict) else None,
            "return_policy_category": clean(((offers.get("hasMerchantReturnPolicy") or {}).get("returnPolicyCategory")))
                if isinstance(offers.get("hasMerchantReturnPolicy"), dict) else None,
            "return_fees": clean(((offers.get("hasMerchantReturnPolicy") or {}).get("returnFees")))
                if isinstance(offers.get("hasMerchantReturnPolicy"), dict) else None
        },
        "variants": variants,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "scrape_status": "success" if core_ok and not missing_fields else ("partial" if name else "failed"),
        "extraction_quality": {
            "status": "success" if core_ok and not missing_fields else ("partial" if name else "failed"),
            "completeness_score": completeness_score,
            "missing_fields": missing_fields,
            "extraction_errors": []
        },
        "raw_json": {"page_meta": meta, "jsonld": data.get("jsonld"), "embedded_state": data.get("embedded")}
    }
