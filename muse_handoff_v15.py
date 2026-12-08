"""V1.5 API-free Muse packet preparation, evidence verification and blinded evaluation."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
import ai_section_prompt_v146 as base
import ai_portable_verify_v147 as portable
from ai_staged_muse_v148 import FACT_KEYS
from pilot_v15 import packet_digest,write_json

REFERENCE_STATES={"target_open_wording","no_target_open_wording_in_checked_scope","unknown"}
OPEN={"open_wording","conditional_open"}

def sanitize_facts(item,raw):
    """Facts are hints only. Recover valid references; do not block stage 2 or assert a negative."""
    byid={e["id"]:e["text"] for e in item["evidence"]}
    issues=[]
    if not isinstance(raw,dict):
        return {"kind":"unknown","kind_ids":[],"jobs":[]},["missing_or_invalid_facts"]
    def ids(value,label):
        if not isinstance(value,list):
            issues.append(label+":invalid_array");return []
        out=[]
        for v in value:
            if not isinstance(v,str) or v not in byid:
                issues.append(label+":invalid_reference");continue
            if v in out:
                issues.append(label+":duplicate_reference");continue
            out.append(v)
        return out
    kind=raw.get("kind")
    if not isinstance(kind,str) or kind not in base.prior.KINDS:
        kind="unknown";issues.append("invalid_kind")
    krefs=ids(raw.get("kind_ids"),"kind_ids")
    if kind!="unknown" and not krefs:
        issues.append("missing_kind_evidence");kind="unknown"
    jobs=raw.get("jobs")
    if not isinstance(jobs,list):
        jobs=[];issues.append("invalid_jobs")
    if (raw.get("kind")=="jobs")!=bool(jobs):issues.append("inconsistent_kind")
    groups=[]
    for j in jobs:
        if not isinstance(j,dict):
            issues.append("invalid_fact_job");continue
        group={k:ids(j.get(k),k) for k in FACT_KEYS}
        role="\n".join(byid[i] for i in group["role_ids"])
        if not role or not portable.explicit_phys(role):
            issues.append("unsupported_physician_group");continue
        groups.append(group)
    if groups and kind!="jobs":
        issues.append("role_kind_conflict");kind="unknown"
    if kind=="jobs" and not groups:
        kind="unknown";issues.append("no_supported_physician_group")
    return {"kind":kind,"kind_ids":krefs,"jobs":groups},issues

def load_packet(path):
    p=json.loads(Path(path).read_text(encoding="utf-8-sig"))
    bundles=p["bundles"];ids={b["bundle_id"] for b in bundles}
    if p.get("schema_version")!="1.5" or len(ids)!=len(bundles) or p.get("packet_digest")!=packet_digest(bundles):
        raise ValueError("packet identity/digest mismatch")
    for b in bundles:
        if not b["evidence"] or len({e["id"] for e in b["evidence"]})!=len(b["evidence"]):
            raise ValueError("invalid source identifiers")
    return p

def answers(path,packet):
    obj=json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if obj.get("packet_digest")!=packet["packet_digest"]:raise ValueError("answer belongs to different packet")
    source={b["bundle_id"] for b in packet["bundles"]}
    out={}
    for r in obj["results"]:
        bid=r["bundle_id"]
        if bid not in source or bid in out:raise ValueError("unknown or duplicate bundle ID")
        out[bid]=r.get("answer")
    return out

def prepare_judge(packet,facts):
    rows=[]
    for b in packet["bundles"]:
        hint,issues=sanitize_facts(b,facts.get(b["bundle_id"]))
        rows.append({"source":b,"facts_hint":hint,"fact_issues":issues})
    return {"schema_version":"1.5","packet_digest":packet["packet_digest"],"bundles":rows,
            "instruction":"Facts are fallible hints. Read all original evidence for every bundle; do not infer no jobs from extraction errors."}

def verify(packet,judgments):
    records=[]
    for b in packet["bundles"]:
        bid=b["bundle_id"];raw=judgments.get(bid)
        if raw is None:
            result={"error":"missing_judgment"}
        else:
            try:result=portable.validate(b,raw)
            except (ValueError,TypeError,KeyError,AttributeError,IndexError):
                result={"error":"invalid_judgment"}
        records.append(dict(result,bundle_id=bid,facility_id=b["facility_id"],url=b["url"],
                            source_incomplete=b["source_incomplete"]))
    manifest=packet.get("capture_manifest")
    if manifest is None:
        manifest=[packet["capture"]]
    byfac={}
    for r in records:byfac.setdefault(r["facility_id"],[]).append(r)
    facilities=[]
    for m in manifest:
        fid=m["facility_id"];rr=byfac.get(fid,[])
        jobs=[j for r in rr for j in r.get("section",{}).get("jobs",[])]
        candidates=[j for j in jobs if j["status"] in OPEN and j["attribution"]=="target_candidate"]
        unresolved=any(j["status"]=="unknown" or (j["status"] in OPEN and j["attribution"]!="target_candidate" and j["attribution"]!="other_facility") or j["issues"] for j in jobs)
        unresolved=bool(unresolved or not rr or any(r.get("error") or r["source_incomplete"] or
                        r.get("section",{}).get("kind")=="unknown" or r.get("section",{}).get("issues") for r in rr)
                        or m["manual_leads"] or m["truncated_pages"] or m["capture_status"]!="observed")
        prediction="target_open_candidate" if candidates else "unresolved" if unresolved else "no_target_open_candidate_in_processed_bundles"
        facilities.append({"facility_id":fid,"prediction":prediction,"bundle_count":len(rr),
                           "completed_bundles":sum(not r.get("error") for r in rr),"candidate_records":len(candidates),
                           "unresolved":unresolved,"verified_vacancy":False})
    return {"packet_digest":packet["packet_digest"],"records":records,"facilities":facilities,
            "summary":{"facility_count":len(facilities),"predictions":dict(Counter(f["prediction"] for f in facilities)),
                       "bundle_count":len(records),"complete_bundles":sum(not r.get("error") for r in records),
                       "independent_accuracy_verified":False,"published":False}}

def evaluate(report,rows):
    """Compare only against independently supplied facility-level reference; abstentions explicit."""
    predictions={f["facility_id"]:f["prediction"] for f in report["facilities"]}
    refs={r["facility_id"]:r for r in rows}
    if len(refs)!=len(rows) or set(refs)!=set(predictions):raise ValueError("reference cohort mismatch")
    counts=Counter();details=[]
    for fid,pred in predictions.items():
        r=refs[fid];status=r.get("reference_status")
        if status not in REFERENCE_STATES:raise ValueError("all reference statuses must be filled explicitly")
        if status!="unknown":
            if not r.get("evidence_urls") or not r.get("reviewed_at") or not r.get("scope_notes"):
                raise ValueError("known reference requires URLs, date and scope")
            if status=="target_open_wording" and (not r.get("evidence_quotes") or not r.get("workplace_evidence")):
                raise ValueError("positive reference requires opening and workplace evidence")
        p=pred=="target_open_candidate"
        if status=="unknown":counts["reference_unknown"]+=1;label="excluded_unknown_reference"
        elif status=="target_open_wording":
            label="tp" if p else "fn"
            counts[label]+=1
        else:
            label="fp" if p else "tn"
            counts[label]+=1
        if pred=="unresolved":counts["prediction_unresolved"]+=1
        details.append({"facility_id":fid,"reference":status,"prediction":pred,"metric_label":label})
    tp,fp,fn,tn=(counts[x] for x in ("tp","fp","fn","tn"))
    ratio=lambda x,y:x/y if y else None
    return {"counts":dict(counts),"precision_target_candidate":ratio(tp,tp+fp),"recall_target_candidate":ratio(tp,tp+fn),
            "prediction_unresolved_rate":ratio(counts["prediction_unresolved"],len(rows)),
            "known_reference_count":tp+fp+fn+tn,"details":details,
            "note":"Conditional on supplied independent reference and stratified 24-facility sample. FN includes abstention on positive references; TN is absence of a positive candidate, not proof of no vacancy. No employer-confirmed truth."}

def replay_old_extraction(queue,report):
    byid={(b["facility_id"],b["section_id"]):b for b in queue}
    details=[]
    for r in report["records"]:
        b=byid[(r["facility_id"],r["section_id"])]
        extract=r["stages"].get("extract",{})
        hint,issues=sanitize_facts(b,extract.get("raw_answer"))
        details.append({"facility_id":r["facility_id"],"section_id":r["section_id"],
                        "previous_error":extract.get("error"),"fact_issues":issues,"facts_hint":hint,
                        "eligible_for_stage2":bool(b["evidence"])})
    return {"sections":len(details),"previous_extraction_errors":sum(bool(d["previous_error"]) for d in details),
            "eligible_for_stage2":sum(d["eligible_for_stage2"] for d in details),
            "api_calls":0,"details":details,"accuracy_verified":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["prepare-judge","verify","evaluate","replay"])
    p.add_argument("--packet")
    p.add_argument("--answers")
    p.add_argument("--report")
    p.add_argument("--reference")
    p.add_argument("--out",required=True)
    a=p.parse_args()
    if a.command=="replay":
        q=json.loads(Path(a.packet).read_text(encoding="utf-8"))
        r=json.loads(Path(a.report).read_text(encoding="utf-8"))
        result=replay_old_extraction(q,r)
    elif a.command=="evaluate":
        r=json.loads(Path(a.report).read_text(encoding="utf-8"))
        with open(a.reference,encoding="utf-8-sig",newline="") as f:result=evaluate(r,list(csv.DictReader(f)))
    else:
        packet=load_packet(a.packet);raw=answers(a.answers,packet)
        result=prepare_judge(packet,raw) if a.command=="prepare-judge" else verify(packet,raw)
    write_json(a.out,result)
    print(json.dumps({k:v for k,v in result.items() if k not in ("details","records","facilities","bundles")},ensure_ascii=False))
if __name__=="__main__":main()
