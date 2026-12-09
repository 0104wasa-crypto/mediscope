"""V2.0 targeted capture-integrity experiment.
Existing robots, terms, host locks and deny safeguards. No automatic external
origins, AI calls, production publication or reference-label inputs.
"""
import argparse,json,os,re,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit,unquote
import clinic_discovery as clinic
import discover
import hospital_live_review as live
import pilot_v16 as v16
import pilot_v19 as v19
import pilot_v182 as v182
from pilot_v15 import blind_meta,write_json,packet_digest
from clinic_rollout import HostLocks
from structured_evidence_v13 import StructuredPage,analyze,identity,norm,address_key,phones

# Selected from capture defects only, before any reference labels are used.
RECAPTURE={"clinic:1221202266700","hospital:1211204943300","hospital:1211204942500",
"hospital:1211202436800","hospital:1211201357900","hospital:1211205415100","clinic:1325139901630"}
APPROVED=set()
SKIP=v182.SKIP
skipped=v182.skipped
RECRUIT_PATH=re.compile(r"/(?:recruit(?:ment)?|career(?:s)?|jobs?|saiyo(?:u)?|kyuujin|kyujin|employment)(?:[/._-]|$)",re.I)

class StructuredPageV20(StructuredPage):
    def __init__(self,html):
        super().__init__(html)
        self.fallback_mode="none"
        if self.structure.units:return
        # Legacy extraction is an independent parsing route, not proof of
        # visible body or of adjacency. Preserve only observed text.
        legacy=self.text
        lines=[line for line in legacy.splitlines() if line.strip()]
        self.fallback_mode="legacy_body_review_only"
        if not lines:
            lines=[line.strip() for part in self.all_parts for line in part.splitlines() if line.strip()]
            self.fallback_mode="whole_page_review_only"
        if not lines:
            self.fallback_mode="no_text"
            return
        # Same per-page limits as Structure; no invented heading/table or
        # joining distant fragments into a statement.
        for line in lines:
            if len(self.structure.units)>=12000:
                self.structure.truncated=True;break
            if len(line)>12000:self.structure.truncated=True
            self.structure.units.append({"kind":"fallback_text","text":line[:12000]})

class FetcherV20(live.Fetcher):
    page_factory=StructuredPageV20

def links_for(page,base,master,external=False,approvals=(),fid=""):
    result={x["url"]:x for x in v182.links_for(page,base,master,external,(),fid)}
    # Permit narrowly relevant same-host recruitment routes outside a
    # facility's path prefix ONLY when a page actually links to them.
    # The same host is never itself proof of a workplace.
    if external:return list(result.values())
    for href,label in page.links:
        u=clinic.clean_link(base,href);label=norm(label)
        if not clinic.valid_link(u) or u==base or not live.approved(u,master) or v182.scope_path(u,master):continue
        if v182.BAD.search(label) or clinic.NOT_HIRING.search(label):continue
        if not RECRUIT_PATH.search(unquote(urlsplit(u).path)) or not clinic.hiring_label(label):continue
        score=36 if re.search(r"医師|doctor|physician",label+" "+urlsplit(u).path,re.I) else 30
        # No other-clinic directory expansion, only recruitment routes.
        item={"url":u,"link_label":label[:200],"from_url":base,"score":score}
        if u not in result or score>result[u]["score"]:result[u]=item
    return sorted(result.values(),key=lambda x:(-x["score"],x["url"]))

def load_rows():
    rows=[r for r in v19.load_rows() if r["facility_id"] in RECAPTURE]
    if len(rows)!=len(RECAPTURE) or {r["facility_id"] for r in rows}!=RECAPTURE:raise ValueError("recapture cohort mismatch")
    return rows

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
                    recruitment_record_observed=bool(rec),units=page.structure.units,
                    fallback_mode=page.fallback_mode,scope_outside_master_path=not v182.scope_path(url,f['website']),**st))
                seen_urls.add(url)
            return rec
        if time.monotonic()>=deadline:return {"reason":"time_budget","manual_leads":[]}
        with locks.get(root):
            result=clinic.process(api,{"facility_id":fid,"input_url":root,"facilities":root_fac},denied,deadline,
                fetcher=FetcherV20,facility_types=("clinic","hospital"),seed_urls=(),page_parser=parser,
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


def make_packet(rows,observations):
    byid={o["facility"]["facility_id"]:o for o in observations}
    if len(byid)!=len(rows) or set(byid)!={r["facility_id"] for r in rows}:raise ValueError("recapture coverage")
    fs=[blind_meta(r) for r in rows];bs=[];man=[]
    for f in fs:
        o=byid[f["facility_id"]];pages={p["url"]:p for p in o["pages"]};local=v16.make_bundles(o)
        for b in local:
            p=pages[b["url"]];fallback=p["fallback_mode"]!="none";outside=p["scope_outside_master_path"]
            b["fallback_mode"]=p["fallback_mode"];b["scope_outside_master_path"]=outside
            if fallback:b["source_order_verified"]=False
            if fallback or outside:b["source_incomplete"]=True
        bs.extend(local);man.append({"facility_id":f["facility_id"],"bundle_count":len(local)})
    packet={"facilities":fs,"bundles":bs,"capture_manifest":man,"packet_digest":packet_digest(bs)}
    audited,manifest=v19.audit_facilities(packet,observations)
    bybundle={b["bundle_id"]:b for b in bs}
    for f in audited:
        pp={p["url"]:p for p in byid[f["facility"]["facility_id"]]["pages"]}
        for p in f["page_index"]:
            raw=pp[p["url"]];p.update(fallback_mode=raw["fallback_mode"],scope_outside_master_path=raw["scope_outside_master_path"])
        for s in f["sources"]:
            b=bybundle[s["bundle_id"]]
            s.update(fallback_mode=b["fallback_mode"],scope_outside_master_path=b["scope_outside_master_path"],
                source_order_verified=b["source_order_verified"])
    return packet,audited,manifest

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
    summary={"experiment":"2.0-capture-integrity","facilities":len(rows),"capture_counts":dict(Counter(o["capture_status"] for o in observations)),
      "pages":len(pages),"fallback_pages":dict(Counter(p["fallback_mode"] for p in pages)),
      "outside_master_path_pages":sum(p["scope_outside_master_path"] for p in pages),
      "empty_pages":sum(not p["units"] for p in pages),"audit_facilities":len(audited),"audit_sources":len(packet["bundles"]),"audit_batches":len(idx),
      "ai_calls":0,"published":False,"independent_accuracy_verified":False,"old_evidence_not_merged":True}
    write_json(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument("--output",default="v20_capture_report");p.add_argument("--minutes",type=int,default=20);a=p.parse_args()
    if os.environ.get("V20_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=25:p.error("confirm remaining free allowance")
    discover.UA="MediscopePilot/1.6"
    run(discover.api,load_rows(),a.output,a.minutes)
if __name__=="__main__":main()
