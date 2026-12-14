from __future__ import annotations
import asyncio
import random
from urllib.parse import urlsplit, unquote

from apify import Actor
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError
from .extractor import extract_page, product_id_from_url


def valid_flipkart_product_url(url: str) -> bool:
    try:
        p = urlsplit(url)
        return bool(p.hostname and p.scheme in ("http", "https")
                    and (p.hostname == "flipkart.com" or p.hostname.endswith(".flipkart.com"))
                    and "/p/" in p.path)
    except Exception:
        return False


def proxy_settings(proxy_url: str) -> dict:
    p = urlsplit(proxy_url)
    settings = {"server": f"{p.scheme}://{p.hostname}:{p.port}"}
    if p.username: settings["username"] = unquote(p.username)
    if p.password: settings["password"] = unquote(p.password)
    return settings


async def main() -> None:
    async with Actor:
        data = await Actor.get_input() or {}
        urls = data.get("productUrls") or []
        if not isinstance(urls, list) or not urls:
            raise ValueError("productUrls must be a non-empty array.")
        if len(urls) > 30000:
            raise ValueError("A run accepts at most 30,000 URLs.")
        max_products = int(data.get("maxProducts", len(urls)))
        concurrency = int(data.get("maxConcurrency", 1))
        delay = float(data.get("requestDelaySecs", 2))
        timeout_ms = int(data.get("navigationTimeoutSecs", 35)) * 1000
        proxy_input = data.get("proxyConfiguration") or {"useApifyProxy": True}
        use_proxy = bool(proxy_input.get("useApifyProxy", True))
        if not 1 <= max_products <= 30000: raise ValueError("maxProducts must be 1–30,000.")
        if concurrency not in (1, 2): raise ValueError("maxConcurrency must be 1 or 2.")
        if not 1 <= delay <= 30: raise ValueError("requestDelaySecs must be 1–30.")
        if not 10 <= timeout_ms // 1000 <= 120: raise ValueError("navigationTimeoutSecs must be 10–120.")

        unique = list(dict.fromkeys(str(u).strip() for u in urls if str(u).strip()))[:max_products]
        valid = [u for u in unique if valid_flipkart_product_url(u)]
        invalid = [u for u in unique if not valid_flipkart_product_url(u)]
        stats = {"success": 0, "partial": 0, "failed": 0, "blocked": 0, "invalid": len(invalid)}
        Actor.log.info(f"Input {len(urls)}; unique {len(unique)}; valid {len(valid)}; invalid {len(invalid)}.")

        for url in invalid:
            await Actor.push_data({"url": url, "product_id": product_id_from_url(url),
                "name": None, "scrape_status": "invalid_url",
                "error": "Expected a Flipkart product URL containing /p/."})

        proxy_config = await Actor.create_proxy_configuration(actor_proxy_input=proxy_input) if use_proxy else None
        blocked = asyncio.Event()
        semaphore = asyncio.Semaphore(concurrency)

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)

            async def process(url: str):
                async with semaphore:
                    if blocked.is_set():
                        await Actor.push_data({"url": url, "product_id": product_id_from_url(url),
                            "name": None, "scrape_status": "not_attempted_after_block",
                            "error": "Stopped after source access-control response."})
                        return
                    context = None
                    try:
                        kwargs = {"viewport": {"width": 1365, "height": 900}, "locale": "en-IN"}
                        if proxy_config:
                            kwargs["proxy"] = proxy_settings(await proxy_config.new_url())
                        context = await browser.new_context(**kwargs)
                        page = await context.new_page()
                        response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                        status = response.status if response else None
                        if status in (401, 403, 429):
                            blocked.set()
                            stats["blocked"] += 1
                            await Actor.push_data({"url": url, "product_id": product_id_from_url(url),
                                "name": None, "http_status": status, "scrape_status": "blocked_by_source",
                                "error": f"HTTP {status}; stopping to respect source access controls."})
                            return
                        if status and status >= 500:
                            stats["failed"] += 1
                            await Actor.push_data({"url": url, "product_id": product_id_from_url(url),
                                "name": None, "http_status": status, "scrape_status": "http_error",
                                "error": f"Source returned HTTP {status}."})
                            return
                        await page.wait_for_timeout(700)
                        item = await extract_page(page, url)
                        item["http_status"] = status
                        await Actor.push_data(item)
                        stats["success" if item.get("scrape_status") == "success" else "partial"] += 1
                    except PlaywrightTimeoutError:
                        stats["failed"] += 1
                        await Actor.push_data({"url": url, "product_id": product_id_from_url(url),
                            "name": None, "scrape_status": "timeout", "error": "Navigation timed out."})
                    except Exception as exc:
                        stats["failed"] += 1
                        Actor.log.exception(f"Product extraction failed: {url}")
                        await Actor.push_data({"url": url, "product_id": product_id_from_url(url),
                            "name": None, "scrape_status": "failed", "error": str(exc)[:800]})
                    finally:
                        if context: await context.close()
                        if not blocked.is_set(): await asyncio.sleep(delay + random.uniform(0, 0.4))

            await asyncio.gather(*(process(url) for url in valid))
            await browser.close()

        summary = {"received": len(urls), "unique": len(unique), "valid": len(valid), **stats}
        await Actor.set_value("OUTPUT", summary, content_type="application/json")
        Actor.log.info(f"Run summary: {summary}")
