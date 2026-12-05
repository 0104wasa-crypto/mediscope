"""Bounded hospital rollout; DB checkpoint after each completed facility."""
import argparse, json, os, time
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import discover

TABLE="hospital_discovery_v08"
MAX_BATCH=100
WORKERS=4

def pending_batch(api,limit):
    if not 1<=limit<=MAX_BATCH: raise ValueError("batch must be 1..100")
    rows=api(TABLE,{"select":"facility_id,facilities!inner(facility_id,name,address,website,website_url_valid,facility_type,prefecture)","status":"eq.pending","facilities.facility_type":"eq.hospital","order":"facility_id","limit":limit})
    facilities=[r["facilities"] for r in rows]
    if any(r["facility_type"]!="hospital" for r in facilities) or len({r["facility_id"] for r in facilities})!=len(facilities): raise ValueError("invalid hospital cohort")
    return facilities

def scan(f,crawler=discover.discover):
    if not f["website_url_valid"] or not f.get("website"):
        return dict(facility_id=f["facility_id"],status="needs_official_url",resolved_url=None,job_decision="needs_review",decision_reason="missing_or_invalid_master_url",review_type="unavailable",candidates=[{"kind":"official_search_lead","url":discover.rediscovery_leads(f)}],ai_context=[],elapsed_ms=0,error_detail=None)
    return crawler(f)

def persist(api,f,r,batch_id):
    if r["facility_id"]!=f["facility_id"]: raise ValueError("facility mismatch")
    if r["status"] not in {"doctor_candidate","recruitment_candidate","not_found","blocked","error","needs_official_url"}: raise ValueError("invalid result")
    payload={k:r.get(k) for k in ("facility_id","status","job_decision","decision_reason","review_type","elapsed_ms","error_detail")}
    payload.update(checked_at=datetime.now(timezone.utc).isoformat(),homepage_url=r.get("resolved_url"),candidates=r.get("candidates",[]),ai_context=r.get("ai_context",[])[:4],batch_id=batch_id)
    api(TABLE,{"on_conflict":"facility_id"},[payload])

def run(api,limit,batch_id,crawler=discover.discover,workers=WORKERS,deadline=None):
    rows=pending_batch(api,limit)
    results=[]
    # Each chunk is small; a completed checkpoint survives a cancelled workflow.
    for i in range(0,len(rows),workers):
        if deadline is not None and time.monotonic()>=deadline: break
        chunk=rows[i:i+workers]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures=[pool.submit(scan,f,crawler) for f in chunk]
            for f,future in zip(chunk,futures):
                r=future.result()
                persist(api,f,r,batch_id)
                results.append(r)
                print("Saved",f["facility_id"],r["status"],flush=True)
    return rows,results

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--batch",type=int,default=25)
    p.add_argument("--check-db",action="store_true")
    a=p.parse_args()
    if a.check_db:
        print(json.dumps({"db_read_ok":True,"next_pending":len(pending_batch(discover.api,1))}))
        return
    discover.UA="MediscopePilot/0.8"
    batch_id=os.environ.get("GITHUB_RUN_ID","manual")+":"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    start=time.monotonic()
    rows,results=run(discover.api,a.batch,batch_id)
    discover.export_review_queue(results,rows,path="hospital_ai_queue.json")
    summary={"batch_id":batch_id,"selected":len(rows),"saved":len(results),"status_counts":dict(Counter(r["status"] for r in results)),"elapsed_seconds":round(time.monotonic()-start,2),"engine_version":"0.8","ai_enabled":False}
    Path("hospital_batch_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__": main()
