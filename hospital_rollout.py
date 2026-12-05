"""One manually launched bounded rollout; no AI or recurring billing."""
import argparse,csv,json,os,time,math
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
import discover
import hospital_discovery as h

TOTAL=1521
MAX_MINUTES=300
# Reserve the entire job allowance before crawling; never assume a free plan.
# GitHub's account-wide usage and paid-overage settings are external.
def all_rows(api):
    rows=[]
    for offset in range(0,TOTAL,200):
        part=api(h.TABLE,{"select":"facility_id,status,homepage_url,job_decision,decision_reason,review_type,checked_at,candidates,facilities!inner(name,prefecture,address,phone,facility_type)","facilities.facility_type":"eq.hospital","order":"facility_id","limit":200,"offset":offset})
        rows.extend(part)
    if len(rows)!=TOTAL or len({r["facility_id"] for r in rows})!=TOTAL: raise RuntimeError("hospital cohort mismatch")
    return rows

def safe_cell(v):
    s=str(v or "")
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s

def report(api,folder="hospital_report"):
    rows=all_rows(api)
    folder=Path(folder); folder.mkdir(exist_ok=True,parents=True)
    counts=defaultdict(Counter)
    for r in rows: counts[r["facilities"]["prefecture"]][r["status"]]+=1
    statuses=("pending","doctor_candidate","recruitment_candidate","not_found","blocked","error","needs_official_url")
    summary=[]
    for pref,c in sorted(counts.items()):
        total=sum(c.values())
        summary.append(dict(prefecture=pref,total=total,processed=total-c["pending"],**{s:c[s] for s in statuses}))
    with (folder/"prefecture_progress.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0])); w.writeheader(); w.writerows(summary)
    with (folder/"doctor_candidates.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["facility_id","name","prefecture","address","phone","homepage_url","candidate_url","evidence","checked_at","verification"])
        for r in rows:
            if r["status"]!="doctor_candidate": continue
            m=r["facilities"]
            for c in r.get("candidates") or []:
                if c.get("kind")!="doctor_candidate" or not c.get("url"): continue
                w.writerow([safe_cell(v) for v in (r["facility_id"],m["name"],m["prefecture"],m["address"],m.get("phone"),r["homepage_url"],c["url"],c.get("evidence"),r["checked_at"],"unverified_candidate")])
    pending=sum(x["pending"] for x in summary)
    result={"total":TOTAL,"processed":TOTAL-pending,"pending":pending,"prefectures":summary}
    (folder/"progress.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return result

def rollout(api,minutes,runner=h.run,clock=time.monotonic,reporter=report):
    if not 1<=minutes<=MAX_MINUTES: raise ValueError("invalid minute cap")
    # Leave time for reports and a bounded final chunk; job has separate hard timeout.
    deadline=clock()+max(0,minutes-5)*60
    batch_id=os.environ.get("GITHUB_RUN_ID","manual")+":"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    progress=reporter(api)
    batch=0
    while progress["pending"]:
        if clock()>=deadline: return "time_budget"
        batch+=1
        rows,results=runner(api,100,batch_id+":"+str(batch),deadline=deadline)
        if not results: return "time_budget" if clock()>=deadline else "no_progress"
        progress=reporter(api)
        if len(results)<len(rows) and progress["pending"]: return "time_budget"
    return "complete"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--minutes",type=int,default=240)
    p.add_argument("--report-only",action="store_true")
    a=p.parse_args()
    discover.UA="MediscopePilot/0.8.1"
    if a.report_only: report(discover.api); return
    if os.environ.get("ROLLOUT_FREE_CONFIRMED")!="yes": p.error("confirm remaining free minutes and paid overage disabled")
    try:
        reason=rollout(discover.api,a.minutes)
        print(json.dumps({"stop_reason":reason,"ai_calls":0}),flush=True)
        if reason=="no_progress": raise SystemExit(2)
    finally:
        report(discover.api)
if __name__=="__main__": main()
