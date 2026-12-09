"""V1.8.2 development-only, bounded discovery of ten V1.8.1 misses.
No AI, publication, or writes except existing deny-host safeguards.
"""
import argparse,json,os,re,time
from collections import Counter
from pathlib import Path
from urllib.parse import unquote,urlsplit
import clinic_discovery as clinic
import discover
import hospital_live_review as live
import pilot_v16 as v16
from pilot_v13 import FetcherV13
from pilot_v15 import blind_meta,write_json
from clinic_rollout import HostLocks
from structured_evidence_v13 import analyze,identity,norm,address_key,phones

TARGETS={
"hospital:1111101119000","clinic:1322139200039","hospital:1311135202240",
"clinic:1421427336500","hospital:1411406473100","hospital:1411401268500",
"clinic:1421423289800","hospital:1411401289800","hospital:1411422852100",
"clinic:1421429281500"}
# Previously denied: never attempt again in this experiment, even if registry changes.
SKIP={"hospital:1111101119000","hospital:1311135202240"}
# Exact observed links from V1.7, not independent reference URLs. Re-observe
# every edge on a fresh facility page before opening the destination.
APPROVED={
("clinic:1421423289800","https://m-kosugihifuka.com/","https://kosugihifuka-recruit.com/"),
("hospital:1411406473100","https://www.tk2-hospital.com/recruit/","https://yokohamamirai-hcs.com/yfhs-recruit/"),
("hospital:1411406473100","https://www.tk2-hospital.com/recruit/officework/","https://www.tmg.or.jp/recruit/"),
("clinic:1421429281500","https://eclinic-yokohama.jp/recruit/doctor/","https://eclinic-recruit.jp/our-works/doctors/"),
("hospital:1411401289800","https://syokashi-hp.or.jp/saiyou/","https://www.t-group-recruit.com/")}
IDENTITY_LINK=re.compile(r"^(?:当院への)?(?:アクセス(?:案内|マップ)?|交通案内|所在地|病院概要|施設概要|医院概要|クリニック概要|医院案内|クリニック案内|病院案内|当院について|お問い合わせ|access|contact|about)(?:はこちら)?$",re.I)
IDENTITY_PATH=re.compile(r"/(?:access|contact|outline|gaiyou|gaiyo|map|annai|about|clinic)(?:[/. _-]|$)",re.I)
NURSE_GATE=re.compile(r"(?:看護部(?:のご案内|サイト)?|看護師(?:採用|募集)?|看護職採用|看護師求人|nursing|nurse)(?:はこちら)?$",re.I)
NURSE_PATH=re.compile(r"/(?:kangoshi|kangobu|nurse|nursing)(?:[/._-]|$)",re.I)
BAD=re.compile(r"ログイン|会員登録|予約フォーム|応募フォーム|応募する|エントリーフォーム|個人情報入力|オンライン診療|問診|login|signup|privacy|application[-_/]?form",re.I)

def load_rows():
    doc=json.loads(Path("validation/v17_holdout_cohort.json").read_text(encoding="utf-8"))
    rows=[r for r in doc["facilities"] if r["facility_id"] in TARGETS]
    if len(rows)!=10 or {r["facility_id"] for r in rows}!=TARGETS:raise ValueError("development cohort mismatch")
    return rows

def scope_path(url,root):
    prefix=urlsplit(root).path.rstrip("/")
    path=urlsplit(url).path.rstrip("/")
    # A file-like master root is not a directory; use host scope for routing only.
    if "." in prefix.rsplit("/",1)[-1]:return True
    return not prefix or path==prefix or path.startswith(prefix+"/")

def links_for(page,base,master,external=False,approvals=(),fid=""):
    result={}
    for href,label in page.links:
        u=clinic.clean_link(base,href);label=norm(label)
        if not clinic.valid_link(u) or u==base or BAD.search(label) or clinic.NOT_HIRING.search(label):continue
        path=unquote(urlsplit(u).path)
        if re.search(r"\.pdf(?:$|[?#])",u,re.I):
            score=v16.priority(u,label,base)
            if score is None:continue
        elif live.host(u)!=live.host(base):
            if (fid,base,u) not in approvals:
                score=v16.priority(u,label,base)
                if score is None:continue
            else:score=65
        else:
            # Avoid consuming a hospital's budget on other branches of a shared
            # corporate domain. External reviewed roots are intentionally broader
            # and never prove the job's facility by themselves.
            if not external and not scope_path(u,master):continue
            score=v16.priority(u,label,base)
            if score==20:score=30
            if IDENTITY_LINK.fullmatch(label) or IDENTITY_PATH.search(path):
                score=max(score or 0,26 if not external else 12)
            if NURSE_GATE.fullmatch(label) or NURSE_PATH.search(path):
                score=max(score or 0,23 if not external else 4)
            if re.search(r"法人.*採用|グループ.*採用|採用サイト",label):score=max(score or 0,31)
            if score is None:continue
        item={"url":u,"link_label":label[:200],"from_url":base,"score":score}
        if u not in result or score>result[u]["score"]:result[u]=item
    return sorted(result.values(),key=lambda x:(-x["score"],x["url"]))

def skipped(row,reason):
    return {"facility":blind_meta(row),"capture_status":"not_retried","result":{"reason":reason,"manual_leads":[]},"pages":[],"roots":[]}

def capture(api,row,denied,deadline,locks):
    fid=row["facility_id"]
    if fid in SKIP:return skipped(row,"prior_denied_host_no_retry")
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
            if not ext:
                for x in candidates:
                    if v16.allowed_external(fid,url,x["url"],APPROVED):external.add((url,x["url"],x["link_label"]))
            if url not in seen_urls:
                pages.append(dict(url=url,checked_at=checked.isoformat(),root_url=root,root_provenance=provenance,
                    from_url=(link or {}).get("from_url"),link_label=(link or {}).get("link_label",""),
                    requested_url=(link or {}).get("url",root),external_source_edge=source_edge,
                    observed_links=candidates[:200],identity_context=list(dict.fromkeys(context))[:60],
                    recruitment_record_observed=bool(rec),units=page.structure.units,**st))
                seen_urls.add(url)
            return rec
        if time.monotonic()>=deadline:return {"reason":"time_budget","manual_leads":[]}
        with locks.get(root):
            result=clinic.process(api,{"facility_id":fid,"input_url":root,"facilities":root_fac},denied,deadline,
                fetcher=FetcherV13,facility_types=("clinic","hospital"),seed_urls=(),page_parser=parser,
                homepage_match=(lambda fac,p:True) if ext else (lambda fac,p:identity(f,p)["homepage_candidate"]),
                link_ranker=lambda p,u:links_for(p,u,f["website"],ext,APPROVED,fid),
                page_limit=8 if ext else 12,lead_limit=200)
        roots.append({"root_url":root,"provenance":provenance,"source_edge":source_edge,"result":result})
        return result
    base=visit(f["website"],"master")
    if base.get("status") not in ("blocked","error") and live.host(f["website"]) not in denied:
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

def run(api,out,minutes):
    def guarded(path,params=None,body=None):
        if body is not None and path!=live.DENIED:raise RuntimeError("non-safety write")
        return api(path,params,body)
    rows=load_rows();out=Path(out);out.mkdir(parents=True,exist_ok=True)
    denied=clinic.denied_hosts(guarded);locks=HostLocks();deadline=time.monotonic()+(minutes-3)*60
    observations=[]
    # Sequential targeted run limits load and avoids shared-host concurrency.
    with (out/"observations.jsonl").open("w",encoding="utf-8") as f:
        for row in rows:
            try:o=capture(guarded,row,denied,deadline,locks) if time.monotonic()<deadline else skipped(row,"time_budget")
            except Exception as exc:o=skipped(row,"capture_error:"+type(exc).__name__)
            observations.append(o);f.write(json.dumps(o,ensure_ascii=False)+"\n");f.flush()
    summary=v16.export(rows,observations,out)
    summary.update(experiment="1.8.2",development_only=True,prior_denied_not_retried=sum(o["result"].get("reason")=="prior_denied_host_no_retry" for o in observations),
                   old_evidence_not_merged=True,accuracy_verified=False)
    write_json(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",default="v182_report");p.add_argument("--minutes",type=int,default=30);a=p.parse_args()
    if os.environ.get("V182_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=35:p.error("confirm free allowance and time bounds")
    discover.UA="MediscopePilot/1.6" # preserve existing crawler identity and robots checks
    run(discover.api,a.output,a.minutes)
