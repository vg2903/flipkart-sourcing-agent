import asyncio
from datetime import datetime, timezone
import uuid
from sqlalchemy import text
from app.db import engine
from app.apify_provider import fetch_product_details, ApifyActorError, ApifyConfigurationError
from app.repository import save_product

def now():
    return datetime.now(timezone.utc).isoformat()

def create_bulk_job(urls, batch_size=50):
    job_id = str(uuid.uuid4())
    stamp = now()
    with engine.begin() as con:
        con.execute(text("INSERT INTO bulk_jobs (id,status,total_urls,batch_size,created_at) VALUES (:id,'queued',:n,:b,:t)"),
                    {"id":job_id,"n":len(urls),"b":batch_size,"t":stamp})
        con.execute(text("INSERT INTO bulk_job_items (job_id,url,status,updated_at) VALUES (:j,:u,'queued',:t)"),
                    [{"j":job_id,"u":url,"t":stamp} for url in urls])
    return job_id

def get_bulk_job(job_id):
    with engine.connect() as con:
        row=con.execute(text("SELECT * FROM bulk_jobs WHERE id=:id"),{"id":job_id}).mappings().first()
        if not row: return None
        result=dict(row)
        result["items"]=[dict(x) for x in con.execute(text("SELECT url,status,product_id,error,attempts FROM bulk_job_items WHERE job_id=:id ORDER BY id LIMIT 100"),{"id":job_id}).mappings().all()]
        result["items_preview_limit"]=100
        return result

async def process_job(job_id):
    with engine.begin() as con:
        con.execute(text("UPDATE bulk_jobs SET status='running',started_at=COALESCE(started_at,:t) WHERE id=:id"),{"id":job_id,"t":now()})
    while True:
        with engine.begin() as con:
            job=con.execute(text("SELECT batch_size FROM bulk_jobs WHERE id=:id"),{"id":job_id}).first()
            if not job: return
            rows=con.execute(text("SELECT url,attempts FROM bulk_job_items WHERE job_id=:j AND status='queued' ORDER BY id LIMIT :n"),{"j":job_id,"n":job[0]}).mappings().all()
            if not rows:
                counts=con.execute(text("""SELECT COUNT(*) AS total,
                    SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) AS ok,
                    SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) AS bad,
                    SUM(CASE WHEN status='skipped' THEN 1 ELSE 0 END) AS skipped
                    FROM bulk_job_items WHERE job_id=:j"""),{"j":job_id}).mappings().one()
                ok=counts["ok"] or 0; bad=counts["bad"] or 0; skipped=counts["skipped"] or 0
                final="completed" if bad==0 and skipped==0 else ("completed_with_errors" if ok else "failed")
                con.execute(text("UPDATE bulk_jobs SET status=:s,successful=:ok,failed=:bad,skipped=:sk,processed_urls=:n,finished_at=:t WHERE id=:id"),
                    {"s":final,"ok":ok,"bad":bad,"sk":skipped,"n":counts["total"],"t":now(),"id":job_id})
                return
            for row in rows:
                con.execute(text("UPDATE bulk_job_items SET status='processing',attempts=attempts+1,updated_at=:t WHERE job_id=:j AND url=:u"),
                    {"t":now(),"j":job_id,"u":row["url"]})
        try:
            products=await fetch_product_details([r["url"] for r in rows])
            by_url={p.get("url"):p for p in products}
            for row in rows:
                item=by_url.get(row["url"])
                if not item:
                    status="failed"; pid=None; error="Actor returned no matching product record"
                else:
                    try:
                        pid=save_product(item); status="success"; error=None
                    except Exception as exc:
                        pid=None; status="failed"; error=str(exc)[:1000]
                with engine.begin() as con:
                    con.execute(text("UPDATE bulk_job_items SET status=:s,product_id=:p,error=:e,updated_at=:t WHERE job_id=:j AND url=:u"),
                        {"s":status,"p":pid,"e":error,"t":now(),"j":job_id,"u":row["url"]})
        except ApifyConfigurationError as exc:
            with engine.begin() as con:
                con.execute(text("UPDATE bulk_job_items SET status='failed',error=:e,updated_at=:t WHERE job_id=:j AND status='processing'"),
                    {"e":str(exc)[:1000],"t":now(),"j":job_id})
                con.execute(text("UPDATE bulk_jobs SET status='failed',error=:e,finished_at=:t WHERE id=:j"),
                    {"e":str(exc)[:1000],"t":now(),"j":job_id})
            return
        except ApifyActorError as exc:
            with engine.begin() as con:
                con.execute(text("""UPDATE bulk_job_items SET status=CASE WHEN attempts<3 THEN 'queued' ELSE 'failed' END,
                    error=:e,updated_at=:t WHERE job_id=:j AND status='processing'"""),
                    {"e":str(exc)[:1000],"t":now(),"j":job_id})
            await asyncio.sleep(20)
        with engine.begin() as con:
            count=con.execute(text("SELECT COUNT(*) FROM bulk_job_items WHERE job_id=:j AND status IN ('success','failed','skipped')"),{"j":job_id}).scalar_one()
            con.execute(text("UPDATE bulk_jobs SET processed_urls=:n WHERE id=:j"),{"n":count,"j":job_id})

async def worker_loop():
    with engine.begin() as con:
        con.execute(text("UPDATE bulk_job_items SET status='queued',updated_at=:t WHERE status='processing' AND job_id IN (SELECT id FROM bulk_jobs WHERE status='running')"),{"t":now()})
        con.execute(text("UPDATE bulk_jobs SET status='queued' WHERE status='running'"))
    while True:
        with engine.connect() as con:
            row=con.execute(text("SELECT id FROM bulk_jobs WHERE status='queued' ORDER BY created_at LIMIT 1")).first()
        if row: await process_job(row[0])
        else: await asyncio.sleep(5)
