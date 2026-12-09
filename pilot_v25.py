"""V2.5 fresh 40-facility blind pilot. No new cross-origin authorizations.
Same capture safety limits and deny registry as V2.3. No paid AI, publication,
reference labels or production writes other than existing safety registry.
"""
import argparse,os,re,json,time,shutil
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from urllib.parse import urlsplit
import clinic_discovery as clinic
import discover
import hospital_live_review as live
import pilot_v17 as v17
import pilot_v19 as v19
import pilot_v182 as v182
import pilot_v23 as v23
from pilot_v15 import blind_meta,write_json
from clinic_rollout import HostLocks
from structured_evidence_v13 import analyze,identity,norm,address_key,phones
from pilot_v23 import FetcherV23,make_packet
from engine_v25.v24_detail import FORM

APPROVED=set();LABELS={};SKIP=v182.SKIP;skipped=v182.skipped
COHORT=Path("validation/v25_holdout_cohort.json")
STRATA={"recent_positive_candidate":2,"needs_review":1,"no_evidence_in_scope":1,"unknown_or_unavailable":1}
FORM_LABEL=re.compile(r"応募フォーム|応募する|エントリーフォーム|お問い合わせフォーム|問診フォーム|予約フォーム|個人情報入力|ログイン|会員登録",re.I)

def is_form(u,label=""):
    return bool(FORM.search(urlsplit(u).path) or FORM_LABEL.search(label) or re.search(r"(?:^|[&?])(?:action|mode)=(?:apply|entry|form|login)(?:&|$)",urlsplit(u).query,re.I))
def links_for(page,base,master,external=False,approvals=(),fid=""):
    return [x for x in v23.links_for(page,base,master,external,(),fid) if not is_form(x["url"],x["link_label"])]
def load_rows():
    d=json.loads(COHORT.read_text(encoding="utf-8"));rows=d["facilities"];ids={r["facility_id"] for r in rows};hosts={live.host(r["website"]) for r in rows}
    previous=[]
    for version in (17,19):
        previous.append(json.loads(Path(f"validation/v{version}_holdout_cohort.json").read_text(encoding="utf-8")))
    oldids={i for doc in previous for i in doc["excluded_prior_ids"]}|{r["facility_id"] for doc in previous for r in doc["facilities"]}
    oldhosts={live.host(r["website"]) for doc in previous for r in doc["facilities"]}
    if len(rows)!=40 or len(ids)!=40 or len(hosts)!=40 or "" in hosts or ids&oldids or hosts&oldhosts or not oldids<=set(d["excluded_prior_ids"]):raise ValueError("cohort overlap or size")
    if ids&{a[0] for a in v23.APPROVED}:raise ValueError("old corporate approval overlap")
    for pref in v17.PREFS:
        for kind in ("clinic","hospital"):
            if Counter(r["sampling_stratum"] for r in rows if r["prefecture"]==pref and r["facility_type"]==kind)!=STRATA:raise ValueError("stratum mismatch")
    return rows
def independent(rows,out):
    v17.independent(rows,out)
    f=Path(out)/"independent_instructions.txt";s=f.read_text(encoding="utf-8")
    f.write_text(s.replace("Ver.1.7","Ver.2.5").replace("100施設","40施設"),encoding="utf-8")
def capture(api,row,denied,deadline,locks):
    fid=row["facility_id"]
    if fid in SKIP:return skipped(row,"prior_denied_host_no_retry")
    if is_form(row["website"]):return skipped(row,"master_form_manual_only")
    if live.host(row["website"]) in denied:return skipped(row,"denied_host_no_retry")
    rows=api("facilities",{"select":"facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture","facility_id":"eq."+fid})
    if len(rows)!=1 or any(rows[0].get(k)!=row[k] for k in blind_meta(row)):return skipped(row,"master_changed")
    f=rows[0];pages=[];roots=[];external=set();seen_urls=set()
    def visit(root,provenance,source_edge=None):
        ext=provenance!="master"
        root_fac=dict(f,website=root,website_url_valid=True if ext else f["website_url_valid"])
        def parser(url,page,name,link,checked):
            rec=clinic.page_record(url,page,name,link,checked);st=analyze(page,f,checked)
            # Save corroborating literal fragments even if the exact legacy
            # address matcher fails; no new identity promotion.
            target_phone=re.sub(r"\D","",f.get("phone") or "")
            parts=[norm(t) for t in page.all_parts if norm(t)]
            context=[t for t in parts if live.name_match(f["name"],t) or (len(target_phone) in (10,11) and target_phone in phones(t)) or (len(address_key(f["address"]))>=10 and address_key(f["address"]) in address_key(t)) or re.search(r"〒|所在地|住所|アクセス|電話番号|TEL",t,re.I)]
            candidates=links_for(page,url,f["website"],ext,APPROVED,fid)
            # Only exact observed edges, no database seeds masquerading as links.
            if not ext and st['identity']['whole_page'].get('name'):
                for x in candidates:
                    if False:raise AssertionError("no approved external roots in this cohort")
            if url not in seen_urls:
                pages.append(dict(url=url,checked_at=checked.isoformat(),root_url=root,root_provenance=provenance,
                    from_url=(link or {}).get("from_url"),link_label=(link or {}).get("link_label",""),
                    requested_url=(link or {}).get("url",root),external_source_edge=source_edge,
                    observed_links=candidates[:200],identity_context=list(dict.fromkeys(context))[:60],
                    recruitment_record_observed=bool(rec),units=page.structure.units,
                    fallback_mode=page.fallback_mode,structure_integrity=page.structure_integrity,scope_outside_master_path=ext or not v182.scope_path(url,f['website']),**st))
                seen_urls.add(url)
            return rec
        if time.monotonic()>=deadline:return {"reason":"time_budget","manual_leads":[]}
        with locks.get(root):
            result=clinic.process(api,{"facility_id":fid,"input_url":root,"facilities":root_fac},denied,deadline,
                fetcher=FetcherV23,facility_types=("clinic","hospital"),seed_urls=(),page_parser=parser,
                homepage_match=(lambda fac,p:True) if ext else (lambda fac,p:identity(f,p)["homepage_candidate"]),
                link_ranker=lambda p,u:links_for(p,u,f["website"],ext,APPROVED,fid),
                page_limit=8 if ext else 12,lead_limit=200)
        roots.append({"root_url":root,"provenance":provenance,"source_edge":source_edge,"result":result})
        return result
    base=visit(f["website"],"master")
    if external and base.get("status") not in ("blocked","error") and base.get("official_status")=="verified_name_match" and live.host(f["website"]) not in denied:
        # Max two reviewed roots; never follow further external origins from group sites.
        used=set()
        for source,dest,label in sorted(external):
            h=live.host(dest)
            if h in used or h in denied:continue
            if len(used)>=2:break
            used.add(h);visit(dest,"reviewed_external_link",{"from_url":source,"url":dest,"link_label":label})
    manual=[];keys=set()
    for r in roots:
        for l in r["result"].get("manual_leads",[]):
            k=(l["url"],l["reason"])
            if k not in keys:keys.add(k);manual.append(l)
    return {"facility":blind_meta(row),"capture_status":"observed" if pages else "unavailable_or_no_parsed_page",
            "result":dict(base,manual_leads=manual),"pages":pages,"roots":roots}



def run(api,rows,out,minutes):
    def guarded(path,params=None,body=None):
        if body is not None and path!=live.DENIED:raise RuntimeError("non-safety write")
        return api(path,params,body)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    denied=clinic.denied_hosts(guarded);locks=HostLocks();deadline=time.monotonic()+(minutes-3)*60
    observations=[]
    with (out/"observations.jsonl").open("w",encoding="utf-8") as f:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures={pool.submit(capture,guarded,row,denied,deadline,locks):row for row in rows}
            for future in as_completed(futures):
                try:o=future.result()
                except Exception as e:o=skipped(futures[future],"capture_error:"+type(e).__name__)
                observations.append(o);f.write(json.dumps(o,ensure_ascii=False)+"\n");f.flush()
    packet,audited,manifest=make_packet(rows,observations)
    write_json(out/"muse_input.json",packet);write_json(out/"audit_manifest.json",manifest)
    idx=v19.packets(audited,out/"audit_batches")
    pages=[p for o in observations for p in o["pages"]]
    leads=[]
    for o in observations:
        for p in o["pages"]:
            for l in p.get("observed_links",[]):
                if live.host(l["url"])!=live.host(o["facility"]["website"]) and not is_form(l["url"],l["link_label"]):
                    leads.append({"facility_id":o["facility"]["facility_id"],"from_url":p["url"],"url":l["url"],"link_label":l["link_label"],"status":"manual_review_no_external_authorization"})
    write_json(out/"external_manual_leads.json",leads)
    summary={"experiment":"2.5-blind-pilot","facilities":len(rows),"capture_counts":dict(Counter(o["capture_status"] for o in observations)),
      "pages":len(pages),"fallback_pages":dict(Counter(p["fallback_mode"] for p in pages)),
      "structural_integrity_pages":sum(bool(p.get("structure_integrity")) for p in pages),
      "table_rows_with_id":sum(bool(u.get("table_id")) and u.get("structure_integrity") for p in pages for u in p["units"]),
      "empty_pages":sum(not p["units"] for p in pages),"review_only_form_redirect_pages":sum(is_form(p["url"]) for p in pages),
      "audit_facilities":len(audited),"audit_sources":len(packet["bundles"]),"audit_batches":len(idx),"external_manual_leads":len(leads),
      "reviewed_external_roots_attempted":sum(r["provenance"]=="reviewed_external_link" for o in observations for r in o.get("roots",[])),
      "ai_calls":0,"published":False,"independent_accuracy_verified":False}
    write_json(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False),flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("--output",default="v25_capture_report");p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=35);a=p.parse_args()
    rows=load_rows();independent(rows,Path("v25_independent"))
    if a.prepare_only:print(json.dumps({"frozen_facilities":len(rows),"ai_calls":0,"published":False}));return
    if os.environ.get("V25_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=35:p.error("confirm remaining free allowance")
    discover.UA="MediscopePilot/1.6";run(discover.api,rows,a.output,a.minutes)
    shutil.make_archive("v25-capture","zip",root_dir=a.output)
if __name__=="__main__":main()
