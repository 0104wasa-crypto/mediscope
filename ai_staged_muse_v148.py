"""V1.4.8: three separately prompted stages on frozen evidence; experimental only."""
import argparse
import json
import os
import time
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
import audit_state
import ai_section_prompt_v146 as base
import ai_portable_verify_v147 as portable
import groq_audit as groq
from validation.evaluate_v145 import CHECKS

PROMPT=Path("validation/muse_staged_prompt_v0_5.md")
STAGES=("extract","judge","audit")
VERSION="1.4.8"
MAX_CALLS=51
FACT_KEYS=("role_ids","recruitment_ids","date_ids","condition_ids","workplace_ids")
FACT_SCHEMA=base.obj({"kind":{"type":"string","enum":sorted(base.prior.KINDS)},
                       "kind_ids":base.REFS,"jobs":{"type":"array","items":base.obj({k:base.REFS for k in FACT_KEYS})}})

def prompts(text):
    """Build separate messages from the portable text; no provider-specific instructions."""
    common,a=text.split("## 工程1：事実抽出",1)
    extract,a=a.split("## 工程2：判定",1)
    judge,a=a.split("## 工程3：反証監査",1)
    audit,_=a.split("## Museアプリへの移植",1)
    return {"extract":common+"\n## 工程1：事実抽出\n"+extract,
            "judge":common+"\n## 工程2：判定\n"+judge,
            "audit":common+"\n## 工程2：判定基準・出力形式\n"+judge+"\n## 今回の実行工程3：反証監査\n"+audit}

def check_queue(queue):
    expected={(fid,sid) for fid,sid,*_ in CHECKS}
    observed={(x["facility_id"],x["section_id"]) for x in queue}
    if len(queue)!=17 or len(observed)!=17 or expected!=observed:
        raise ValueError("wrong frozen development cohort")
    for x in queue:
        evidence=x["evidence"]
        if not evidence or len({e["id"] for e in evidence})!=len(evidence):
            raise ValueError("missing or duplicate source IDs")
    return queue

def validate_facts(item,raw):
    if not isinstance(raw,dict) or not isinstance(raw.get("kind"),str) or raw["kind"] not in base.prior.KINDS or not isinstance(raw.get("jobs"),list):
        return {"error":"invalid_fact_schema"}
    if (raw["kind"]=="jobs")!=bool(raw["jobs"]):return {"error":"invalid_fact_kind"}
    source={e["id"]:i for i,e in enumerate(item["evidence"])}
    quotes=[e["text"] for e in item["evidence"]]
    try:
        base.indices(raw.get("kind_ids"),source,raw["kind"]!="unknown")
        for j in raw["jobs"]:
            if not isinstance(j,dict):raise ValueError("invalid_fact_job")
            for k in FACT_KEYS:
                inds=base.indices(j.get(k),source,k=="role_ids")
                if k=="role_ids" and not portable.explicit_phys("\n".join(quotes[i] for i in inds)):
                    raise ValueError("physician_role_not_supported")
    except ValueError as exc:
        return {"error":"fact_"+str(exc)}
    # These are cited fact groups, not a recruitment-status verdict.
    return {"facts":raw,"verified_vacancy":False}

def body(item,stage,prompt_set,previous):
    payload={"source":item}
    if stage in ("judge","audit"):
        payload["extracted_facts"]=previous["extract"]["raw_answer"]
    if stage=="audit":
        payload["draft_judgment"]=previous["judge"]["raw_answer"]
    # The evaluator's development labels and deterministic repairs never enter the AI prompt.
    schema=FACT_SCHEMA if stage=="extract" else base.SCHEMA
    return {"model":groq.MODEL,"messages":[{"role":"system","content":prompt_set[stage]},
             {"role":"user","content":json.dumps(payload,ensure_ascii=False)}],
            "temperature":0,"reasoning_effort":"low","max_completion_tokens":2048,
            "response_format":{"type":"json_schema","json_schema":{"name":"mediscope_"+stage,"strict":True,"schema":schema}}}

def validate_stage(item,stage,raw):
    if stage=="extract":return validate_facts(item,raw)
    # Same validators as earlier experiments: score both before and after V1.4.7 repairs.
    direct=base.validate(item,raw)
    repaired=portable.validate(item,raw)
    if repaired.get("error"):return {"error":repaired["error"],"direct":direct,"repaired":repaired}
    return {"direct":direct,"repaired":repaired}

def scores(records,stage,variant):
    result=[]
    for r in records:
        s=r["stages"].get(stage,{})
        value=s.get(variant,{})
        if "section" in value and not value.get("error"):
            result.append({"facility_id":r["facility_id"],"section_id":r["section_id"],"section":value["section"]})
    return base.score(result)

def report(queue,records,calls,hits,used,stop,rate):
    stage_counts={}
    for stage in STAGES:
        values=[r["stages"][stage] for r in records if stage in r["stages"]]
        stage_counts[stage]={"complete":sum(not v.get("error") for v in values),
                             "errors":dict(Counter(v["error"] for v in values if v.get("error")))}
    result_scores={k:scores(records,stage,variant) for k,stage,variant in
                   (("judge_direct","judge","direct"),("judge_repaired","judge","repaired"),
                    ("audit_direct","audit","direct"),("audit_repaired","audit","repaired"))}
    final_count=stage_counts["audit"]["complete"]
    jobs=[j for r in records for j in r["stages"].get("audit",{}).get("repaired",{}).get("section",{}).get("jobs",[])]
    return {"cohort_sections":len(queue),"calls":calls,"cache_hits":hits,"stage_counts":stage_counts,
            "complete_final_sections":final_count,"remaining_incomplete":len(queue)-final_count,
            "stop_reason":stop,"estimated_budget_used":used,"provider_remaining":rate,
            "development_checks":{k:v["counts"] for k,v in result_scores.items()},
            "final_candidate_records":len(jobs),"final_attributions":dict(Counter(j["attribution"] for j in jobs)),
            "records":records,"checks":{k:v["checks"] for k,v in result_scores.items()},
            "independent_accuracy_verified":False,"published":False}

def run(queue,prompt_set,key,state,path,limit,override=False,requester=groq.request_once,sleeper=time.sleep,clock=time.time,*,extend_local_call_cap=False):
    if not 1<=limit<=MAX_CALLS:raise ValueError("bad call limit")
    audit_state.prune(state,clock())
    records=[];calls=0;hits=0;used=0;stop=None;rate={}
    for item in queue:
        previous={}
        rec={"facility_id":item["facility_id"],"section_id":item["section_id"],"stages":previous}
        records.append(rec)
        for stage in STAGES:
            request=body(item,stage,prompt_set,previous)
            fid=audit_state.fingerprint({"experiment":VERSION,"stage":stage,"source":item},request)
            if fid in state["entries"]:
                previous[stage]=dict(state["entries"][fid]["result"],cache_hit=True)
                hits+=1
                continue
            if calls>=limit:stop="call_cap";break
            charge=len(json.dumps(request,ensure_ascii=False).encode())+2048+512
            if not override and used+charge>80000:stop="run_budget_cap";break
            if calls:sleeper(65)
            if not audit_state.reserve(state,path,charge,clock(),enforce_token_budget=not override,call_cap=120 if extend_local_call_cap else audit_state.DAILY_CALLS):
                stop="rolling_daily_budget";break
            calls+=1;used+=charge
            try:
                raw,remaining,tokens=requester(request,key)
            except HTTPError as exc:
                diag=groq.safe_http_diagnostic(exc)
                if exc.code==400 and diag["category"]=="json_generation_failed":
                    previous[stage]={"error":"json_generation_failed","diagnostic":diag}
                    break # only this section is incomplete, other sections continue
                stop="http_"+str(exc.code);previous[stage]={"error":stop,"diagnostic":diag};break
            except Exception:
                stop="provider_error";previous[stage]={"error":stop};break
            try:
                result=validate_stage(item,stage,raw)
            except (ValueError,TypeError,KeyError,AttributeError,IndexError):
                result={"error":"invalid_model_response"}
            # Retain the parsed model response privately. No provider errors/keys/request headers.
            result["raw_answer"]=raw
            previous[stage]=result
            if not result.get("error"):
                state["entries"][fid]={"time":clock(),"result":result}
                audit_state.save_state(path,state)
            try:
                if remaining is None or tokens is None:stop="rate_headers_missing"
                else:
                    rate={"remaining_requests":int(remaining),"remaining_tokens":int(tokens)}
                    if min(rate.values())<0:stop="invalid_rate_headers"
                    elif rate["remaining_requests"]<=1:stop="provider_daily_requests_low"
            except (TypeError,ValueError):stop="invalid_rate_headers"
            if stop or result.get("error"):break
        if stop:break
    audit_state.save_state(path,state)
    result=report(queue,records,calls,hits,used,stop,rate)
    result["local_rolling_call_cap"]=120 if extend_local_call_cap else audit_state.DAILY_CALLS
    result["local_rolling_calls_used"]=len(state["usage"])
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--baseline",default="baseline/v147_report")
    p.add_argument("--state",default="checkpoint/audit_state.json")
    p.add_argument("--output",default="v148_report")
    p.add_argument("--limit",type=int,default=51)
    p.add_argument("--prepare-only",action="store_true")
    p.add_argument("--override-local-token-budget",action="store_true")
    p.add_argument("--extend-local-call-cap",action="store_true",help="Explicitly allow up to 120 locally tracked calls in 24 hours; provider limits unchanged")
    a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    baseline=Path(a.baseline)
    queue=check_queue(json.loads((baseline/"queue.json").read_text()))
    original=json.loads((baseline/"results.json").read_text())
    if original.get("complete_responses")!=17:raise ValueError("incomplete V1.4.7 baseline")
    text=PROMPT.read_text(encoding="utf-8")
    prompt_set=prompts(text)
    (out/"queue.json").write_text(json.dumps(queue,ensure_ascii=False,indent=2))
    (out/"prompts.json").write_text(json.dumps(prompt_set,ensure_ascii=False,indent=2))
    (out/"baseline_checks.json").write_text(json.dumps(original["checks"],ensure_ascii=False,indent=2))
    print(json.dumps({"sections":len(queue),"source":"frozen_v147_same_evidence","stages":list(STAGES),
                      "max_new_calls":len(queue)*len(STAGES),"baseline_checks":original["development_checks"]},ensure_ascii=False))
    if a.prepare_only:return
    if os.environ.get("GROQ_FREE_PLAN_CONFIRMED")!="yes" or os.environ.get("V148_FREE_CONFIRMED")!="yes":p.error("free plan confirmation required")
    key=os.environ.get("GROQ_API_KEY")
    if not key:p.error("missing API key")
    state=audit_state.load_state(a.state,required=True)
    r=run(queue,prompt_set,key,state,a.state,a.limit,a.override_local_token_budget,extend_local_call_cap=a.extend_local_call_cap)
    (out/"results.json").write_text(json.dumps(r,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in r.items() if k not in ("records","checks")},ensure_ascii=False))
    if r["stop_reason"] and (r["stop_reason"].startswith("http_") or r["stop_reason"]=="provider_error"):raise SystemExit(2)
if __name__=="__main__":main()
