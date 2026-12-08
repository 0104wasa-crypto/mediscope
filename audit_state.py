"""Resumable, content-addressed audit cache and honest evaluation."""
import json, hashlib, csv, os, time
from pathlib import Path
from collections import Counter

CACHE_VERSION="0.7.1"
TTL=7*86400
DAILY_BUDGET=160000
DAILY_CALLS=100

def fingerprint(item,body):
    # Include full evidence, facility, baseline and exact prompt/model settings.
    data={"version":CACHE_VERSION,"item":item,"body":body}
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def load_state(path,required=False):
    p=Path(path)
    if not p.exists():
        if required: raise FileNotFoundError("required checkpoint missing; refusing to reset quota")
        return {"version":CACHE_VERSION,"entries":{},"usage":[]}
    obj=json.loads(p.read_text(encoding="utf-8"))
    if obj.get("version")!=CACHE_VERSION or not isinstance(obj.get("entries"),dict) or not isinstance(obj.get("usage"),list):
        raise ValueError("invalid cache version or schema")
    for k,v in obj["entries"].items():
        if not isinstance(k,str) or len(k)!=64 or not isinstance(v,dict) or not isinstance(v.get("time"),(int,float)) or not isinstance(v.get("result"),dict):
            raise ValueError("invalid cache entry")
    for v in obj["usage"]:
        if not isinstance(v,dict) or not isinstance(v.get("time"),(int,float)) or not isinstance(v.get("charge"),int) or v["charge"]<=0:
            raise ValueError("invalid quota entry")
    return obj

def restore_state(directory,destination):
    """Accept precisely one known artifact layout. Never silently initialize."""
    root=Path(directory)
    candidates=[p for p in (root/"audit_state.json",root/"checkpoint"/"audit_state.json") if p.is_file()]
    if len(candidates)!=1:
        raise ValueError("missing or ambiguous checkpoint in downloaded artifact")
    state=load_state(candidates[0],required=True)
    save_state(destination,state)
    return state

def save_state(path,state):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding="utf-8")
    os.replace(tmp,p)

def prune(state,now):
    state["entries"]={k:v for k,v in state["entries"].items() if 0<=now-v["time"]<TTL}
    state["usage"]=[v for v in state["usage"] if 0<=now-v["time"]<86400]

def reserve(state,path,charge,now,*,enforce_token_budget=True,call_cap=DAILY_CALLS):
    # A bounded, explicit experimental override; all existing callers keep 100.
    if type(call_cap) is not int or not 1<=call_cap<=120: raise ValueError("invalid local call cap")
    prune(state,now)
    usage=state["usage"]
    if len(usage)>=call_cap or (enforce_token_budget and sum(v["charge"] for v in usage)+charge>DAILY_BUDGET): return False
    usage.append({"time":now,"charge":charge})
    save_state(path,state) # Before request, including failed requests.
    return True

def evidence_failure(item,raw):
    if not isinstance(raw,dict): return "invalid_schema"
    if raw.get("status") not in {"active","historical_or_closed","no","unknown"}: return "invalid_status"
    if raw.get("attribution") not in {"facility_confirmed","group_only","other_facility","unknown","not_applicable"}: return "invalid_attribution"
    pages=[p for p in item["pages"] if p["url"]==raw.get("url")]
    if not pages: return "url_not_in_input"
    q=raw.get("quote")
    if not isinstance(q,str) or not 5<=len(q)<=400: return "quote_missing_or_length"
    if not any(q in p["text"] for p in pages): return "quote_not_verbatim"
    return None

def metrics(labels,predictions):
    tp=fp=tn=fn=0
    for fid,y in labels.items():
        p=predictions[fid]=="active_candidate"
        if y and p: tp+=1
        elif y: fn+=1
        elif p: fp+=1
        else: tn+=1
    ratio=lambda n,d: n/d if d else None
    return dict(tp=tp,fp=fp,tn=tn,fn=fn,recall=ratio(tp,tp+fn),precision=ratio(tp,tp+fp),false_positive_rate=ratio(fp,fp+tn))

def compare(baseline,results,truth_path=None):
    before={r["facility_id"]:r["job_decision"] for r in baseline}
    if len(before)!=len(baseline): raise ValueError("duplicate baseline IDs")
    after=before.copy()
    for r in results:
        fid=r["facility_id"]
        if fid not in before or r["baseline_decision"]!=before[fid]: raise ValueError("audit cohort mismatch")
        after[fid]=r["experimental_decision"]
    report={"cohort_size":len(before),"audited_count":len({r["facility_id"] for r in results}),"before":dict(Counter(before.values())),"after":dict(Counter(after.values())),"transitions":dict(Counter(before[k]+" -> "+after[k] for k in before)),"evidence_failures":dict(Counter(r.get("evidence_failure") or r.get("reason") for r in results if r.get("evidence_failure") or r.get("reason"))),"accuracy_status":"truth_not_provided"}
    if truth_path:
        with open(truth_path,encoding="utf-8-sig",newline="") as f: rows=list(csv.DictReader(f))
        truth={r["facility_id"]:r for r in rows}
        if len(truth)!=len(rows) or set(truth)!=set(before):
            raise ValueError("truth IDs must exactly match baseline cohort")
        labels={}
        for k,r in truth.items():
            s=r["doctor_job_status"]; a=r["facility_attribution"]
            if s=="active" and a=="facility_confirmed": labels[k]=True
            elif s in {"no","historical_or_closed"}: labels[k]=False
        report.update(accuracy_status="computed_from_supplied_truth",known_labels=len(labels),excluded_labels=len(before)-len(labels),baseline_metrics=metrics(labels,before),hybrid_metrics=metrics(labels,after))
    return report
