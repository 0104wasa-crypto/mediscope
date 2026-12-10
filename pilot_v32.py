"""V3.2 generic navigation pilot. Known development facilities only; no publication."""
import argparse,json,os,re,shutil,time
from pathlib import Path
import pilot_v25 as v25
import pilot_v27 as v27
import clinic_discovery as clinic
import hospital_live_review as live
import pilot_v182 as v182
from pilot_v15 import blind_meta
from pilot_v29_external import IntegrityFetcher
from capture_integrity_v292 import diagnostics
from condition_rows_v293 import collect
from structured_evidence_v13 import analyze,identity,norm,address_key,phones
from external_policy_v31 import ROUTES,homepage_gate
from navigation_v32 import observed_links,traversal,select_route,can_navigate,candidates
SKIP=v25.SKIP;skipped=v25.skipped;APPROVED=set()

def is_form(u,label=""):
    return v25.is_form(u,label)

ALLOW_GENERIC=False

def links_for(page,base,master,root,external=False,fid=""):
    legacy=v25.links_for(page,base,root,False,(),fid)
    return observed_links(page,base,root,legacy,external)
def capture(api,row,denied,deadline,locks):
    fid=row["facility_id"]
    if fid in SKIP:return skipped(row,"prior_denied_host_no_retry")
    if is_form(row["website"]):return skipped(row,"master_form_manual_only")
    if live.host(row["website"]) in denied:return skipped(row,"denied_host_no_retry")
    rows=api("facilities",{"select":"facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture","facility_id":"eq."+fid})
    if len(rows)!=1 or any(rows[0].get(k)!=row[k] for k in blind_meta(row)):return skipped(row,"master_changed")
    f=rows[0];pages=[];roots=[];seen_urls=set()
    def visit(root,provenance,source_edge=None,master_result=None):
        ext=provenance!="master"
        navigation_authorized=ext and can_navigate(f,root,source_edge,pages,master_result,denied,ALLOW_GENERIC)
        if ext and not navigation_authorized:
            return {"status":"manual_review","reason":"external_route_not_authorized","manual_leads":[]}
        root_fac=dict(f,website=root,website_url_valid=True if ext else f["website_url_valid"])
        def parser(url,page,name,link,checked):
            rec=clinic.page_record(url,page,name,link,checked);st=analyze(page,f,checked)
            # Save corroborating literal fragments even if the exact legacy
            # address matcher fails; no new identity promotion.
            target_phone=re.sub(r"\D","",f.get("phone") or "")
            parts=[norm(t) for t in page.all_parts if norm(t)]
            context=[t for t in parts if live.name_match(f["name"],t) or (len(target_phone) in (10,11) and target_phone in phones(t)) or (len(address_key(f["address"]))>=10 and address_key(f["address"]) in address_key(t)) or re.search(r"〒|所在地|住所|アクセス|電話番号|TEL",t,re.I)]
            ranked=links_for(page,url,f["website"],root,ext,fid)
            if url not in seen_urls:
                pages.append(dict(url=url,checked_at=checked.isoformat(),root_url=root,root_provenance=provenance,
                    from_url=(link or {}).get("from_url"),link_label=(link or {}).get("link_label",""),
                    requested_url=(link or {}).get("url",root),external_source_edge=source_edge,
                    observed_links=ranked,identity_context=list(dict.fromkeys(context))[:60],
                    recruitment_record_observed=bool(rec),units=page.structure.units,
                    fallback_mode=page.fallback_mode,structure_integrity=page.structure_integrity,scope_outside_master_path=ext or not v182.scope_path(url,f['website']),**st))
                seen_urls.add(url)
            return rec
        if time.monotonic()>=deadline:return {"reason":"time_budget","manual_leads":[]}
        with locks.get(root):
            result=clinic.process(api,{"facility_id":fid,"input_url":root,"facilities":root_fac},denied,deadline,
                fetcher=IntegrityFetcher,facility_types=("clinic","hospital"),seed_urls=(),page_parser=parser,
                homepage_match=(lambda fac,p:homepage_gate(identity(f,p)["homepage_candidate"],ext,navigation_authorized)),
                link_ranker=lambda p,u:traversal(links_for(p,u,f["website"],root,ext,fid),root),
                page_limit=8 if ext else 12,lead_limit=200)
        if ext:
            result["navigation_authorized_only"]=True
            result["routing_result_status"]=result.get("status")
            if result.get("status") not in ("blocked","error","needs_official_url"):
                result["status"]="manual_review"
                result["official_status"]="unavailable" if result.get("reason")=="upstream_application_error" else "reviewed_route_navigation_only"
        roots.append({"root_url":root,"provenance":provenance,"source_edge":source_edge,"result":result})
        return result
    base=visit(f["website"],"master")
    edge,mode=select_route(f,pages,base,denied,ALLOW_GENERIC)
    triage=candidates(f,pages,base,denied)
    if edge is not None and time.monotonic()<deadline:
        visit(edge["url"],"reviewed_external_link",edge,base)
    manual=[];keys=set()
    for r in roots:
        for l in r["result"].get("manual_leads",[]):
            k=(l["url"],l["reason"])
            if k not in keys:keys.add(k);manual.append(l)
    return {"facility":blind_meta(row),"capture_status":"observed" if pages else "unavailable_or_no_parsed_page",
            "result":dict(base,manual_leads=manual),"pages":pages,"roots":roots,"reviewed_route_reobserved":edge is not None,"route_mode":mode,"route_triage":triage}



# Existing four review targets + 3 previously observed V3.0 facilities per
# prefecture, selected by deterministic ID hash without using job labels.
DEVELOPMENT_IDS={
"hospital:1311131000770","hospital:1311134600940","clinic:1321316021653",
"clinic:1421423749000","clinic:1421408891600","clinic:1421431000550",
"hospital:1111103552800","clinic:1121123561600","clinic:1121102584000",
"clinic:1221205474700","hospital:1211200007800","clinic:1221205456900"}
def load_rows():
    cohort=json.loads(Path("validation/v30_holdout_cohort.json").read_text(encoding="utf-8"))["facilities"]
    ids={x[0] for x in ROUTES}|DEVELOPMENT_IDS
    rows=[r for r in cohort if r["facility_id"] in ids]
    if len(rows)!=16 or len(ids)!=16 or len({live.host(r["website"]) for r in rows})!=16:raise ValueError("development cohort mismatch")
    return rows

def main():
    global ALLOW_GENERIC
    p=argparse.ArgumentParser();p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=25);p.add_argument("--generic-navigation",action="store_true");a=p.parse_args()
    rows=load_rows()
    if a.prepare_only:print(json.dumps({"development_facilities":len(rows),"live_requests":0,"published":False}));return
    if os.environ.get("V32_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=25:p.error("confirm remaining free allowance")
    ALLOW_GENERIC=a.generic_navigation
    v27.install();v25.capture=capture;v25.discover.UA="MediscopePilot/1.6";out=Path("v32_navigation_report")
    v25.run(v25.discover.api,rows,out,a.minutes)
    obs=[json.loads(line) for line in (out/"observations.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(obs)!=len(rows) or {o["facility"]["facility_id"] for o in obs}!={r["facility_id"] for r in rows}:raise ValueError("coverage mismatch")
    sp=out/"summary.json";s=json.loads(sp.read_text(encoding="utf-8"));s.update(experiment="3.2-generic-navigation-development",generic_navigation_opt_in=ALLOW_GENERIC,independent_accuracy_verified=False);sp.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
    records=[]
    for o in obs:
        fid=o["facility"]["facility_id"];roots=[r for r in o.get("roots",[]) if r["provenance"]=="reviewed_external_link"];pages=[p for p in o["pages"] if p.get("root_provenance")=="reviewed_external_link"]
        records.append({"facility_id":fid,"route_mode":o.get("route_mode"),"fresh_edge":bool(o.get("reviewed_route_reobserved")),"route_triage":o.get("route_triage",[]),"external_root_results":roots,"external_pages":[{"url":p["url"],"from_url":p.get("from_url"),"link_label":p.get("link_label"),"checked_at":p["checked_at"],"identity":p.get("identity"),"recruitment_record_observed":p.get("recruitment_record_observed")} for p in pages],"integrity":diagnostics(o),"absence_proven":False})
    (out/"route_diagnostics.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"condition_candidates_before_muse.json").write_text(json.dumps(collect(obs),ensure_ascii=False,indent=2),encoding="utf-8")
    shutil.make_archive("v32-capture","zip",root_dir=out)
if __name__=="__main__":main()
