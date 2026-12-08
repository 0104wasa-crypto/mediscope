"""Frozen V1.7 evaluation; no reference access during prediction. All missing cases retained."""
import argparse,csv,json
from collections import Counter
from pathlib import Path
import muse_handoff_v15 as v15
import muse_verify_v151 as v151
import muse_scope_v16 as v16
import muse_scope_v161 as v161
from pilot_v15 import write_json
from pilot_v17 import load_cohort,write_csv

def read_csv(path):
    with Path(path).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def collect(packet_dir,answer_dir,out):
    packet_dir=Path(packet_dir);answer_dir=Path(answer_dir);out=Path(out)
    idx=json.loads((packet_dir/"packet_index.json").read_text(encoding="utf-8"));fac=[];records=[];missing=[]
    for item in idx:
        name=item["filename"];packet=v15.load_packet(packet_dir/name)
        if packet["packet_digest"]!=item["packet_digest"]:raise ValueError("index digest")
        answer=answer_dir/name
        if answer.exists():raw=v15.answers(answer,packet)
        else:raw={};missing.append(name)
        result=v15.verify(packet,raw)
        result=v151.improve(packet,{"packet_digest":packet["packet_digest"],"results":[{"bundle_id":k,"answer":a} for k,a in raw.items()]},result)
        result=v16.annotate(packet,result);result=v161.run(packet,result)
        fac.extend(result["facilities"]);records.extend(result["records"])
        write_json(out/"verified_batches"/name,result)
    ids={r["facility_id"] for r in load_cohort()}
    if len(fac)!=len(ids) or {f["facility_id"] for f in fac}!=ids or len({r["bundle_id"] for r in records})!=len(records):raise ValueError("holdout coverage")
    result={"facilities":fac,"records":records,"missing_answer_files":missing,"missing_judgments":sum(r.get("error")=="missing_judgment" for r in records),"published":False}
    write_json(out/"verified.json",result)
    # Stable audit IDs; do not count page copies as unique jobs.
    rows=[]
    for r in records:
        for n,j in enumerate(r.get("section",{}).get("jobs",[]),1):
            s=j.get("v161_scope",{})
            rows.append({"record_id":r["bundle_id"]+f":j{n}","facility_id":r["facility_id"],"url":r["url"],"status":s.get("status",j["status"]),"specialty":j.get("specialty"),"employment":j.get("employment"),"workplace":j.get("workplace"),"tier":s.get("tier"),"evidence":json.dumps({"role":j["role_evidence"],"status":j["status_evidence"],"fields":j["field_evidence"],"workplace":j["workplace_evidence"],"scope_ids":s.get("evidence_ids",[])},ensure_ascii=False)})
    write_csv(out/"predicted_job_records.csv",("record_id","facility_id","url","status","specialty","employment","workplace","tier","evidence"),rows)
    return result
def evaluate(report,rows):
    f={x["facility_id"]:x for x in report["facilities"]};r={x["facility_id"]:x for x in rows}
    if len(f)!=len(report["facilities"]) or len(r)!=len(rows) or set(f)!=set(r):raise ValueError("reference coverage")
    for row in rows:
        state=row["reference_status"]
        if state not in v15.REFERENCE_STATES:raise ValueError("reference label")
        if state!="unknown" and not all(row.get(k) for k in ("evidence_urls","reviewed_at","scope_notes")):raise ValueError("missing reference evidence")
        if state=="target_open_wording" and not all(row.get(k) for k in ("evidence_quotes","workplace_evidence")):raise ValueError("missing positive evidence")
    def direct(x):return bool(x["v161_direct_candidate"] or x["prediction"]=="target_open_candidate")
    def option(x):return direct(x) or x["v161_option_candidate"]
    def review(x):return option(x) or x["v161_page_review"]
    predicates={"strict":lambda x:x["prediction"]=="target_open_candidate","direct":direct,"direct_or_option":option,"including_page_review":review}
    metrics={};details=[]
    for fid,x in f.items():
        details.append({"facility_id":fid,"reference":r[fid]["reference_status"],"strict_prediction":x["prediction"],"unresolved":x["unresolved"],**{k:bool(pred(x)) for k,pred in predicates.items()}})
    for k in predicates:
        c=Counter()
        for row in details:
            state=row["reference"];p=row[k]
            if state=="unknown":c["reference_unknown"]+=1;c["candidate_unknown_reference"]+=int(p)
            else:c[("tp" if p else "fn") if state=="target_open_wording" else ("fp" if p else "tn")]+=1
        tp,fp,fn=(c[x] for x in ("tp","fp","fn"))
        metrics[k]={"counts":dict(c),"precision":tp/(tp+fp) if tp+fp else None,"recall":tp/(tp+fn) if tp+fn else None}
    return {"facility_count":len(f),"metrics":metrics,"strict_unresolved_rate":sum(x["prediction"]=="unresolved" for x in f.values())/len(f),"any_unresolved_rate":sum(bool(x["unresolved"]) for x in f.values())/len(f),"missing_judgments":report.get("missing_judgments"),"missing_answer_files":report.get("missing_answer_files"),"details":details,"reference_is_provisional":True,"representative":False,"published":False}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=["collect","evaluate"]);p.add_argument("--packets");p.add_argument("--answers");p.add_argument("--report");p.add_argument("--reference");p.add_argument("--out",required=True);a=p.parse_args()
    if a.command=="collect":collect(a.packets,a.answers,a.out)
    else:
        result=evaluate(json.loads(Path(a.report).read_text(encoding="utf-8")),read_csv(a.reference));write_json(a.out,result);print(json.dumps({k:v for k,v in result.items() if k!="details"},ensure_ascii=False))
