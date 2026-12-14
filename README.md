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

## Browser dashboard

Open `/dashboard` on the deployed service. Enter the service base URL and the existing `X-API-Key` to view product totals, image/rating coverage, category distribution, recent bulk jobs and a searchable product inventory.

Dashboard capabilities:
- Paste URLs or upload a TXT/CSV file containing up to 30,000 Flipkart product URLs per job.
- Deduplicate URLs before queueing.
- Configure conservative batch size and concurrency.
- Discover product URLs from supported Flipkart category, search, brand or filtered listing pages.
- Review job progress and per-URL checkpoints.
- Search and paginate the normalized product inventory.

The dashboard is served by the same FastAPI application and uses the existing PostgreSQL database. The API key is entered in the browser and retained only in session storage. Do not expose it in screenshots or commit it to source control.

**Scaling note:** 30,000 is the API's maximum accepted URL count per job, not a guarantee that Flipkart will serve all pages. Respect source access controls. The worker stops a job when it receives HTTP 403/429; plan imports in manageable batches and inspect job checkpoints before resuming.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | API information |
| GET | `/health` | Health check |
| POST | `/scrape/category` | Discover and scrape products from a category |
| POST | `/scrape/product` | Scrape one product URL |
| POST | `/scrape/products/bulk` | Small synchronous test batches |
| GET | `/marketplaces` | List registered marketplace adapters |
| POST | `/scrape/listing/{source}` | Discover products from category, search, brand or filtered listing URLs |
| POST | `/jobs/{source}` | Queue up to 30,000 product URLs for the selected adapter |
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

The synchronous bulk endpoint is intended only for small tests. Use the persistent job endpoint for larger imports.


### Native bulk jobs (large imports)

Submit a job to the selected marketplace adapter (the first registered adapter is Flipkart):

```json
{
  "urls": ["https://www.flipkart.com/example-product/p/itm123"],
  "batch_size": 20,
  "concurrency": 2
}
```

Use POST /jobs/flipkart for Flipkart. The generic route is POST /jobs/{source}; only sources returned by GET /marketplaces are enabled. Listing discovery is available at POST /scrape/listing/flipkart with a URL and max_pages. Category, search, brand and filtered result pages are accepted when product links are exposed.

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

## Marketplace architecture

The code defines a shared adapter contract in app/marketplaces/base.py, a registry in app/marketplaces/registry.py, and a canonical JSON normalizer in app/normalization.py. Flipkart is the first functional adapter. Other marketplaces are intentionally not advertised as supported until their extraction and validation adapters are implemented. Product records retain original source JSON and map common identity, pricing, images, descriptions, attributes, ratings, seller, breadcrumb and variant fields into a common contract. Source product IDs are namespaced to avoid collisions between marketplaces.

## Data fields

The normalized record follows the Flipkart Actor-style schema: source, URL/canonical URL, product ID, SKU, MPN, GTIN, name, brand, category, breadcrumbs and breadcrumb URLs, price, regular price, currency, stock, main image and image gallery, description and HTML, color, size, weight, material, style, features, attributes, rating, review count, seller name/URL/rating/tenure, warranty, variants, scrape timestamp and raw JSON. Fields not exposed by the source remain null or empty; unknown source fields are retained in raw JSON.

Some fields may be missing because Flipkart does not consistently expose them in structured page data. Extraction coverage must be measured against a representative set of live product pages.

## Important limitations / next engineering steps

- Product extraction is currently based on JSON-LD, Open Graph metadata, embedded page data and visible product-page/listing elements; field coverage still requires live validation.
- Listing discovery and product detail extraction are separate operations; discovered listing rows are not automatically promoted to a detail job yet.
- The in-process queue is single-instance by design. Do not scale the web service to multiple instances until atomic job claiming/leases are implemented.
- GitHub Actions runs unit tests on pushes and pull requests; inspect the Actions result before treating a commit as validated.
- Implement and test adapters for Moglix, IndustryBuying and Amazon; they are not enabled yet.
- Add category mapping against the existing Product Discovery taxonomy.

Respect Flipkart's terms, robots guidance, applicable law, and reasonable request rates.
