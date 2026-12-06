"""Monthly rolling official-site refresh; raw evidence stays immutable.
No search-engine automation, no AI, no access-control bypass.
"""
import argparse
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import clinic_discovery as clinic
import discover
import hospital_live_review as live
import map_export as export
import trial_web
from clinic_rollout import HostLocks

TABLE = "monthly_refresh_v11"
QUEUE = "monthly_refresh_queue_v11"
WORKERS = 8
BATCH = 32
GOOD = {"doctor_candidate", "recruitment_found", "not_found"}

def month_start(t):
    return t.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)

def read_all(api, table, select, order, **filters):
    return list(clinic.read_pages(api, table, dict(select=select, **filters), order))

def due(api, cutoff, limit=BATCH):
    return api(QUEUE, {"select":"facility_id,facility_type,name,website,website_url_valid,priority,attempted_at",
        "or":"(attempted_at.is.null,attempted_at.lt."+cutoff.isoformat()+")",
        "order":"priority,attempted_at.asc.nullsfirst,facility_id","limit":limit})

def ids_filter(ids):
    return "in.("+",".join('"'+x.replace('"','\\"')+'"' for x in ids)+")"

def context(api, rows):
    f = ids_filter([r["facility_id"] for r in rows])
    previous = {r["facility_id"]:r for r in read_all(api,TABLE,"facility_id,observation","facility_id",facility_id=f)}
    links = {}
    for r in read_all(api,"recruitment_links_v086","facility_id,url","facility_id,url",facility_id=f):
        links.setdefault(r["facility_id"],[]).append(r["url"])
    return previous, links

def checkpoint(api, row, result, before, run_id):
    if row["facility_id"] != result["facility_id"]:
        raise RuntimeError("facility mismatch")
    # Retain the last usable observation if blocked, incomplete or uncertain.
    observation = before.get("observation") if before else None
    if result["status"] in GOOD and result.get("official_status") == "verified_name_match":
        # Carry forward unvisited previous pages, with their original dates.
        # They are never treated as newly verified.
        pages = result.get("recruitment_pages",[])
        urls = {p["url"] for p in pages}
        retained = [dict(p,refresh_retained=True) for p in (observation or {}).get("recruitment_pages",[]) if p["url"] not in urls]
        observation = dict(result,recruitment_pages=pages+retained)
    api(TABLE, {"on_conflict":"facility_id"}, [{"facility_id":row["facility_id"],
        "attempted_at":result["checked_at"],"attempt":result,"observation":observation,"run_id":run_id}])

def scan(api, minutes, limit, run_id, processor=clinic.process, clock=time.monotonic):
    if not 5 <= minutes <= 40 or not 1 <= limit <= 20000:
        raise ValueError("refresh bounds")
    deadline = clock() + (minutes-3)*60
    cutoff = month_start(live.now())
    denied = clinic.denied_hosts(api)
    locks = HostLocks()
    counts = Counter()
    while clock() < deadline and sum(counts.values()) < limit:
        rows = due(api,cutoff,min(BATCH,limit-sum(counts.values())))
        if not rows:
            break
        previous, links = context(api,rows)
        def task(row):
            with locks.get(row["website"]):
                if clock() >= deadline:
                    return None
                fid = row["facility_id"]
                old = previous.get(fid,{}).get("observation") or {}
                seeds = list(dict.fromkeys([p["url"] for p in old.get("recruitment_pages",[])]+links.get(fid,[])))
                q = {"facility_id":fid,"input_url":row["website"],"facilities":row}
                r = processor(api,q,denied,deadline,facility_types=("clinic","hospital"),seed_urls=seeds)
                # Interrupted work is not a completed monthly check.
                if clock() >= deadline:
                    return None
                return row,r
        completed = 0
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for future in as_completed([pool.submit(task,row) for row in rows]):
                item = future.result()
                if item is None:
                    continue
                row,result = item
                checkpoint(api,row,result,previous.get(row["facility_id"]),run_id)
                counts[result["status"]] += 1
                completed += 1
        if completed < len(rows):
            break
    report = {"month":cutoff.date().isoformat(),"checked":sum(counts.values()),
        "statuses":dict(counts),"more_due":bool(due(api,cutoff,1)),"ai_calls":0}
    Path("monthly_refresh_summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False),flush=True)
    return report

def fresh(timestamp, now):
    try:
        dt = datetime.fromisoformat(timestamp.replace("Z","+00:00"))
        return 0 <= (now-dt).total_seconds() <= 7*86400
    except (AttributeError,ValueError,TypeError):
        return False

def overlay(f, row, known, now):
    """Only new name-matched evidence can become a current candidate.
    Previous unvisited evidence remains visible as review/stale, never as closure.
    """
    a = row["attempt"]
    o = row.get("observation")
    usable = o is not None and o.get("checked_at") == a.get("checked_at") and a.get("status") in GOOD
    f["last_checked_at"] = row["attempted_at"]
    f["discovery_reason"] = a.get("reason")
    f["discovery_status"] = a.get("status","manual_review")
    old_links = {x["url"]:x for x in f["links"]}
    old_jobs = list(f["jobs"])
    # No failed/unvisited page can inherit a fresh badge from an earlier scan.
    for j in old_jobs:
        if j["evidence_state"] == "recent_positive_candidate":
            j["evidence_state"] = "stale_candidate"
    refreshed = set()
    new_jobs = []
    if o:
        if o.get("official_status") == "verified_name_match":
            f["name_matched_homepage_url"] = export.safe_url(o.get("official_url"))
            f["homepage_status"] = "verified_name_match"
        for i,p in enumerate(o.get("recruitment_pages",[])):
            url = export.safe_url(p.get("url"))
            if not url:
                continue
            matched = bool(p.get("facility_name_match"))
            evidence_id = "monthly_v11:"+f["facility_id"]+":"+str(i)
            link_status = "name_matched_observed" if matched else "scope_or_content_unconfirmed"
            old_links[url] = dict(url=url,observed_at=p.get("checked_at"),link_status=link_status,
                page_status=p.get("page_status"),page_evidence="recruitment_text_observed",
                source_layer="monthly_v11",evidence_id=evidence_id)
            if not matched:
                continue
            # Only replace old job details on an observed, attributable page.
            refreshed.add(url)
            closure = p.get("page_status") == "historical_or_closed"
            for k,b in enumerate(p.get("blocks",[])):
                if not b.get("anchor"):
                    continue
                positive = (p.get("page_status")=="live_positive_candidate"
                    and b.get("status")=="live_positive_candidate" and bool(b.get("status_quote")))
                observed_positive = bool(positive and usable and not p.get("refresh_retained")
                    and a["status"] == "doctor_candidate")
                if closure:
                    state = "historical_or_closed"
                elif observed_positive and fresh(p.get("checked_at"),now):
                    state = "recent_positive_candidate"
                elif positive:
                    state = "stale_candidate" if p.get("refresh_retained") or not fresh(p.get("checked_at"),now) else "needs_review"
                else:
                    state = "needs_review"
                job = dict(block_id=evidence_id+":"+str(k),url=url,observed_at=p.get("checked_at"),
                    link_status=link_status,evidence_state=state,last_observation_positive=observed_positive,
                    anchor=b["anchor"],status_quote=b.get("status_quote"),
                    fields=b.get("fields",{}),agency_refusal_quotes=p.get("agency_refusal_quotes",[]),source_layer="monthly_v11")
                new_jobs.append(export.exact_job_labels(job,known))
    f["links"] = list(old_links.values())
    # Keep old blocks even on refreshed pages with no replacement block: the
    # absence of text is not confirmation that a vacancy has closed.
    for j in old_jobs:
        if j["url"] in refreshed and any(n["url"]==j["url"] and n["anchor"]==j["anchor"] for n in new_jobs):
            continue
        new_jobs.append(j)
    f["jobs"] = new_jobs
    if any(j["evidence_state"]=="recent_positive_candidate" for j in new_jobs):
        f["map_evidence_state"]="recent_positive_candidate"
    elif f["jobs"] or f["links"] or a.get("status") in ("manual_review","recruitment_found","doctor_candidate"):
        f["map_evidence_state"]="needs_review"
    elif usable and a["status"]=="not_found":
        f["map_evidence_state"]="no_evidence_in_scope"
    else:
        f["map_evidence_state"]="unknown_or_unavailable"
    return f

def publish(api, publisher=trial_web.publish):
    data = export.collect(api)
    known = {r["canonical_name"] for t in ("specialty_dictionary_v084","specialty_aliases_v084")
             for r in export.read_all(api,t,"canonical_name","canonical_name")}
    byid = {f["facility_id"]:f for f in data["facilities"]}
    now = live.now()
    count = 0
    for row in clinic.read_pages(api,TABLE,{"select":"facility_id,attempted_at,attempt,observation"},"facility_id"):
        if row["facility_id"] not in byid:
            raise RuntimeError("refresh facility missing from base")
        overlay(byid[row["facility_id"]],row,known,now)
        count += 1
    if not count:
        raise RuntimeError("no refresh results: keep existing published snapshot")
    data["meta"].update(monthly_refresh_facilities=count,
        links=sum(len(f["links"]) for f in data["facilities"]),
        job_blocks=sum(len(f["jobs"]) for f in data["facilities"]))
    publisher(api,data=data)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode",choices=["scan","publish","report"],default="report")
    p.add_argument("--minutes",type=int,default=40)
    p.add_argument("--limit",type=int,default=20000)
    a = p.parse_args()
    discover.UA="MediscopeMonthly/1.1"
    if a.mode=="report":
        print(json.dumps({"next_due":due(discover.api,month_start(live.now()),1)},ensure_ascii=False))
        return
    if os.environ.get("MONTHLY_FREE_CONFIRMED")!="yes":
        p.error("confirm free allowance and disabled paid overage")
    if a.mode=="scan":
        scan(discover.api,a.minutes,a.limit,os.environ.get("GITHUB_RUN_ID","manual")+":"+os.environ.get("GITHUB_RUN_ATTEMPT","1"))
    else:
        publish(discover.api)

if __name__=="__main__":
    main()
