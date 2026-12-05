"""Bounded monitoring of previously observed official pages; durable idempotent outbox."""
import argparse,hashlib,json,os,time
from datetime import datetime,timezone,timedelta
from pathlib import Path
from collections import Counter
import discover
import hospital_live_review as live
import hospital_review as cached

TABLE="monitor_v083"; EVENTS="monitor_events_v083"; BUDGET="monitor_budget_v083"
VERSION="0.8.3"; MAX_MINUTES=10; MONTH_CAP=620; MAX_TARGETS=30
def now(): return datetime.now(timezone.utc)
def digest(obj): return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def read(api,table,select,filters=None,order="target_id"):
    result=[]; offset=0
    while True:
        q={"select":select,"order":order,"limit":100,"offset":offset}; q.update(filters or {})
        part=api(table,q); result.extend(part)
        if len(part)<100: return result
        offset+=len(part)
def canonical(p):
    # Evidence quotes and timestamps are retained in raw evidence but excluded from
    # semantic comparisons. No page-wide content hash is used as a job alert.
    jobs=[]
    for b in p.get("blocks",[]):
        if b.get("status")!="live_positive_candidate": continue
        fields={k:sorted(set(cached.norm(x["value"]) for x in b.get("fields",{}).get(k,[]) if x.get("value"))) for k in cached.FIELDS}
        job={"anchor":cached.norm(b.get("anchor","")),"fields":fields}
        if job not in jobs: jobs.append(job)
    jobs.sort(key=digest)
    return {"status":p["status"],"jobs":jobs,"agency":sorted(set(cached.norm(x) for x in p.get("agency_refusal_quotes",[]))),"closure":sorted(set(cached.norm(x) for x in p.get("closure_quotes",[])+p.get("deadline_expired_quotes",[])+p.get("historical_quotes",[])))}
def changes(before,after):
    if after["status"]=="historical_or_closed" and after["closure"] and before["status"]!="historical_or_closed": return "closure_candidate"
    if after["status"]!="live_positive_candidate":
        return "needs_review" if before!=after else None
    if before["status"]!="live_positive_candidate": return "new_candidate"
    # Compare only structured job blocks; additions and removals are reviewable
    # changes, not automatically confirmed new individual vacancies.
    if before["jobs"]!=after["jobs"] or before["agency"]!=after["agency"]: return "conditions_changed"
    return None
def seed(api):
    src=read(api,live.TABLE,"facility_id,status,pages,checked_at",{"status":"in.(live_positive_candidate,needs_review)"},order="facility_id")
    roots={r["facility_id"]:r for r in read(api,"hospital_discovery_v08","facility_id,homepage_url,facilities!inner(website,website_url_valid)",order="facility_id")}
    existing={r["target_id"] for r in read(api,TABLE,"target_id")}
    targets=[]
    for r in src:
        d=roots[r["facility_id"]]; root=d.get("homepage_url"); f=d["facilities"]
        if not f["website_url_valid"] or not root or not live.approved(root,f["website"]): continue
        for p in r["pages"]:
            if not p.get("url") or not live.approved(p["url"],root): continue
            if p["status"] not in ("live_positive_candidate","needs_review") or not p.get("blocks"): continue
            priority=1 if r["status"]=="live_positive_candidate" and p["status"]=="live_positive_candidate" else 2
            target_id=digest([r["facility_id"],p["url"]])
            if target_id in existing: continue
            b=canonical(p); targets.append({"target_id":target_id,"facility_id":r["facility_id"],"url":p["url"],"root_url":root,"priority":priority,"baseline":b,"baseline_hash":digest(b),"last_checked_at":p.get("checked_at") or r["checked_at"],"health":"pending"})
            existing.add(target_id)
    for i in range(0,len(targets),50): api(TABLE,{"on_conflict":"target_id"},targets[i:i+50])
    print("Seeded",len(targets),flush=True)
def reserve(api,run_id,minutes,clock=now):
    # UTC month aligns to the local conservative ledger. Shared account spend is
    # NOT observable; the operator must enable zero paid overage and opt in.
    if not 1<=minutes<=MAX_MINUTES: raise ValueError("minute limit")
    t=clock(); start=t.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    rows=read(api,BUDGET,"run_id,minutes",{"reserved_at":"gte."+start.isoformat()},order="run_id")
    if any(r["run_id"]==run_id for r in rows): return False
    if sum(r["minutes"] for r in rows)+minutes>MONTH_CAP: return False
    api(BUDGET,{},[{"run_id":run_id,"reserved_at":t.isoformat(),"minutes":minutes}])
    return True
def flush_events(api,row):
    # Event ID is deterministic per target and transition; the pending buffer is
    # committed atomically with state on one row, so a crash cannot lose an event.
    for e in row.get("events",[]):
        # Preserve already sent/dismissed state: lookup before insert, one writer.
        found=api(EVENTS,{"select":"event_id","event_id":"eq."+e["event_id"],"limit":1})
        if not found: api(EVENTS,{},[e])
    if row.get("events"):
        payload=dict(row,events=[])
        api(TABLE,{"on_conflict":"target_id"},[payload])
def update(api,row,after,evidence,t):
    before=row["baseline"]; kind=changes(before,after)
    payload=dict(row,last_checked_at=t.isoformat(),next_check_at=(t+timedelta(hours=12 if row["priority"]==1 else 72)).isoformat(),health="ok" if after["status"]=="live_positive_candidate" else "needs_review",last_error=None,baseline=after,baseline_hash=digest(after),events=[])
    if kind:
        e={"event_id":digest([row["target_id"],row["baseline_hash"],digest(after),row.get("last_checked_at")]),"target_id":row["target_id"],"facility_id":row["facility_id"],"detected_at":t.isoformat(),"event_type":kind,"event":{"url":row["url"],"before":before,"after":after,"evidence":evidence,"verification":"official_text_candidate_not_employer_confirmed"}}
        payload["events"]=[e]
    api(TABLE,{"on_conflict":"target_id"},[payload]); flush_events(api,payload)
def fail(api,row,reason,t,denied=False):
    # Never replace positive evidence with a transport failure.
    health="paused" if denied else "unavailable"
    payload=dict(row,health=health,last_error=reason[:200],last_checked_at=t.isoformat(),next_check_at=(t+timedelta(hours=24)).isoformat())
    # An access outage is a review event, not a closed job. Notify once per outage.
    if row.get("health") not in ("paused","unavailable") and row.get("facility_id"):
        payload["events"]=[{"event_id":digest([row["target_id"],"access",row.get("last_checked_at")]),"target_id":row["target_id"],"facility_id":row["facility_id"],"detected_at":t.isoformat(),"event_type":"needs_review","event":{"url":row["url"],"before":row["baseline"],"after":None,"reason":reason[:200],"verification":"access_failure_not_closure"}}]
    api(TABLE,{"on_conflict":"target_id"},[payload]); flush_events(api,payload)
def cycle(api,minutes,run_id,limit):
    if not reserve(api,run_id,minutes): print("Budget or duplicate run: no crawl"); return
    deadline=time.monotonic()+max(0,minutes-3)*60
    # Resolve interrupted outboxes before reading new data.
    for r in read(api,TABLE,"*",{"events":"neq.[]"}): flush_events(api,r)
    denied={r["host"] for r in read(api,live.DENIED,"host",order="host")}
    meta={r["facility_id"]:r["name"] for r in read(api,"facilities","facility_id,name",{"facility_type":"eq.hospital"},order="facility_id")}
    # Reserve some capacity for weaker candidates, preventing indefinite starvation.
    # Interleave both tiers; due times are targets, not guaranteed SLAs.
    common={"select":"*","health":"neq.paused","next_check_at":"lte."+now().isoformat(),"order":"next_check_at,target_id"}
    high=api(TABLE,dict(common,priority="eq.1",limit=limit))
    low=api(TABLE,dict(common,priority="eq.2",limit=limit))
    rows=[]
    while len(rows)<limit and (high or low):
        for _ in range(3):
            if high and len(rows)<limit: rows.append(high.pop(0))
        if low and len(rows)<limit: rows.append(low.pop(0))
    for r in rows:
        if time.monotonic()>=deadline: break
        t=now()
        if live.host(r["root_url"]) in denied or not live.approved(r["url"],r["root_url"]):
            fail(api,r,"denied_or_unapproved_host",t,True); continue
        f=live.Fetcher(api,denied,r["root_url"],deadline)
        try:
            # Recheck homepage and clearly linked terms each cycle, never follow external terms.
            root,page=f.page(r["root_url"])
            if not live.name_match(meta[r["facility_id"]],page.all_text): raise live.Deferred("homepage_scope_uncertain")
            terms=[]
            import re
            from urllib.parse import urljoin,urldefrag
            for href,label in page.links:
                if re.search(r"利用規約|サイトのご利用|サイト利用|サイトポリシー|著作権について",label):
                    u=discover.normalize_url(urldefrag(urljoin(root,href))[0])
                    if u not in terms: terms.append(u)
            if len(terms)>2: raise live.Deferred("multiple_terms_manual")
            for u in terms: f.page(u)
            final,doc=(root,page) if r["url"]==r["root_url"] else f.page(r["url"])
            p=live.classify(final,doc,meta[r["facility_id"]],now())
            # Redirected URL can change the scope; treat as uncertain instead of
            # silently replacing the registered official page.
            if final!=r["url"] and r["url"]!=r["root_url"]: raise live.Deferred("redirect_changed_manual_review")
            if not p["facility_name_match"]: raise live.Deferred("page_scope_uncertain")
            update(api,r,canonical(p),p,now())
        except PermissionError as e: fail(api,r,str(e),now(),True)
        except (live.Deferred,OSError,ValueError,UnicodeError) as e:
            if time.monotonic()>=deadline: break
            fail(api,r,str(e),now())
def report(api):
    targets=read(api,TABLE,"target_id,priority,health")
    events=read(api,EVENTS,"event_id,event_type,notification_status",order="event_id")
    summary={"version":VERSION,"targets":len(targets),"priority":dict(Counter(r["priority"] for r in targets)),"health":dict(Counter(r["health"] for r in targets)),"events":dict(Counter(r["event_type"] for r in events)),"pending_notifications":sum(r["notification_status"]=="pending" for r in events),"ai_calls":0}
    Path("monitor_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)
def main():
    p=argparse.ArgumentParser(); p.add_argument("--mode",choices=["seed","scan","report"],default="seed"); p.add_argument("--minutes",type=int,default=10); p.add_argument("--limit",type=int,default=30); a=p.parse_args()
    discover.UA="MediscopePilot/0.8.3"
    if a.mode=="seed": seed(discover.api)
    if a.mode=="scan":
        if os.environ.get("MONITOR_FREE_CONFIRMED")!="yes": p.error("free allowance confirmation required")
        if not 1<=a.limit<=MAX_TARGETS: p.error("target limit")
        run_id=os.environ["GITHUB_RUN_ID"]+":"+os.environ["GITHUB_RUN_ATTEMPT"]
        cycle(discover.api,a.minutes,run_id,a.limit)
    report(discover.api)
if __name__=="__main__": main()
