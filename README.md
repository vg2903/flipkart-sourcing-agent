# Flipkart Sourcing Agent

A Python + FastAPI starter for collecting product data from Flipkart category pages and product URLs, with bulk URL support and persistent database storage.

> This is an initial marketplace adapter, not a guaranteed production-grade crawler. Flipkart page structure and anti-bot responses can change. Validate extracted fields against live pages before relying on the data. The scraper does not attempt to bypass CAPTCHA, access controls, or anti-bot protections.

## Current features

- Scrape a Flipkart category URL for product links.
- Scrape one product URL.
- Submit up to 30,000 product URLs as a durable background job.
- Reuse a Chromium browser across bounded batches (default concurrency 2; maximum 3).
- Persist per-URL progress and recover interrupted work after worker restarts.
- Stop a job's remaining queued URLs if Flipkart returns HTTP 403/429.
- Deduplicate URLs within a bulk request.
- Store products using URL-based upserts.
- Use SQLite locally and PostgreSQL in hosted environments.
- FastAPI Swagger UI at `/docs`.

## Run locally (Windows PowerShell)

Requires Python 3.11+.

```powershell
py -3.11 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
playwright install chromium
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | API information |
| GET | `/health` | Health check |
| POST | `/scrape/category` | Discover and scrape products from a category |
| POST | `/scrape/product` | Scrape one product URL |
| POST | `/scrape/products/bulk` | Small synchronous test batches |
| POST | `/jobs/flipkart` | Queue up to 30,000 URLs for native Playwright extraction |
| GET | `/jobs/{job_id}?offset=0&limit=100` | Job progress and paginated item results |
| GET | `/products` | List stored products |

Bulk request example:

```json
{
  "urls": [
    "https://www.flipkart.com/example-product/p/itm123",
    "https://www.flipkart.com/another-product/p/itm456"
  ]
}
```

The current bulk endpoint runs sequentially within the HTTP request. It is suitable for initial testing with small batches; a persistent background job queue and job-status endpoints are a planned next step for larger batches.


### Native bulk jobs (large imports)

Submit a job to the native Playwright worker (no Apify Actor is used):

```json
{
  "urls": ["https://www.flipkart.com/example-product/p/itm123"],
  "batch_size": 20,
  "concurrency": 2
}
```

The existing FastAPI service starts the queue worker as an in-process background task on startup; no second Render service is required. The queue and per-URL checkpoints are stored in PostgreSQL. The current Render web service is on the Free plan, which may spin down after inactivity; a long import can pause when the instance sleeps and resume after it starts again. For predictable continuous processing, upgrade the existing web service to an always-on plan rather than creating a second worker. Keep a single service instance until a database-level atomic claim/lease mechanism is enabled.

The queue stores each URL and checkpoint in PostgreSQL. On restart, items left in `processing` are returned to `queued`. HTTP 403/429 responses stop further requests and mark remaining URLs as blocked rather than attempting to bypass source controls.

Progress is available from `GET /jobs/{job_id}?offset=0&limit=100`; use `counts` for totals and paginate item details with `offset`.

## Deploy to Render

The repository includes a `render.yaml` Blueprint that defines:
- A Docker-based web service named `flipkart-sourcing-agent`.
- A PostgreSQL database named `flipkart-sourcing-db`.
- A `DATABASE_URL` environment variable connected to the database.
- `/health` as the health-check endpoint.

1. Sign in to Render and connect your GitHub account if you have not already.
2. In the Render Dashboard, choose **New → Blueprint**.
3. Select the repository `vg2903/flipkart-sourcing-agent`.
4. Render reads `render.yaml`. Review the web service and database resources and their plans.
5. Apply the Blueprint and wait for the first deployment to finish.
6. Open the web service's URL and verify `/health` returns `{"status":"ok"}`.
7. Open `/docs` to test the API.

Do not paste database credentials into source files or commit them to GitHub. Render injects the database connection string through the Blueprint environment variable.

### Render free-tier warning

Free Render web services spin down after 15 minutes without inbound traffic and can take about a minute to wake up. Their local filesystem is ephemeral, so SQLite is not suitable for hosted persistence. This deployment uses PostgreSQL instead. Free Render Postgres databases currently expire after 30 days and have no backups; upgrade the database before storing anything important or using this as a production system. Review current limits and prices before applying the Blueprint.

## Configuration

Copy `.env.example` to `.env` for local configuration. The default local database is `sqlite:///./flipkart_scraper.db`. Render supplies PostgreSQL through `DATABASE_URL`.

## Data fields

The current normalized record includes source, URL, title, brand, rating, review count, selling price, MRP, currency, model, MPN/SKU, description, image URLs, specifications, category URL, scrape timestamp, status, and raw extracted page data.

Some fields may be missing because Flipkart does not consistently expose them in structured page data. Extraction coverage must be measured against a representative set of live product pages.

## Important limitations / next engineering steps

- Product extraction is currently based primarily on JSON-LD and Open Graph metadata; MRP, specifications and model identifiers may be missing.
- Bulk requests are synchronous and should be replaced with a durable background job queue before large crawls.
- Add authentication and rate limits before exposing write endpoints publicly.
- Add automated tests, monitoring, retries with backoff, and job history.
- Add marketplace-specific adapters that map into a shared product schema.
- Add category mapping against the existing Product Discovery taxonomy.

Respect Flipkart's terms, robots guidance, applicable law, and reasonable request rates.
