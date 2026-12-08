"""Experimental scope classification; never treats page identity as a confirmed workplace."""
import argparse, copy, json, re
from collections import Counter
from pathlib import Path
from muse_verify_v151 import target_names, compact, norm, JP_PHYS, EXCLUDE, JP_OPEN, JP_CLOSE, OPEN, WORK, address
from pilot_v15 import packet_digest,write_json

def verified_refs(b,rs):
    evidence=b["evidence"]
    if not isinstance(rs,list):raise ValueError("invalid refs")
    for r in rs:
        i=r.get("index")
        if type(i) is not int or not 0<=i<len(evidence) or r.get("quote")!=evidence[i]["text"]:raise ValueError("reference mismatch")
    return {r["index"] for r in rs}

def named_subject(b,j,roles,status):
    """Allow only a contiguous, explicitly named subject and physician recruitment phrase."""
    if j["status"]!="open_wording" or not roles or not status or not b.get("source_order_verified"):return []
    if j.get("workplace") or j.get("workplace_evidence"):return []
    idx=roles|status
    if max(idx)-min(idx)>2:return []
    ev=b["evidence"];end=max(idx)+1
    for start in range(max(0,end-3),min(idx)+1):
        window=ev[start:end]
        if any(type(u.get("source_index")) is not int for u in window):continue
        if not all(window[i+1]["source_index"]==window[i]["source_index"]+1 for i in range(len(window)-1)):continue
        if any(u.get("unit_kind")=="heading" for u in window[1:]):continue
        text=compact("".join(u["text"] for u in window))
        if re.search(JP_CLOSE,text) or re.search(r"関連施設|別施設|系列|グループ|法人全体|派遣|勤務地|勤務先|配属|紹介|募集終了|研修医|専攻医",text):continue
        for t in sorted(target_names(b["facility_name"]),key=len,reverse=True):
            # Subject must begin the statement, not be a substring of another name.
            m=re.fullmatch(re.escape(t)+r"(?:では|は|において)(.{1,200})",text)
            if not m:continue
            body=m[1]
            if not re.search(JP_PHYS,re.sub(EXCLUDE,"",body,flags=re.I)) or not re.search(JP_OPEN,body):continue
            # A new sentence or another facility name breaks the local hiring statement.
            if re.search(r"(?:病院|クリニック|診療所|医院)|[。！？].+\S",body):continue
            return [u["id"] for u in window]
    return []

def workplace_option(b,j,work):
    # A job-local workplace row may explicitly offer a choice of several named facilities.
    # Require literal target name in the labeled row and master address, never promote
    # a corporate name, contact-only address, or same-host assumption.
    if not work:return []
    names=target_names(b["facility_name"]);a=address(b.get("facility_address",""))
    if len(a)<10 or not re.search(r"\d",a):return []
    found=[]
    for i in sorted(work):
        ev=b["evidence"][i];t=norm(ev["text"])
        m=re.match(r"^\s*"+WORK+r"\s*[|｜:：]\s*(.+)$",t)
        if not m:continue
        value=compact(m[1])
        if not re.search(r"または|もしくは|いずれか|複数施設|[、／/]|病院.+病院|クリニック.+クリニック|診療所.+診療所",value):continue
        for name in names:
            # Both the full name and exact master address must be adjacent. Never match
            # a target name prefix inside a different branch name.
            pos=value.find(name)
            if pos<0:continue
            rest=value[pos+len(name):]
            rest=re.sub(r"^〒?\d{3}-\d{4}","",rest)
            if re.match(re.escape(a)+r"(?![\d-])",address(rest)):
                found.append(ev["id"]);break
    return found

def classify_scope(b,j):
    role=verified_refs(b,j["role_evidence"]);st=verified_refs(b,j["status_evidence"]);work=verified_refs(b,j["workplace_evidence"])
    if j["attribution"]=="other_facility":return "other_facility",[]
    if j["attribution"]=="target_candidate":return "job_local_target_candidate",[b["evidence"][i]["id"] for i in sorted(work)]
    if j["status"] not in OPEN:return "not_open",[]
    # Never use identity metadata to override explicit other/ambiguous job-local workplace.
    ids=workplace_option(b,j,work)
    if ids:return "target_option_candidate",ids
    ids=named_subject(b,j,role,st)
    if ids:return "named_recruiter_candidate",ids
    identity=b.get("scope_context",{}).get("identity",{}).get("body",{})
    if not work and identity.get("name") and (identity.get("phone") or identity.get("address")):
        return "page_identity_review",[]
    return "unresolved",[]

def annotate(packet,report):
    if packet_digest(packet["bundles"])!=packet["packet_digest"] or report["packet_digest"]!=packet["packet_digest"]:raise ValueError("packet mismatch")
    bundles={b["bundle_id"]:b for b in packet["bundles"]}
    if len(bundles)!=len(packet["bundles"]) or len(report["records"])!=len(bundles) or {r["bundle_id"] for r in report["records"]}!=set(bundles):raise ValueError("cohort mismatch")
    out=copy.deepcopy(report);counts=Counter()
    for rec in out["records"]:
        b=bundles[rec["bundle_id"]]
        for j in rec.get("section",{}).get("jobs",[]):
            scope,ids=classify_scope(b,j)
            j["v16_scope_status"]=scope;j["v16_scope_ids"]=ids;counts[scope]+=1
    for f in out["facilities"]:
        jobs=[j for rec in out["records"] if rec["facility_id"]==f["facility_id"] for j in rec.get("section",{}).get("jobs",[]) if j["status"] in OPEN]
        scopes={j["v16_scope_status"] for j in jobs}
        # Keep baseline predictions untouched for a fair comparison. The additional
        # candidates are separate review tiers, not new confirmed positives.
        f["v16_scope_tiers"]=sorted(scopes)
    out["v16_scope_counts"]=dict(counts);out["independent_accuracy_verified"]=False;out["published"]=False
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--packet",required=True);p.add_argument("--report",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    load=lambda f:json.loads(Path(f).read_text(encoding="utf-8-sig"))
    out=annotate(load(a.packet),load(a.report));write_json(a.out,out);print(json.dumps(out["v16_scope_counts"],ensure_ascii=False))
if __name__=="__main__":main()
