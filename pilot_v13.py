"""Bounded, non-publishing live pilot for V1.3."""
import argparse
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import clinic_discovery as c
import discover
from clinic_rollout import HostLocks
import hospital_live_review as live
from structured_evidence_v13 import StructuredPage,identity,analyze

class FetcherV13(live.Fetcher):
    page_factory=StructuredPage

def run(api,limit,minutes,output):
    cohort=json.loads(Path("validation/v12_pilot_ids.json").read_text())
    if len(cohort)!=60 or len({x["facility_id"] for x in cohort})!=60:
        raise RuntimeError("invalid frozen cohort")
    # Interleave groups so a partial run still samples each category.
    groups={}
    for x in cohort:
        groups.setdefault((x["facility_type"],x["review_v12"]),[]).append(x)
    selected=[xs[i] for i in range(15) for xs in groups.values()][:limit]
    deadline=time.monotonic()+(minutes-3)*60
    denied=c.denied_hosts(api)
    locks=HostLocks()
    out=Path(output);out.mkdir(parents=True,exist_ok=True)
    def task(x):
        if time.monotonic()>=deadline:
            return None
        fid=x["facility_id"]
        meta=api("facilities",{"select":"facility_id,facility_type,name,website,website_url_valid,address,phone","facility_id":"eq."+fid})
        if len(meta)!=1 or meta[0]["facility_type"]!=x["facility_type"]:
            raise RuntimeError("pilot facility mismatch")
        f=meta[0]
        seeds=api("recruitment_links_v086",{"select":"url","facility_id":"eq."+fid,"order":"url","limit":30})
        with locks.get(f.get("website")):
            if time.monotonic()>=deadline:
                return None
            q={"facility_id":fid,"input_url":f.get("website"),"facilities":f}
            extra=[]
            def collect_parser(url,page,name,link,checked):
                base=c.page_record(url,page,name,link,checked)
                evidence=analyze(page,f,checked)
                extra.append(dict(url=url,checked_at=checked.isoformat(),**evidence))
                return base
            r=c.process(api,q,denied,deadline,fetcher=FetcherV13,facility_types=("clinic","hospital"),
                        seed_urls=[s["url"] for s in seeds],page_parser=collect_parser,
                        homepage_match=lambda f,p: identity(f,p)["homepage_candidate"])
            if time.monotonic()>=deadline:
                return None
        roles=[s for p in extra for s in p["sections"] if s["role"] in ("physician","mixed")]
        if roles: status="physician_section_observed_unverified"
        elif any(s["role"]=="other" for p in extra for s in p["sections"]):status="other_role_observed_unverified"
        elif not extra:status="source_or_identity_unavailable"
        else:status="role_unresolved"
        return dict(cohort=x,result=r,structured_pages=extra,review={"status":status})
    counts=Counter()
    with (out/"observations.jsonl").open("w",encoding="utf-8") as file:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for f in as_completed([pool.submit(task,x) for x in selected]):
                item=f.result()
                if item is None:
                    continue
                file.write(json.dumps(item,ensure_ascii=False)+"\n");file.flush()
                counts[item["review"]["status"]]+=1
    summary={"selected":len(selected),"completed":sum(counts.values()),"review_counts":dict(counts),
             "published":False,"independent_accuracy_verified":False}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--limit",type=int,default=12)
    p.add_argument("--minutes",type=int,default=20)
    p.add_argument("--output",default="v13_pilot_report")
    a=p.parse_args()
    if not 1<=a.limit<=60 or not 5<=a.minutes<=40:
        p.error("pilot bounds")
    if os.environ.get("V13_FREE_CONFIRMED")!="yes":
        p.error("confirm account free allowance and disabled paid overage")
    discover.UA="MediscopePilot/1.3"
    run(discover.api,a.limit,a.minutes,a.output)
if __name__=="__main__":
    main()
