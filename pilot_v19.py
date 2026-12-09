"""Frozen V1.9 holdout capture and one-stage facility audit export.
Read-only apart from the existing deny-host safety writes. No external roots
are newly authorized by this workflow. No paid AI or production publication.
"""
import argparse,json,os,time
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from urllib.parse import urlsplit
import clinic_discovery as clinic
import discover
import hospital_live_review as live
import pilot_v16 as v16
import pilot_v17 as v17
import pilot_v182 as v182
from pilot_v15 import blind_meta,packet_digest,write_json
from clinic_rollout import HostLocks

COHORT=Path("validation/v19_holdout_cohort.json")
MAX_BYTES=180000
MAX_SOURCES=24
PAGE_FIELDS=("url","from_url","link_label","root_url","root_provenance","checked_at","requested_url","external_source_edge","identity","identity_context")
def load_rows():
    rows=v17.load_cohort(COHORT)
    old=json.loads(Path("validation/v17_holdout_cohort.json").read_text(encoding="utf-8"))
    prior=set(old["excluded_prior_ids"])|{r["facility_id"] for r in old["facilities"]}
    old_hosts={live.host(r["website"]) for r in old["facilities"]}
    if prior & {r["facility_id"] for r in rows} or old_hosts & {live.host(r["website"]) for r in rows}:raise ValueError("prior cohort overlap")
    if {r["facility_id"] for r in rows}&(v182.TARGETS|{x[0] for x in v182.APPROVED}):raise ValueError("development fixture overlap")
    return rows

def audit_facilities(packet,observations):
    if packet["packet_digest"]!=packet_digest(packet["bundles"]):raise ValueError("source digest")
    obs={o["facility"]["facility_id"]:o for o in observations}
    fac={f["facility_id"]:f for f in packet["facilities"]}
    man={m["facility_id"]:m for m in packet["capture_manifest"]}
    if len(obs)!=len(observations) or len(fac)!=len(packet["facilities"]) or len(man)!=len(packet["capture_manifest"]) or set(obs)!=set(fac) or set(man)!=set(fac):raise ValueError("cohort coverage")
    groups=defaultdict(list);seen=set()
    for b in packet["bundles"]:
        if b["facility_id"] not in fac or b["bundle_id"] in seen:raise ValueError("bundle identity")
        seen.add(b["bundle_id"]);groups[b["facility_id"]].append(b)
    fs=[];manifest=[]
    for fid,f in sorted(fac.items(),key=lambda x:(x[1]["prefecture"],x[0])):
        o=obs[fid]
        if o["facility"]!=f:raise ValueError("metadata drift")
        pages=[];byurl={}
        for raw in o["pages"]:
            url=raw["url"]
            if url in byurl:raise ValueError("ambiguous page URL")
            pid=f"P{len(pages)+1:02d}";byurl[url]=pid
            p={k:raw.get(k) for k in PAGE_FIELDS};p["identity"]=p["identity"] or {};p["identity_context"]=p["identity_context"] or []
            pages.append(dict(p,page_id=pid))
        sources=[]
        for b in groups[fid]:
            if b["url"] not in byurl:raise ValueError("unobserved source URL")
            sources.append({**{k:b[k] for k in ("bundle_id","url","observation_date","source_incomplete","evidence")},
                "source_id":f"S{len(sources)+1:02d}","page_id":byurl[b["url"]],"selection_reason":"all_parsed_units"})
        if len(sources)!=man[fid]["bundle_count"]:raise ValueError("manifest coverage")
        manifest.append({"facility_id":fid,"capture_status":o["capture_status"],"source_count":len(sources),
            "observed_page_count":len(pages),"manual_lead_count":len(o["result"].get("manual_leads",[])),"manual_reason":o["result"].get("reason","")})
        if sources:
            fs.append({"facility":f,"capture_status":o["capture_status"],"official_status":o["result"].get("official_status"),
                "manual_lead_count":len(o["result"].get("manual_leads",[])),"page_index":pages,"sources":sources})
    if sum(len(f["sources"]) for f in fs)!=len(seen):raise ValueError("source loss")
    return fs,manifest

def compact_bytes(fs):
    return len(json.dumps(fs,ensure_ascii=False,separators=(",",":")).encode("utf-8"))
def packets(fs,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);idx=[];current=[]
    def emit(items):
        if not items:return
        n=sum(len(f["sources"]) for f in items);size=compact_bytes(items);name=f"audit_{len(idx)+1:02d}.json"
        p={"schema_version":"1.8-audit","packet_digest":packet_digest(items),"facilities":items}
        write_json(out/name,p);idx.append({"filename":name,"packet_digest":p["packet_digest"],"facility_count":len(items),"source_count":n,"compact_bytes":size,
            "oversized_single_facility":size>MAX_BYTES or n>MAX_SOURCES})
    for f in fs:
        trial=current+[f]
        if current and (compact_bytes(trial)>MAX_BYTES or sum(len(x["sources"]) for x in trial)>MAX_SOURCES or current[0]["facility"]["prefecture"]!=f["facility"]["prefecture"]):
            emit(current);current=[f]
        else:current=trial
    emit(current)
    if sum(x["facility_count"] for x in idx)!=len(fs) or sum(x["source_count"] for x in idx)!=sum(len(f["sources"]) for f in fs):raise ValueError("batch loss")
    write_json(out/"index.json",idx);return idx

def run(api,rows,out,minutes):
    def guarded(path,params=None,body=None):
        if body is not None and path!=live.DENIED:raise RuntimeError("non-safety write")
        return api(path,params,body)
    out=Path(out);out.mkdir(parents=True,exist_ok=True);cap=out/"capture";cap.mkdir(exist_ok=True)
    denied=clinic.denied_hosts(guarded);locks=HostLocks();deadline=time.monotonic()+(minutes-3)*60
    obs=[]
    def capture(row):
        if time.monotonic()>=deadline:return v182.skipped(row,"time_budget")
        return v182.capture(guarded,row,denied,deadline,locks)
    with (cap/"observations.jsonl").open("w",encoding="utf-8") as file:
        with ThreadPoolExecutor(max_workers=4) as pool:
            fs={pool.submit(capture,row):row for row in rows}
            for future in as_completed(fs):
                try:o=future.result()
                except Exception as e:o=v182.skipped(fs[future],"capture_error:"+type(e).__name__)
                obs.append(o);file.write(json.dumps(o,ensure_ascii=False)+"\n");file.flush()
    summary=v16.export(rows,obs,cap)
    whole=json.loads((cap/"muse_input.json").read_text(encoding="utf-8"))
    fs,man=audit_facilities(whole,obs);idx=packets(fs,out/"audit_batches")
    write_json(out/"audit_manifest.json",man)
    (out/"muse_audit.txt").write_text(Path("validation/v19_muse_audit.txt").read_text(encoding="utf-8"),encoding="utf-8")
    summary.update(experiment="1.9",audit_facilities=len(fs),audit_sources=sum(len(f["sources"]) for f in fs),audit_batches=len(idx),
        oversized_batches=sum(x["oversized_single_facility"] for x in idx),source_selection="all_parsed_units",no_new_external_approvals=True)
    write_json(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False))

def main():
    p=argparse.ArgumentParser();p.add_argument("--output",default="v19_report");p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=40);a=p.parse_args()
    rows=load_rows();out=Path(a.output);v17.independent(rows,out/"independent")
    # Reuse the original label schema, not previous outcomes.
    f=out/"independent"/"independent_instructions.txt"
    f.write_text(f.read_text(encoding="utf-8").replace("Ver.1.7","Ver.1.9"),encoding="utf-8")
    if a.prepare_only:print(json.dumps({"frozen_facilities":len(rows),"ai_calls":0,"published":False}));return
    if os.environ.get("V19_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=40:p.error("free allowance confirmation required")
    discover.UA="MediscopePilot/1.6"
    run(discover.api,rows,out,a.minutes)
if __name__=="__main__":main()
