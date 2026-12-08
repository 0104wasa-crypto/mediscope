"""V1.6 experiment: prioritize physician discovery and preserve all parsed body units."""
import argparse
import csv
import json
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote,urlsplit
from zoneinfo import ZoneInfo
import clinic_discovery as clinic
import discover
import hospital_live_review as live
from clinic_rollout import HostLocks
from pilot_v13 import FetcherV13
from pilot_v15 import load_cohort,blind_meta,write_json,packet_digest
from structured_evidence_v13 import analyze,identity,norm

MAX_PAGES=10
MAX_LEADS=160
MAX_BYTES=18000
OVERLAP=6
GROUP_LINKS=Path("validation/v16_reviewed_group_links.csv")
HIRING=re.compile(r"採用|求人|募集|recruit|career|jobs?|employment|saiyo[u]?|boshu[u]?|bosyu|kyujin|rec[_-]",re.I)
PHYS=re.compile(r"医師|ドクター|医員|産婦人科医|麻酔科医|内科医|外科医|doctor|physician|(?:^|[/_-])dr(?:[./_-]|$)",re.I)
SPECIALTY=re.compile(r"脳神経外科|消化器|循環器|透析|精神科|整形外科|救急科|麻酔科|皮膚科|nougeka|naika|geka",re.I)
OTHER=re.compile(r"研修医|専攻医|初期研修|看護|医師事務|医師補助|歯科医師|薬剤師|理学療法|作業療法|受付|介護|医療事務|nurse|kangobu|kangoshi|resident|rehabilitation|care_worker|pharmacist|assistant",re.I)
NAV=re.compile(r"^(?:前へ|次へ|戻る|[0-9]+|previous|next)$",re.I)
NOT_JOB=re.compile(r"医師紹介|医師一覧|医師の紹介|医師体験|患者募集|治験|セミナー|イベント|スタッフ紹介|医学生|doctor[-_]?profile",re.I)

def priority(url,label="",parent=""):
    path=norm(unquote(urlsplit(url).path));label=norm(label)
    full=label+" "+path
    hiring=bool(HIRING.search(full))
    parent_hiring=bool(HIRING.search(unquote(urlsplit(parent).path)))
    physician=bool(PHYS.search(OTHER.sub("",full)))
    if NOT_JOB.search(label) and not hiring:return None
    if NAV.fullmatch(label) or re.search(r"(?:pager|page|paged)=\d+",urlsplit(url).query):return None
    if not hiring and not (parent_hiring and physician):return None
    if clinic.NOT_HIRING.search(label):return None
    if physician and not NOT_JOB.search(label):return 40
    if hiring and SPECIALTY.search(full) and not OTHER.search(full):return 34
    if OTHER.search(full):return 2
    if hiring and clinic.hiring_label(label):return 20
    return 10

def link_candidates(page,base):
    links={}
    for href,label in page.links:
        url=clinic.clean_link(base,href)
        if not clinic.valid_link(url) or url==base:continue
        score=priority(url,label,base)
        if score is None:continue
        item={"url":url,"link_label":norm(label)[:200],"from_url":base,"score":score}
        if url not in links or score>links[url]["score"]:links[url]=item
    return sorted(links.values(),key=lambda x:(-x["score"],x["url"]))

def seed_rank(url):return priority(url) or 5

def reviewed_links(path=GROUP_LINKS):
    with Path(path).open(encoding="utf-8",newline="") as f:rows=list(csv.DictReader(f))
    return {(r["facility_id"],r["source_url"],r["recruitment_url"]) for r in rows}

def allowed_external(fid,source,dest,approvals):
    # A previously reviewed exact link must also be observed again on the current
    # facility site. This is fetch authorization, NOT workplace attribution.
    return (fid,source,dest) in approvals and clinic.valid_link(dest) and not re.search(r"\.pdf(?:$|[?#])",dest,re.I) and bool(live.host(source)) and live.host(source)!=live.host(dest)

def capture(api,row,denied,deadline,locks,approvals):
    fmeta=blind_meta(row);fid=row["facility_id"];pages=[];roots=[];external=[]
    rows=api("facilities",{"select":"facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture","facility_id":"eq."+fid})
    if len(rows)!=1 or any(rows[0].get(k)!=row[k] for k in ("facility_id","facility_type","website","name","address","prefecture")):
        return {"facility":fmeta,"capture_status":"master_changed","result":{},"pages":[],"roots":[]}
    f=rows[0];seeds=api("recruitment_links_v086",{"select":"url","facility_id":"eq."+fid,"order":"url","limit":30})
    def visit(root,provenance,seed_urls=()):
        # Only the experiment uses a separate copy of master website for a reviewed
        # external root. The real master data is preserved in every output.
        root_fac=dict(f,website=root,website_url_valid=True if provenance!="master" else f["website_url_valid"])
        def parser(url,page,name,link,checked):
            rec=clinic.page_record(url,page,name,link,checked)
            st=analyze(page,f,checked)
            # Scope context is not direct job evidence. Preserve exact text pieces,
            # do not promote a shared footer/contact address to a workplace.
            whole_parts=[norm(t) for t in page.all_parts if norm(t)]
            context=[t for t in whole_parts if live.name_match(f["name"],t) or (f.get("phone") and re.sub(r"\D","",f["phone"]) in re.sub(r"\D","",t))]
            pages.append(dict(url=url,checked_at=checked.isoformat(),root_url=root,root_provenance=provenance,
                              from_url=(link or {}).get("from_url"),link_label=(link or {}).get("link_label",""),
                              recruitment_record_observed=bool(rec),units=page.structure.units,
                              identity_context=context[:30],**st))
            if provenance=="master":
                for href,label in page.links:
                    dest=clinic.clean_link(url,href)
                    if allowed_external(fid,url,dest,approvals):external.append((url,dest,label))
            return rec
        with locks.get(root):
            if time.monotonic()>=deadline:return {"manual_leads":[],"reason":"time_budget"}
            result=clinic.process(api,{"facility_id":fid,"input_url":root,"facilities":root_fac},denied,deadline,
                fetcher=FetcherV13,facility_types=("clinic","hospital"),seed_urls=seed_urls,page_parser=parser,
                homepage_match=(lambda fac,p:identity(f,p)["homepage_candidate"]) if provenance=="master" else (lambda fac,p:True),
                link_ranker=link_candidates,page_limit=MAX_PAGES,lead_limit=MAX_LEADS,seed_ranker=seed_rank)
        roots.append({"root_url":root,"provenance":provenance,"result":result})
        return result
    base=visit(f["website"],"master",[s["url"] for s in seeds])
    if base.get("status") not in ("blocked","error") and external:
        # At most one additional reviewed origin; no expansion from group to other hosts.
        source,dest,label=sorted(set(tuple(x) for x in external),key=lambda x:(-seed_rank(x[1]),x[1]))[0]
        visit(dest,"reviewed_external_link")
    manual=[];seen=set()
    for rr in roots:
        for l in rr["result"].get("manual_leads",[]):
            k=(l["url"],l["reason"])
            if k not in seen:manual.append(l);seen.add(k)
    # An attempted external root is not necessarily accessible or attributable.
    return {"facility":fmeta,"capture_status":"observed" if pages else "unavailable_or_no_parsed_page",
            "result":dict(base,manual_leads=manual),"pages":pages,"roots":roots}

def windows(units,max_bytes=MAX_BYTES,overlap=OVERLAP):
    """Retain each exact body unit and its original index. No synthetic sentences."""
    if max_bytes<1 or overlap<0:raise ValueError("invalid window bounds")
    start=0
    while start<len(units):
        end=start;n=0
        while end<len(units):
            size=len(units[end]["text"].encode("utf-8"))
            if end>start and n+size>max_bytes:break
            n+=size;end+=1
        yield start,end
        if end==len(units):break
        start=max(start+1,end-overlap)

def make_bundles(ob):
    f=ob["facility"];out=[]
    for pi,p in enumerate(ob["pages"],1):
        units=p["units"]
        if not units:continue
        chunks=list(windows(units))
        for ci,(start,end) in enumerate(chunks,1):
            bid=f"{f['facility_id']}:p{pi}:w{ci}"
            heading=next((u["text"] for u in units[start:end] if u.get("kind")=="heading"),units[start]["text"])
            out.append({"bundle_id":bid,"facility_id":f["facility_id"],"facility_name":f["name"],"facility_address":f["address"],
                        "master_website":f["website"],"section_id":f"{pi}.{ci}","url":p["url"],"heading":heading,
                        "observation_date":datetime.fromisoformat(p["checked_at"]).astimezone(ZoneInfo("Asia/Tokyo")).date().isoformat(),
                        "checked_at":p["checked_at"],"source_order_verified":True,
                        "source_incomplete":bool(p.get("truncated") or len(chunks)>1 or ob["result"].get("manual_leads")),
                        "scope_context":{"root_url":p.get("root_url",f["website"]),"root_provenance":p.get("root_provenance","saved_v15"),
                            "identity":p.get("identity",{}),"identity_context":p.get("identity_context",[]),
                            "note":"Identity evidence is not workplace evidence. Only cite original body IDs for job fields."},
                        "evidence":[{"id":f"E{i+1:04d}","text":u["text"],"source_index":i,"unit_kind":u.get("kind","text")}
                                    for i,u in enumerate(units[start:end],start)]})
    return out

def export(rows,observations,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);byid={x["facility"]["facility_id"]:x for x in observations}
    if len(byid)!=len(observations) or not set(byid)<={r["facility_id"] for r in rows}:raise ValueError("cohort mismatch")
    bundles=[];manifest=[];fac=[]
    for r in rows:
        f=blind_meta(r);fid=f["facility_id"];fac.append(f)
        ob=byid.get(fid,{"facility":f,"capture_status":"not_processed","result":{},"pages":[]})
        bs=make_bundles(ob);bundles+=bs
        m={"facility_id":fid,"capture_status":ob["capture_status"],"page_count":len(ob["pages"]),"bundle_count":len(bs),
           "manual_leads":len(ob["result"].get("manual_leads",[])),"truncated_pages":sum(bool(p.get("truncated")) for p in ob["pages"]),
           "scope_note":"parsed HTML; PDF, omitted/blocked pages and incomplete scope remain manual"}
        manifest.append(m)
        write_json(out/"muse_packets"/(fid.replace(":","_")+".json"),
                   {"schema_version":"1.5","facility":f,"capture":m,"bundles":bs,"packet_digest":packet_digest(bs)})
    write_json(out/"muse_input.json",{"schema_version":"1.5","experiment":"1.6","facilities":fac,"capture_manifest":manifest,"bundles":bundles,"packet_digest":packet_digest(bundles)})
    from ai_staged_muse_v148 import PROMPT,prompts
    from shutil import copyfile
    ps=prompts(PROMPT.read_text(encoding="utf-8"))
    extra=Path("validation/muse_v16_fullpage_addendum.md").read_text(encoding="utf-8")
    for stage in ("extract","judge"):(out/("muse_"+stage+".txt")).write_text(ps[stage]+"\n"+extra,encoding="utf-8")
    copyfile(Path("validation/muse_handoff_v15.md"),out/"muse_handoff_v15.md")
    summary={"facilities":len(rows),"captured_records":len(observations),"pages":sum(m["page_count"] for m in manifest),
             "bundles":len(bundles),"facilities_with_bundles":sum(bool(m["bundle_count"]) for m in manifest),
             "manual_leads":sum(m["manual_leads"] for m in manifest),"truncated_pages":sum(m["truncated_pages"] for m in manifest),
             "reviewed_external_roots_attempted":sum(sum(r.get("provenance")=="reviewed_external_link" for r in o.get("roots",[])) for o in observations),
             "capture_counts":dict(Counter(m["capture_status"] for m in manifest)),"ai_calls":0,"published":False,"independent_accuracy_verified":False}
    write_json(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False),flush=True);return summary

def run(api,rows,out,minutes):
    def guarded(path,params=None,body=None):
        if body is not None and path!=live.DENIED:raise RuntimeError("non-safety write")
        return api(path,params,body)
    denied=clinic.denied_hosts(guarded);locks=HostLocks();approvals=reviewed_links()
    deadline=time.monotonic()+(minutes-3)*60;out=Path(out);out.mkdir(parents=True,exist_ok=True)
    observations=[]
    with (out/"observations.jsonl").open("w",encoding="utf-8") as file:
        with ThreadPoolExecutor(max_workers=4) as pool:
            fs={pool.submit(capture,guarded,row,denied,deadline,locks,approvals):row for row in rows}
            for future in as_completed(fs):
                try:o=future.result()
                except Exception as exc:o={"facility":blind_meta(fs[future]),"capture_status":"capture_error","error_type":type(exc).__name__,"result":{},"pages":[],"roots":[]}
                observations.append(o);file.write(json.dumps(o,ensure_ascii=False)+"\n");file.flush()
    return export(rows,observations,out)

def main():
    p=argparse.ArgumentParser();p.add_argument("--output",default="v16_report");p.add_argument("--minutes",type=int,default=40);p.add_argument("--replay")
    a=p.parse_args();rows=load_cohort()
    if a.replay:
        obs=[json.loads(s) for s in Path(a.replay).read_text(encoding="utf-8").splitlines()]
        if {x["facility"]["facility_id"] for x in obs}!={r["facility_id"] for r in rows}:raise ValueError("replay cohort mismatch")
        export(rows,obs,a.output);return
    if os.environ.get("V16_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=40:p.error("manual free allowance confirmation and valid time limit required")
    discover.UA="MediscopePilot/1.6"
    run(discover.api,rows,a.output,a.minutes)
if __name__=="__main__":main()
