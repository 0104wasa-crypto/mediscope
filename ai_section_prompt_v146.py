"""V1.4.6 development-only section-level experiment; no crawling or publication."""
import argparse
import json
import os
import re
import time
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
import audit_state
import groq_audit as groq
import ai_job_prompt_v145 as prior
from validation.evaluate_v145 import CHECKS, evaluate
from hospital_live_review import clean_name

ARMS={"low2048":("low",2048),"medium2048":("medium",2048),
      "medium4096":("medium",4096),"high4096":("high",4096)}
PROMPT=Path("validation/muse_prompt_v0_3.md")
MAX_CALLS=17
SCHEMA_VERSION="1.4.6"
def obj(props):
    return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}
STR={"type":"string"}
REFS={"type":"array","items":STR}
JOB=obj({"role_ids":REFS,"status":{"type":"string","enum":sorted(prior.STATUSES)},"status_ids":REFS,
         "specialty":STR,"employment":STR,"field_ids":REFS,"workplace":STR,"workplace_ids":REFS})
SCHEMA=obj({"kind":{"type":"string","enum":sorted(prior.KINDS)},"kind_ids":REFS,"jobs":{"type":"array","items":JOB}})

def build_queue(saved):
    byid={x["item"]["facility_id"]:x["item"] for x in saved}
    if len(saved)!=12 or set(byid)!=set(prior.IDS):raise ValueError("wrong frozen cohort")
    pairs=list(dict.fromkeys((f,s) for f,s,*_ in CHECKS))
    if len(pairs)!=17:raise ValueError("wrong check cohort")
    queue=[]
    for fid,sid in pairs:
        item=byid[fid];s=next(x for x in item["sections"] if x["id"]==sid)
        queue.append({"facility_id":fid,"facility_name":item["facility_name"],"observation_date":item["observation_date"],
                      "source_incomplete":item["source_incomplete"],"section_id":sid,"url":s["url"],
                      "heading":s["heading"],"evidence":[{"id":f"E{i+1:03d}","text":q} for i,q in enumerate(s["quotes"])]})
    return queue

def body(item,prompt,arm):
    effort,cap=ARMS[arm]
    return {"model":groq.MODEL,"messages":[{"role":"system","content":prompt},
            {"role":"user","content":json.dumps(item,ensure_ascii=False)}],"temperature":0,
            "reasoning_effort":effort,"max_completion_tokens":cap,
            "response_format":{"type":"json_schema","json_schema":{"name":"mediscope_section","strict":True,"schema":SCHEMA}}}

def indices(ids,source,required=False):
    if not isinstance(ids,list) or (required and not ids):raise ValueError("missing_refs")
    if any(not isinstance(i,str) or i not in source for i in ids):raise ValueError("bad_refs")
    if len(set(ids))!=len(ids):raise ValueError("duplicate_refs")
    return [source[i] for i in ids]

def target_names(name):
    parts=re.split(r"[\s　]+",name.strip())
    names={clean_name(name)}
    if len(parts)>1 and re.search(r"法人|大学|組合|機構",parts[0]):names.add(clean_name(parts[-1]))
    return {n for n in names if len(n)>=4}

def attribution(item,named,refs,quotes):
    # Only job-local workplace fields. Address-only / alias / branch ambiguities stay unknown.
    if not named or not refs:return "unknown"
    # Require a labeled row, or a standalone label immediately followed by its value.
    # A separate contact/overview quote cannot supply the workplace name.
    supported=False
    for i in refs:
        q=quotes[i]
        label=prior.WORK.search(q)
        if label and named in q[label.end():] and not re.search(r"応募先|問合せ|問い合わせ",q[label.end():q.index(named,label.end())]):
            supported=True
        elif re.fullmatch(r"[■●・\s]*(?:勤務地|勤務先|勤務場所|就業場所|配属先|募集施設|配属予定先)[：:\s]*",q) and i+1 in refs and named in quotes[i+1]:
            supported=True
    if not supported:return "unknown"
    n=clean_name(named);targets=target_names(item["facility_name"])
    if n in targets:return "target_candidate"
    # Explicit different named hospital/clinic; a candidate distinction, not verified legal identity.
    # Do not infer other facility from address, department, fuzzy abbreviation, or corporate name.
    if targets and re.fullmatch(r"[\w一-龯ぁ-んァ-ヶー・]{2,40}(?:病院|クリニック|診療所|医院)",named) and all(n not in t and t not in n for t in targets):
        return "other_facility"
    return "unknown"

def validate(item,raw):
    if not isinstance(raw,dict) or not isinstance(raw.get("kind"),str) or raw.get("kind") not in prior.KINDS or not isinstance(raw.get("jobs"),list):
        return {"error":"invalid_schema"}
    kind=raw["kind"];jobs=raw["jobs"]
    if (kind=="jobs")!=bool(jobs):return {"error":"invalid_kind"}
    q=[e["text"] for e in item["evidence"]];source={e["id"]:i for i,e in enumerate(item["evidence"])}
    sec={"id":item["section_id"],"url":item["url"],"heading":item["heading"],"quotes":q}
    result={"id":sec["id"],"url":sec["url"],"kind":kind,"jobs":[],"issues":[]}
    try:
        idx=indices(raw.get("kind_ids"),source,kind!="unknown")
        result["kind_evidence"]=prior.refs(idx,q)
    except ValueError as e:
        result["issues"].append(str(e))
        if kind!="jobs":result["kind"]="unknown"
    for j in jobs:
        if not isinstance(j,dict) or not isinstance(j.get("status"),str) or j.get("status") not in prior.STATUSES:
            result["issues"].append("invalid_job");continue
        try:
            roles=indices(j.get("role_ids"),source,True)
            status=indices(j.get("status_ids"),source,j["status"]!="unknown")
        except ValueError as e:
            result["issues"].append(str(e));continue
        issues=[]
        # Optional field errors must not discard a supported status.
        try:fields=indices(j.get("field_ids"),source)
        except ValueError as e:fields=[];issues.append("field_"+str(e))
        try:work=indices(j.get("workplace_ids"),source)
        except ValueError as e:work=[];issues.append("workplace_"+str(e))
        named=j.get("workplace") or None
        if not isinstance(named,(str,type(None))):named=None;issues.append("invalid_workplace")
        attr=attribution(item,named,work,q)
        old={"role":"physician","role_refs":roles,"status":j["status"],"status_refs":status or roles,
             "specialty":j.get("specialty") or None,"employment":j.get("employment") or None,
             "field_refs":fields,"workplace":named,"workplace_refs":work,"attribution":"unknown"}
        try:out=prior.validate_job(item,sec,old)
        except ValueError as e:result["issues"].append(str(e));continue
        out["attribution"]=attr if out["workplace"] else "unknown"
        out["attribution_is_candidate"]=True
        out["issues"].extend(issues)
        # A dated as-of claim cannot be promoted to current wording.
        st=prior.norm(prior.text_of(out["status_evidence"]))
        year=date.fromisoformat(item["observation_date"]).year
        years=[int(x) for x in re.findall(r"20\d{2}",st)]+[2018+int(x) for x in re.findall(r"令和\s*(\d+)",st)]
        if out["status"]=="open_wording" and prior.HIST.search(st) and any(y<year for y in years):
            out["status"]="unknown";out["issues"].append("old_as_of_wording")
        # Requirements need more than an unsupported heading; conflict needs both types of evidence.
        if out["status"]=="requirements_only" and not re.search(r"給与|報酬|年俸|処遇|業務内容|勤務時間|勤務条件|応募資格|募集人員|募集人数|応募方法|勤務曜日",st):
            out["status"]="unknown";out["issues"].append("requirements_not_supported")
        if out["status"]=="same_job_conflict" and not (prior.OPEN.search(st) and prior.CLOSE.search(st)):
            out["status"]="unknown";out["issues"].append("conflict_not_supported")
        result["jobs"].append(out)
    if kind=="jobs" and not result["jobs"]:result["kind"]="unknown"
    return {"section":result,"verified_vacancy":False}

def score(records):
    facilities={}
    for r in records:
        if r.get("error"):continue
        f=facilities.setdefault(r["facility_id"],{"facility_id":r["facility_id"],"sections":[]})
        f["sections"].append(r["section"])
    return evaluate({"results":list(facilities.values())})

def run(queue,prompt,arm,key,state,path,limit,override=False,requester=groq.request_once,sleeper=time.sleep,clock=time.time,*,body_builder=body,validator=validate,experiment=SCHEMA_VERSION):
    if arm not in ARMS or not 1<=limit<=MAX_CALLS:raise ValueError("bad experiment input")
    audit_state.prune(state,clock())
    records=[];calls=0;used=0;stop=None;rate={};cache_hits=0
    for item in queue:
        request=body_builder(item,prompt,arm)
        fid=audit_state.fingerprint(dict(item,experiment=experiment),request)
        if fid in state["entries"]:
            r=dict(state["entries"][fid]["result"],cache_hit=True);cache_hits+=1
        else:
            if calls>=limit:stop="call_cap";break
            charge=len(json.dumps(request,ensure_ascii=False).encode())+ARMS[arm][1]+512
            if not override and used+charge>80000:stop="run_budget_cap";break
            if calls:sleeper(65)
            if not audit_state.reserve(state,path,charge,clock(),enforce_token_budget=not override):
                stop="rolling_daily_budget";break
            calls+=1;used+=charge
            try:
                raw,remaining,tokens=requester(request,key)
                r=validator(item,raw)
                # Keep parsed model response for reproducibility in PRIVATE artifact only.
                # No raw HTTP error bodies, credentials or request headers.
                r["raw_answer"]=raw
            except HTTPError as e:
                diagnostic=groq.safe_http_diagnostic(e)
                if e.code==400 and diagnostic["category"]=="json_generation_failed":
                    records.append({"facility_id":item["facility_id"],"section_id":item["section_id"],
                                    "error":"json_generation_failed","diagnostic":diagnostic})
                    continue
                stop="http_"+str(e.code);r={"error":stop,"diagnostic":diagnostic}
            except Exception:
                stop="provider_error";r={"error":stop}
            if not stop:
                if not r.get("error"):
                    state["entries"][fid]={"time":clock(),"result":r}
                    audit_state.save_state(path,state)
                try:
                    if remaining is None or tokens is None:stop="rate_headers_missing"
                    else:
                        rate={"remaining_requests":int(remaining),"remaining_tokens":int(tokens)}
                        if min(rate.values())<0:stop="invalid_rate_headers"
                        elif rate["remaining_requests"]<=1:stop="provider_daily_requests_low"
                except (ValueError,TypeError):stop="invalid_rate_headers"
        records.append(dict(r,facility_id=item["facility_id"],section_id=item["section_id"]))
        if stop:break
    audit_state.save_state(path,state)
    scored=score(records)
    sections=[r["section"] for r in records if not r.get("error")]
    jobs=[j for s in sections for j in s["jobs"]]
    return {"arm":arm,"reasoning_effort":ARMS[arm][0],"max_completion_tokens":ARMS[arm][1],
            "cohort_sections":len(queue),"calls":calls,"cache_hits":cache_hits,"stop_reason":stop,
            "estimated_budget_used":used,"provider_remaining":rate,"complete_responses":len(sections),
            "remaining_incomplete":len(queue)-len(sections),"response_errors":dict(Counter(r["error"] for r in records if r.get("error"))),
            "development_checks":scored["counts"],"candidate_records":len(jobs),
            "attributions":dict(Counter(j["attribution"] for j in jobs)),
            "status_counts":dict(Counter(j["status"] for j in jobs)),
            "issues":dict(Counter(i for s in sections for i in s["issues"])+Counter(i for j in jobs for i in j["issues"])),
            "records":records,"checks":scored["checks"],"independent_accuracy_verified":False,"published":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--saved",default="baseline/v145_report/queue.json")
    p.add_argument("--state",default="checkpoint/audit_state.json")
    p.add_argument("--arm",choices=ARMS,default="low2048")
    p.add_argument("--limit",type=int,default=17)
    p.add_argument("--output",default="v146_report")
    p.add_argument("--prepare-only",action="store_true")
    p.add_argument("--override-local-token-budget",action="store_true")
    a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    queue=build_queue(json.loads(Path(a.saved).read_text()))
    prompt=PROMPT.read_text(encoding="utf-8")
    (out/"queue.json").write_text(json.dumps(queue,ensure_ascii=False,indent=2))
    (out/"prompt.md").write_text(prompt,encoding="utf-8")
    (out/"schema.json").write_text(json.dumps(SCHEMA,ensure_ascii=False,indent=2))
    print(json.dumps({"cohort":len(set(x["facility_id"] for x in queue)),"sections":len(queue),"source":"frozen_v145_same_excerpts","arm":a.arm},ensure_ascii=False))
    if a.prepare_only:return
    if os.environ.get("GROQ_FREE_PLAN_CONFIRMED")!="yes" or os.environ.get("V146_FREE_CONFIRMED")!="yes":p.error("free plan confirmation required")
    key=os.environ.get("GROQ_API_KEY")
    if not key:p.error("missing API key")
    state=audit_state.load_state(a.state,required=True)
    r=run(queue,prompt,a.arm,key,state,a.state,a.limit,a.override_local_token_budget)
    (out/"results.json").write_text(json.dumps(r,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in r.items() if k not in ("records","checks")},ensure_ascii=False))
    if r["stop_reason"] and (r["stop_reason"].startswith("http_") or r["stop_reason"]=="provider_error"):raise SystemExit(2)
if __name__=="__main__":main()
