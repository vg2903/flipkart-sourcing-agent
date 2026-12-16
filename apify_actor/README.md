# Owned Flipkart Product Sourcing Actor

This directory contains the source for our own Apify-hosted Flipkart product extraction Actor.

## Input
```json
{
  "productUrls": ["https://www.flipkart.com/example-product/p/itm1234567890123"],
  "maxProducts": 5,
  "maxConcurrency": 1,
  "requestDelaySecs": 2,
  "navigationTimeoutSecs": 35,
  "proxyConfiguration": {"useApifyProxy": true}
}
```

The Actor accepts up to 30,000 product URLs per run. Start with five URLs and concurrency 1. The Actor deduplicates inputs and emits one dataset record per URL.

## Output
Records include product ID, title, brand, price, MRP, currency, availability, image gallery, description, specifications, ratings, review counts, seller signals, warranty, variants, timestamps and raw structured page data. Missing values remain null. Each record includes a scrape_status.

## Access handling
The Actor uses shopper-visible page data and Apify Proxy when configured. It does not solve CAPTCHAs, impersonate users, or bypass access controls. HTTP 401, 403 or 429 stops further requests in that run.

## Deploy
Create a new Actor in Apify Console and connect this repository. Set the source directory to `apify_actor` if the deployment flow supports a monorepo subdirectory; otherwise copy this directory's contents into the Actor source. Build using the included Dockerfile.

The Apify connector available in this chat can run existing Actors and retrieve datasets, but it does not expose Actor create/build/publish operations. Initial Actor creation and deployment therefore require Apify Console.
