"""V0.8.5.1: all-prefecture, all-specialty bounded clinic rollout.
One manual run processes successive batches until pending=0 or the deadline.
No scheduled monitoring; no search engine automation or bypasses.
"""
import argparse,csv,json,os,time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from threading import Lock
import clinic_discovery as c
import hospital_live_review as live
import discover
from hospital_rollout import safe_cell

MAX_WORKERS=8
MAX_MINUTES=300
BATCH=100
VERSION="0.8.5.1"

class HostLocks:
    def __init__(self):
        self.guard=Lock()
        self.locks={}
    def get(self,url):
        h=live.host(url) or "__invalid__"
        with self.guard:
            return self.locks.setdefault(h,Lock())

def execute_batch(api,selected,denied,deadline,batch_id,locks,workers=MAX_WORKERS,processor=c.process,clock=time.monotonic):
    # Group by normalized host (www/non-www share a lock).
    # Same-host facility work never overlaps, including robots/terms checks.
    def task(q):
        with locks.get(q.get("input_url")):
            if clock()>=deadline: return None
            r=processor(api,q,denied,deadline)
            if r["facility_id"]!=q["facility_id"]: raise RuntimeError("facility mismatch")
            if clock()>=deadline and r["status"]!="blocked": return None
            return q,r
    saved=0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures=[pool.submit(task,q) for q in selected]
        # One DB writer, completed results saved immediately; no batch loss.
        for future in as_completed(futures):
            pair=future.result()
            if pair is None: continue
            q,r=pair
            r["batch_id"]=batch_id
            c.persist(api,q,r)
            saved+=1
            print("Saved",q["facility_id"],r["status"],r["requests"],flush=True)
    return saved

def run(api,minutes,batch_id,workers=MAX_WORKERS,processor=c.process,clock=time.monotonic):
    if not 15<=minutes<=MAX_MINUTES: raise ValueError("minute cap")
    if not 1<=workers<=MAX_WORKERS: raise ValueError("worker cap")
    # Reserve ten minutes for final checkpoints/report; HTTP calls are bounded.
    deadline=clock()+(minutes-10)*60
    denied=c.denied_hosts(api)
    locks=HostLocks()
    saved=0; batches=0
    while clock()<deadline:
        # Always cover ALL prefectures and ALL specialties, priority only orders work.
        selected=c.pending(api,BATCH,0,"all")
        if not selected: return {"saved":saved,"batches":batches,"stop_reason":"all_url_candidates_processed"}
        batches+=1
        n=execute_batch(api,selected,denied,deadline,batch_id+":"+str(batches),locks,workers,processor,clock)
        saved+=n
        print("Rollout batch",batches,"saved",n,"total this run",saved,flush=True)
        if n<len(selected):
            if clock()>=deadline: break
            raise RuntimeError("unexpected incomplete batch")
    return {"saved":saved,"batches":batches,"stop_reason":"time_budget"}

def export_missing(api,folder="clinic_report"):
    # All missing/invalid URLs are represented explicitly in a separate review
    # queue. Search text is a lead for a human or approved future source, not
    # a guessed/verified URL. No external search requests are made.
    p=Path(folder); p.mkdir(parents=True,exist_ok=True)
    offset=0; total=0
    with (p/"missing_official_urls.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["facility_id","name","prefecture","address","phone","master_url","official_status","manual_search_text"])
        while True:
            rows=api(c.TABLE,{"select":"facility_id,prefecture,input_url,official_status,facilities!inner(name,address,phone)","status":"eq.needs_official_url","order":"facility_id","limit":500,"offset":offset})
            for r in rows:
                m=r["facilities"]
                q=" ".join(x for x in [m["name"],m["address"],"公式 採用情報"] if x)
                w.writerow([safe_cell(x) for x in (r["facility_id"],m["name"],r["prefecture"],m["address"],m.get("phone"),r["input_url"],r["official_status"],q)])
            total+=len(rows)
            if len(rows)<500: break
            offset+=len(rows)
    return total

def report(api,batch=None):
    s=c.report(api,batch=batch)
    n=export_missing(api)
    if n!=s["missing_url"]: raise RuntimeError("missing URL queue count mismatch")
    s.update(version=VERSION,manual_url_queue=n,workers_max=MAX_WORKERS,
             scope="all_clinics_all_prefectures_all_specialties",
             verified_current_jobs=False)
    Path("clinic_report/summary.json").write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(s,ensure_ascii=False),flush=True)
    return s

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--report-only",action="store_true")
    p.add_argument("--minutes",type=int,default=300)
    p.add_argument("--workers",type=int,default=8)
    a=p.parse_args()
    discover.UA="MediscopePilot/0.8.5.1"
    if a.report_only: report(discover.api); return
    if os.environ.get("ROLLOUT_FREE_CONFIRMED")!="yes": p.error("confirm remaining free allowance and zero paid overage")
    batch_id=os.environ.get("GITHUB_RUN_ID","manual")+":"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    outcome=None
    try: outcome=run(discover.api,a.minutes,batch_id,a.workers)
    finally: report(discover.api,outcome)
if __name__=="__main__": main()
