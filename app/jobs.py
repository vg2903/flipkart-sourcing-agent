import asyncio
from datetime import datetime, timezone
import uuid
from sqlalchemy import text
from app.db import engine
from app.repository import save_product
from app.apify_provider import run_owned_actor
from app.marketplaces.registry import get_adapter
from app.normalization import normalize_product

def now():
    return datetime.now(timezone.utc).isoformat()

def create_bulk_job(urls, batch_size=20, concurrency=2, category_url=None, source='flipkart', provider='native'):
    job_id = str(uuid.uuid4())
    stamp = now()
    with engine.begin() as con:
        con.execute(text("INSERT INTO bulk_jobs (id,status,total_urls,batch_size,concurrency,category_url,source,provider,created_at) VALUES (:id,'queued',:n,:b,:c,:cat,:source,:provider,:t)"),
                    {"id":job_id,"n":len(urls),"b":batch_size,"c":concurrency,"cat":category_url,"source":source,"provider":provider,"t":stamp})
        con.execute(text("INSERT INTO bulk_job_items (job_id,url,status,updated_at) VALUES (:j,:u,'queued',:t)"),
                    [{"j":job_id,"u":url,"t":stamp} for url in urls])
    return job_id

def get_bulk_job(job_id, offset=0, limit=100):
    with engine.connect() as con:
        row=con.execute(text("SELECT * FROM bulk_jobs WHERE id=:id"),{"id":job_id}).mappings().first()
        if not row: return None
        result=dict(row)
        counts=con.execute(text("""SELECT
          COUNT(*) AS total,
          SUM(CASE WHEN status='queued' THEN 1 ELSE 0 END) AS queued,
          SUM(CASE WHEN status='processing' THEN 1 ELSE 0 END) AS processing,
          SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) AS success,
          SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS failed,
          SUM(CASE WHEN status='blocked' THEN 1 ELSE 0 END) AS blocked
          FROM bulk_job_items WHERE job_id=:id"""),{"id":job_id}).mappings().one()
        result["counts"]={k:int(v or 0) for k,v in counts.items()}
        result["items"]=[dict(x) for x in con.execute(text("SELECT url,status,product_id,error,attempts FROM bulk_job_items WHERE job_id=:id ORDER BY id LIMIT :lim OFFSET :off"),{"id":job_id,"lim":limit,"off":offset}).mappings().all()]
        result["items_offset"]=offset
        result["items_limit"]=limit
        return result

def _claim_batch(job_id, batch_size):
    with engine.begin() as con:
        # The single worker claims queued rows in a short transaction; checkpoints are durable per URL.
        rows=con.execute(text("SELECT id,url,attempts FROM bulk_job_items WHERE job_id=:j AND status='queued' ORDER BY id LIMIT :n"),
                         {"j":job_id,"n":batch_size}).mappings().all()
        if not rows: return []
        ids=[r["id"] for r in rows]
        for row in rows:
            con.execute(text("UPDATE bulk_job_items SET status='processing',attempts=attempts+1,updated_at=:t WHERE id=:id"),
                        {"t":now(),"id":row["id"]})
        return [dict(r) for r in rows]

async def process_job(job_id, concurrency=2):
    with engine.begin() as con:
        con.execute(text("UPDATE bulk_jobs SET status='running',started_at=COALESCE(started_at,:t) WHERE id=:id"),
                    {"id":job_id,"t":now()})
        job_cfg=con.execute(text("SELECT batch_size,concurrency,category_url,source,provider FROM bulk_jobs WHERE id=:id"),{"id":job_id}).first()
        batch_size, concurrency, category_url, source, provider = job_cfg if job_cfg else (20,2,None,'flipkart','native')
        adapter = get_adapter(source)
    while True:
        rows=_claim_batch(job_id, batch_size or 20)
        if not rows:
            with engine.begin() as con:
                counts=con.execute(text("""SELECT
                  SUM(CASE WHEN status='queued' THEN 1 ELSE 0 END) q,
                  SUM(CASE WHEN status='processing' THEN 1 ELSE 0 END) p,
                  SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) ok,
                  SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) bad,
                  SUM(CASE WHEN status='blocked' THEN 1 ELSE 0 END) blocked
                  FROM bulk_job_items WHERE job_id=:j"""),{"j":job_id}).mappings().one()
                if (counts["q"] or 0) or (counts["p"] or 0):
                    return
                ok=int(counts["ok"] or 0); bad=int(counts["bad"] or 0); blocked=int(counts["blocked"] or 0)
                final="completed" if bad==0 and blocked==0 else ("completed_with_errors" if ok else "failed")
                con.execute(text("UPDATE bulk_jobs SET status=:s,successful=:ok,failed=:bad,processed_urls=:n,finished_at=:t WHERE id=:id"),
                            {"s":final,"ok":ok,"bad":bad+blocked,"n":ok+bad+blocked,"t":now(),"id":job_id})
            return

        batch_urls=[r["url"] for r in rows]
        if provider == "apify":
            try:
                actor_items = await run_owned_actor(
                    batch_urls,
                    max_concurrency=concurrency,
                    request_delay_secs=3,
                    navigation_timeout_secs=60,
                )
                by_actor_url = {}
                for item in actor_items:
                    key = (item.get("canonical_url") or item.get("url") or "").split("?")[0].rstrip("/").lower()
                    if key:
                        by_actor_url[key] = item
                results = []
                for requested_url in batch_urls:
                    key = requested_url.split("?")[0].rstrip("/").lower()
                    item = by_actor_url.get(key)
                    if item:
                        actor_status = item.get("scrape_status") or "success"
                        if actor_status in ("navigation_failed", "invalid_url", "blocked_by_source", "not_attempted_after_block", "failed"):
                            results.append({"url": requested_url, "data": None, "error": item.get("error") or actor_status, "blocked": actor_status in ("blocked_by_source", "not_attempted_after_block")})
                        else:
                            results.append({"url": requested_url, "data": normalize_product(item, source, requested_url), "error": None, "blocked": False})
                    else:
                        results.append({"url": requested_url, "data": None, "error": "Our Apify Actor returned no matching product for this URL", "blocked": False})
            except Exception as exc:
                # Keep each URL checkpoint visible and retry transient provider failures once.
                results = [{"url": u, "data": None, "error": ("Apify provider error: " + str(exc))[:1000], "blocked": False} for u in batch_urls]
        else:
            results=await adapter.scrape_products_batch(batch_urls, category_url=category_url, concurrency=concurrency)
            for result in results:
                if result.get("data"):
                    result["data"]=normalize_product(result["data"],source,result["url"])
        by_url={r["url"]:r for r in results}
        source_blocked=any(r["blocked"] for r in results)
        for row in rows:
            result=by_url.get(row["url"],{})
            if row["url"] not in by_url:
                with engine.begin() as con:
                    con.execute(text("UPDATE bulk_job_items SET status='blocked',error='Not attempted after an earlier URL was blocked by source',updated_at=:t WHERE id=:id"),{"t":now(),"id":row["id"]})
                continue
            if result.get("data"):
                try:
                    product_id=save_product(result["data"])
                    status="success"; error=None
                except Exception as exc:
                    product_id=None; status="failed"; error=str(exc)[:1000]
            else:
                product_id=None
                error=result.get("error") or "No extraction result"
                if result.get("blocked"):
                    status="blocked"
                elif row["attempts"] < 2 and any(x in error.lower() for x in ("timeout","timed-out","timed out","temporarily","connection reset","connection closed","http 500","http 502","http 503","http 504")):
                    status="queued"
                else:
                    status="failed"
            with engine.begin() as con:
                con.execute(text("UPDATE bulk_job_items SET status=:s,product_id=:p,error=:e,updated_at=:t WHERE id=:id"),
                            {"s":status,"p":product_id,"e":error,"t":now(),"id":row["id"]})
        if source_blocked:
            # Do not keep requesting a source that has returned an access restriction.
            with engine.begin() as con:
                con.execute(text("UPDATE bulk_job_items SET status='blocked',error='Not attempted after source returned HTTP 403/429',updated_at=:t WHERE job_id=:j AND status='queued'"),
                            {"t":now(),"j":job_id})
                counts=con.execute(text("""SELECT
                  SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) ok,
                  SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) bad,
                  SUM(CASE WHEN status='blocked' THEN 1 ELSE 0 END) blocked
                  FROM bulk_job_items WHERE job_id=:j"""),{"j":job_id}).mappings().one()
                con.execute(text("UPDATE bulk_jobs SET status='blocked_by_source',successful=:ok,failed=:bad,processed_urls=:n,finished_at=:t WHERE id=:j"),
                            {"ok":int(counts["ok"] or 0),"bad":int(counts["bad"] or 0),
                             "n":int(counts["ok"] or 0)+int(counts["bad"] or 0)+int(counts["blocked"] or 0),
                             "t":now(),"j":job_id})
            return
        await asyncio.sleep(1)

async def worker_loop():
    # Recover interrupted checkpoints after a worker restart.
    with engine.begin() as con:
        con.execute(text("UPDATE bulk_job_items SET status='queued',updated_at=:t WHERE status='processing' AND job_id IN (SELECT id FROM bulk_jobs WHERE status='running')"),
                    {"t":now()})
        con.execute(text("UPDATE bulk_jobs SET status='queued' WHERE status='running'"))
    while True:
        with engine.connect() as con:
            row=con.execute(text("SELECT id FROM bulk_jobs WHERE status='queued' ORDER BY created_at LIMIT 1")).first()
        if row:
            await process_job(row[0])
        else:
            await asyncio.sleep(3)
