# Flipkart Sourcing Agent

A lightweight Python + FastAPI starter for collecting product data from Flipkart product pages and category pages, with bulk product URL support and SQLite storage.

> This is an initial scraper scaffold. Flipkart page structure and anti-bot responses can change; validate extracted fields against live pages before relying on the data in production. The scraper does not attempt to bypass CAPTCHA, access controls, or anti-bot protections.

## Features

- Scrape a Flipkart category URL for product links and available product metadata.
- Scrape one product URL.
- Submit up to 500 product URLs in one bulk request.
- Deduplicate URLs within a bulk request.
- Store extracted products in SQLite using URL-based upserts.
- Inspect the API through FastAPI Swagger docs.

## Requirements

- Python 3.11+
- Playwright Chromium browser

## Run locally (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs.

## Main endpoints

- `GET /health` — service health.
- `POST /scrape/category` — scrape a category URL.
- `POST /scrape/product` — scrape one product URL.
- `POST /scrape/products/bulk` — scrape a list of product URLs (maximum 500 per request).
- `GET /products` — list stored products.

### Bulk request example

```json
{
  "urls": [
    "https://www.flipkart.com/example-product/p/itm123",
    "https://www.flipkart.com/another-product/p/itm456"
  ]
}
```

Use `POST /scrape/products/bulk` with the JSON body above. The response reports successful records, per-URL failures, and fields that were not detected. Processing is sequential and the request remains open until the batch finishes; this version does not yet use a background job queue.

## Configuration

Copy `.env.example` to `.env` and adjust the settings if needed. The default database is `flipkart_scraper.db` in the project directory.

## Notes

- Product details are extracted from structured data (JSON-LD) and page metadata where available.
- Some Flipkart pages may return incomplete data, 403, 429, or CAPTCHA responses.
- Respect Flipkart's terms, robots guidance, applicable law, and reasonable request rates.
- Do not use this starter to evade access controls or anti-bot protections.

## Next steps

For a production sourcing pipeline, add background jobs, retries with backoff, PostgreSQL, source/category mapping, normalized product attributes, monitoring, and marketplace-specific adapters.
