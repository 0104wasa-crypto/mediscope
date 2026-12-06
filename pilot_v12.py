"""Bounded, non-publishing live pilot for V1.2."""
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
from evidence_review_v12 import review_saved,review_live_page

def parser(url,page,name,link,checked,extra=None):
    base=c.page_record(url,page,name,link,checked)
    # Match the baseline parser's removal of recruitment-only navigation labels.
    labels=sorted({c.norm(label) for _,label in page.links if c.hiring_label(label)},key=len,reverse=True)
    lines=[]
    for line in c.cached.source_lines(page.text):
        rem=c.norm(line).replace(c.norm(name),"").strip()
        for label in labels:
            if label:
                rem=rem.replace(label,"").strip()
        if not rem and any(label in c.norm(line) for label in labels if label):
            continue
        lines.append(line)
    evidence=review_live_page(url,"\n".join(lines),page.all_text,name,checked)
    if base is not None:
        base["experimental_v12"]=evidence
    elif extra is not None and evidence["sections"]:
        extra.append({"url":url,"facility_name_match":live.name_match(name,page.all_text),
                      "checked_at":checked.isoformat(),"experimental_v12":evidence})
    return base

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
        meta=api("facilities",{"select":"facility_id,facility_type,name,website,website_url_valid","facility_id":"eq."+fid})
        if len(meta)!=1 or meta[0]["facility_type"]!=x["facility_type"]:
            raise RuntimeError("pilot facility mismatch")
        f=meta[0]
        seeds=api("recruitment_links_v086",{"select":"url","facility_id":"eq."+fid,"order":"url","limit":30})
        with locks.get(f.get("website")):
            if time.monotonic()>=deadline:
                return None
            q={"facility_id":fid,"input_url":f.get("website"),"facilities":f}
            extra=[]
            def collect_parser(*args):
                return parser(*args,extra=extra)
            r=c.process(api,q,denied,deadline,facility_types=("clinic","hospital"),seed_urls=[s["url"] for s in seeds],page_parser=collect_parser)
            if time.monotonic()>=deadline:
                return None
        decision=review_saved({"map_evidence_state":"needs_review","discovery_reason":r["reason"]},r["recruitment_pages"]+extra,r["manual_leads"])
        return dict(cohort=x,result=r,experimental_extra_pages=extra,review=decision)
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
    p.add_argument("--output",default="v12_pilot_report")
    a=p.parse_args()
    if not 1<=a.limit<=60 or not 5<=a.minutes<=40:
        p.error("pilot bounds")
    if os.environ.get("V12_FREE_CONFIRMED")!="yes":
        p.error("confirm account free allowance and disabled paid overage")
    discover.UA="MediscopePilot/1.2"
    run(discover.api,a.limit,a.minutes,a.output)
if __name__=="__main__":
    main()
