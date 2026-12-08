"""V1.5 frozen holdout collection. No AI calls or recruitment/map writes."""
import argparse
import csv
import hashlib
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import clinic_discovery as clinic
import discover
import hospital_live_review as live
from clinic_rollout import HostLocks
from pilot_v13 import FetcherV13
from structured_evidence_v13 import analyze, identity

COHORT=Path("validation/v15_holdout_cohort.json")
PREFS={"東京都","神奈川県","埼玉県","千葉県"}
TYPES={"clinic","hospital"}
STRATA={"recent_positive_candidate","needs_review","no_evidence_in_scope"}
MAX_BUNDLE_BYTES=18000

def load_cohort(path=COHORT):
    doc=json.loads(Path(path).read_text(encoding="utf-8"))
    rows=doc["facilities"]
    ids={r["facility_id"] for r in rows}
    combos={(r["prefecture"],r["facility_type"],r["sampling_stratum"]) for r in rows}
    if len(rows)!=24 or len(ids)!=24 or combos!={(p,t,s) for p in PREFS for t in TYPES for s in STRATA}:
        raise ValueError("wrong frozen holdout design")
    if ids & set(doc["excluded_prior_ids"]):raise ValueError("prior validation overlap")
    if len({live.host(r["website"]) for r in rows})!=24:raise ValueError("duplicate normalized hosts")
    return rows

def blind_meta(row):
    return {k:row[k] for k in ("facility_id","name","address","website","prefecture","facility_type")}

def write_json(path,value):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")

def capture(api,row,denied,deadline,locks):
    meta=blind_meta(row);fid=row["facility_id"]
    f=api("facilities",{"select":"facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture","facility_id":"eq."+fid})
    if len(f)!=1 or any(f[0].get(k)!=row[k] for k in ("facility_id","facility_type","website","name","address","prefecture")):
        return {"facility":meta,"capture_status":"master_changed","result":{},"pages":[]}
    f=f[0];pages=[]
    seeds=api("recruitment_links_v086",{"select":"url","facility_id":"eq."+fid,"order":"url","limit":30})
    def parser(url,page,name,link,checked):
        rec=clinic.page_record(url,page,name,link,checked)
        structured=analyze(page,f,checked)
        # Include full parsed body for blind source coverage audit, including unrecognized sections.
        # This is not full raw HTML; parser exclusions and truncation remain limitations.
        pages.append(dict(url=url,checked_at=checked.isoformat(),recruitment_record_observed=bool(rec),
                          units=page.structure.units,**structured))
        return rec
    with locks.get(f["website"]):
        if time.monotonic()>=deadline:
            return {"facility":meta,"capture_status":"time_budget","result":{},"pages":[]}
        r=clinic.process(api,{"facility_id":fid,"input_url":f["website"],"facilities":f},denied,deadline,
                         fetcher=FetcherV13,facility_types=("clinic","hospital"),
                         seed_urls=[x["url"] for x in seeds],page_parser=parser,
                         homepage_match=lambda fac,p:identity(fac,p)["homepage_candidate"])
    return {"facility":meta,"capture_status":"observed" if pages else "unavailable_or_no_parsed_page",
            "result":r,"pages":pages}

def split_units(lines):
    """Split without discarding any literal units; never imply adjacency across a split."""
    chunks=[];current=[];size=0
    for line in lines:
        if not isinstance(line,str) or not line.strip():continue
        n=len(line.encode("utf-8"))
        if current and size+n>MAX_BUNDLE_BYTES:
            chunks.append(current);current=[];size=0
        current.append(line);size+=n
    if current:chunks.append(current)
    return chunks

def make_bundles(observation):
    f=observation["facility"];r=observation["result"]
    bundles=[]
    for pi,page in enumerate(observation["pages"],1):
        # All structured role sections, including other roles. For a recruitment page
        # with no recognized role sections, pass its parsed body rather than infer no job.
        sections=page["sections"]
        if not sections and (page.get("recruitment_context") or page.get("recruitment_record_observed")):
            sections=[{"heading":"（採用関連ページ：職種区画未特定）","units":page["units"]}]
        for si,s in enumerate(sections,1):
            lines=[u["text"] for u in s["units"]]
            heading=s["heading"]
            if not lines or lines[0]!=heading:
                # The synthesized fallback heading is metadata, not original evidence.
                if heading!="（採用関連ページ：職種区画未特定）":lines.insert(0,heading)
            chunks=split_units(lines)
            for ci,chunk in enumerate(chunks,1):
                bid=f"{f['facility_id']}:p{pi}:s{si}:c{ci}"
                bundles.append({"bundle_id":bid,"facility_id":f["facility_id"],"facility_name":f["name"],
                    "facility_address":f["address"],"master_website":f["website"],"section_id":f"{pi}.{si}.{ci}",
                    "observation_date":datetime.fromisoformat(page["checked_at"]).astimezone(ZoneInfo("Asia/Tokyo")).date().isoformat(),
                    "checked_at":page["checked_at"],"url":page["url"],"heading":heading,
                    "source_order_verified":True,"source_incomplete":bool(page.get("truncated") or len(chunks)>1 or r.get("manual_leads")),
                    "evidence":[{"id":f"E{i:03d}","text":t} for i,t in enumerate(chunk,1)]})
    return bundles

def packet_digest(bundles):
    return hashlib.sha256(json.dumps(bundles,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def prepare_packets(rows,observations,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    byid={r["facility"]["facility_id"]:r for r in observations}
    if len(byid)!=len(observations) or not set(byid)<={r["facility_id"] for r in rows}:
        raise ValueError("capture cohort mismatch")
    all_bundles=[];manifest=[];blind=[]
    for row in rows:
        f=blind_meta(row);fid=f["facility_id"]
        ob=byid.get(fid,{"facility":f,"capture_status":"not_processed","result":{},"pages":[]})
        bundles=make_bundles(ob);all_bundles.extend(bundles)
        # Preserve captured pages separately; the model input does not contain old decisions,
        # sampling strata, reviewer labels or Python heuristic statuses.
        capture_state={"facility_id":fid,"capture_status":ob["capture_status"],
                       "page_count":len(ob["pages"]),"bundle_count":len(bundles),
                       "manual_leads":len(ob["result"].get("manual_leads",[])),
                       "truncated_pages":sum(bool(p.get("truncated")) for p in ob["pages"]),
                       "scope_note":"bounded captured HTML, not full site or verified vacancy"}
        manifest.append(capture_state)
        blind.append(f)
        packet={"schema_version":"1.5","facility":f,"capture":capture_state,"bundles":bundles,
                "packet_digest":packet_digest(bundles)}
        write_json(out/"muse_packets"/(fid.replace(":","_")+".json"),packet)
    write_json(out/"muse_input.json",{"schema_version":"1.5","packet_digest":packet_digest(all_bundles),
                                    "facilities":blind,"capture_manifest":manifest,"bundles":all_bundles})
    # Reference review: blank labels, only facility identity. No baseline states or Muse output.
    with (out/"independent_review.csv").open("w",encoding="utf-8-sig",newline="") as f:
        cols=["facility_id","name","address","website","prefecture","facility_type","reference_status",
              "evidence_urls","evidence_quotes","workplace_evidence","reviewed_at","scope_notes"]
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(blind)
    write_json(out/"capture_manifest.json",manifest)
    from ai_staged_muse_v148 import PROMPT, prompts
    from shutil import copyfile
    ps=prompts(PROMPT.read_text(encoding="utf-8"))
    guide=Path("validation/muse_handoff_v15.md")
    copyfile(guide,out/"muse_handoff_v15.md")
    for stage in ("extract","judge"):
        (out/("muse_"+stage+".txt")).write_text(ps[stage],encoding="utf-8")
    summary={"facilities":len(rows),"captured_records":len(observations),"facilities_with_bundles":sum(bool(x["bundle_count"]) for x in manifest),
             "bundles":len(all_bundles),"capture_counts":dict(Counter(x["capture_status"] for x in manifest)),
             "ai_calls":0,"published":False,"independent_accuracy_verified":False}
    write_json(out/"summary.json",summary)
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    return summary

def run(api,rows,out,minutes):
    # Only existing deny-host safety writes may occur. All recruitment data stays local.
    def guarded(path,params=None,body=None):
        if body is not None and path!=live.DENIED:raise RuntimeError("pilot attempted non-safety write")
        return api(path,params,body)
    denied=clinic.denied_hosts(guarded);locks=HostLocks()
    deadline=time.monotonic()+(minutes-3)*60
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    observations=[]
    with (out/"observations.jsonl").open("w",encoding="utf-8") as file:
        with ThreadPoolExecutor(max_workers=4) as pool:
            fs={pool.submit(capture,guarded,row,denied,deadline,locks):row for row in rows}
            for future in as_completed(fs):
                row=fs[future]
                try:ob=future.result()
                except Exception as exc:
                    ob={"facility":blind_meta(row),"capture_status":"capture_error","error_type":type(exc).__name__,"result":{},"pages":[]}
                observations.append(ob)
                file.write(json.dumps(ob,ensure_ascii=False)+"\n");file.flush()
    return prepare_packets(rows,observations,out)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",default="v15_holdout_report")
    p.add_argument("--minutes",type=int,default=40)
    p.add_argument("--prepare-only",action="store_true")
    a=p.parse_args();rows=load_cohort()
    if a.prepare_only:
        print(json.dumps({"frozen_facilities":len(rows),"prefectures":dict(Counter(x["prefecture"] for x in rows)),
                          "facility_types":dict(Counter(x["facility_type"] for x in rows)),"ai_calls":0},ensure_ascii=False))
        return
    if not 5<=a.minutes<=40:p.error("invalid time limit")
    if os.environ.get("V15_FREE_CONFIRMED")!="yes":p.error("confirm free allowance and disabled paid overage")
    discover.UA="MediscopePilot/1.5"
    run(discover.api,rows,a.output,a.minutes)
if __name__=="__main__":main()
