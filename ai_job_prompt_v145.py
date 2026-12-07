"""Frozen development comparison; no production data writes or new crawling."""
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
import groq_audit
import hospital_live_review as live
from structured_evidence_v13 import PHYS, EXCLUDED, CLOSE, POS, norm

IDS=("clinic:1322136900720","clinic:1322136200403","clinic:1322136900409",
     "clinic:1322136800114","clinic:1322136900344","clinic:1221230000046",
     "clinic:1121102074100","clinic:1421408875400","clinic:1322137616170",
     "hospital:1311130500550","hospital:1111101127000","hospital:1311137300002")
OBSERVATION="2026-12-06"
PROMPT_PATH=Path("validation/muse_prompt_v0_2.md")
STATUSES={"open_wording","conditional_open","requirements_only","closed","expired","historical","same_job_conflict","unknown"}
ATTR={"target_candidate","group_only","other_facility","unknown"}
KINDS={"jobs","non_target","context","unknown"}
OPEN=re.compile(r"募集中|募集(?:を行って)?(?:しています|しております|いたします|します)|随時募集|随時受付|応募可能|応募をお待ち")
COND=re.compile(r"採用者決定次第.{0,8}(?:締切|締め切)|(?:定員|採用者|採用予定人数).{0,12}(?:達し|決定).{0,12}(?:次第|まで)")
DEADLINE=re.compile(r"応募(?:期限|締切|締め切)|募集期間|応募締切日|必着")
HIST=re.compile(r"現在|時点|掲載日|更新日")
WORK=re.compile(r"勤務地|勤務先|勤務場所|就業場所|配属先|募集施設|配属予定先")
MAX_OUTPUT=2048
MAX_CALLS=20

def build_queue(old_queue,old_results):
    if len(old_queue)!=39 or len(old_results)!=39:raise ValueError("wrong frozen V1.4.3 cohort")
    q={x["facility_id"]:x for x in old_queue}; b={x["facility_id"]:x for x in old_results}
    if len(q)!=39 or set(q)!=set(b) or not set(IDS)<=set(q):raise ValueError("cohort mismatch")
    out=[]
    for fid in IDS:
        x=q[fid]
        if len({s["id"] for s in x["sections"]})!=len(x["sections"]):raise ValueError("duplicate sections")
        # Same excerpts and their exact order as baseline; no added evidence.
        # Do not provide prior AI answers, or Python role/status hints.
        item={"facility_id":fid,"facility_name":x["facility_name"],"observation_date":OBSERVATION,
              "source_incomplete":x["source_incomplete"],"sections":[{k:s[k] for k in ("id","url","heading","quotes")} for s in x["sections"]]}
        out.append({"item":item,"baseline":b[fid]["status"],"original_sections":len(x["sections"])})
    return out

def body(item,prompt):
    return {"model":groq_audit.MODEL,"messages":[{"role":"system","content":prompt},
             {"role":"user","content":json.dumps(item,ensure_ascii=False)}],
             "response_format":{"type":"json_object"},"temperature":0,"max_completion_tokens":MAX_OUTPUT,"reasoning_effort":"low"}

def refs(value,quotes,required=False):
    if not isinstance(value,list) or (required and not value) or len(value)>len(quotes):
        raise ValueError("bad_refs")
    if any(type(i) is not int or not 0<=i<len(quotes) for i in value) or len(set(value))!=len(value):
        raise ValueError("bad_refs")
    return [{"index":i,"quote":quotes[i]} for i in value]

def text_of(records):
    return "\n".join(x["quote"] for x in records)

def stated_dates(s):
    # Dates from explicit source strings only. Include Japanese Reiwa dates.
    s=norm(s)
    for m in re.finditer(r"(20\d{2})[年/.-](\d{1,2})[月/.-](\d{1,2})",s):
        try:yield date(*map(int,m.groups()))
        except ValueError:pass
    for m in re.finditer(r"令和\s*(\d+)[年/.-](\d{1,2})[月/.-](\d{1,2})",s):
        y,mo,d=map(int,m.groups())
        try:yield date(2018+y,mo,d)
        except ValueError:pass

def validate_job(item,section,j):
    if not isinstance(j,dict) or j.get("role")!="physician":raise ValueError("invalid_role")
    status=j.get("status");attr=j.get("attribution")
    if not isinstance(status,str) or status not in STATUSES or not isinstance(attr,str) or attr not in ATTR:
        raise ValueError("invalid_status_or_attribution")
    quotes=section["quotes"]
    role=refs(j.get("role_refs"),quotes,True)
    st=refs(j.get("status_refs"),quotes,True)
    wp=refs(j.get("workplace_refs"),quotes)
    fields=refs(j.get("field_refs"),quotes)
    if not PHYS.search(EXCLUDED.sub("",text_of(role))):raise ValueError("physician_evidence_missing")
    out={"role":"physician","role_evidence":role,"status":status,"status_evidence":st,"workplace_evidence":wp,
         "attribution":attr,"field_evidence":fields,"issues":[],"verified_vacancy":False}
    for k in ("specialty","employment","workplace"):
        v=j.get(k)
        supporting=wp if k=="workplace" else fields+role
        if v is not None and (not isinstance(v,str) or not 1<=len(v)<=250 or not any(v in r["quote"] for r in supporting)):
            out["issues"].append("unsupported_"+k);v=None
        out[k]=v
    st_text=norm(text_of(st))
    if status=="open_wording" and (not OPEN.search(st_text) or CLOSE.search(st_text)):
        out["status"]="unknown";out["issues"].append("open_wording_not_supported")
    if status=="conditional_open" and not COND.search(st_text):
        out["status"]="unknown";out["issues"].append("conditional_wording_not_supported")
    if status=="closed" and (not CLOSE.search(st_text) or COND.search(st_text)):
        out["status"]="unknown";out["issues"].append("closure_not_supported")
    if status=="expired" and (not DEADLINE.search(st_text) or not any(d<date.fromisoformat(item["observation_date"]) for d in stated_dates(st_text))):
        out["status"]="unknown";out["issues"].append("expired_deadline_not_supported")
    years=[int(x) for x in re.findall(r"20\d{2}",st_text)]+[2018+int(x) for x in re.findall(r"令和\s*(\d+)",st_text)]
    if status=="historical" and (not HIST.search(st_text) or not any(y<date.fromisoformat(item["observation_date"]).year for y in years)):
        out["status"]="unknown";out["issues"].append("historical_date_not_supported")
    # Explicit workplace label plus local name evidence, not an application contact.
    if attr in ("target_candidate","other_facility"):
        evidence=text_of(wp)
        label=WORK.search(evidence)
        named=out["workplace"]
        target=bool(named and live.name_match(item["facility_name"],named))
        if not label or not named or (attr=="target_candidate" and not target) or (attr=="other_facility" and target):
            out["attribution"]="unknown";out["issues"].append("workplace_not_supported")
    return out

def validate(item,raw):
    if not isinstance(raw,dict) or not isinstance(raw.get("sections"),list):return {"error":"invalid_schema","sections":[]}
    source={s["id"]:s for s in item["sections"]};seen=set();out=[]
    for a in raw["sections"]:
        if not isinstance(a,dict) or not isinstance(a.get("id"),str) or a["id"] not in source or a["id"] in seen:
            return {"error":"invalid_section_ids","sections":[]}
        sid=a["id"];seen.add(sid);s=source[sid]
        kind=a.get("kind");jobs=a.get("jobs")
        if not isinstance(kind,str) or kind not in KINDS or not isinstance(jobs,list) or (kind=="jobs")!=bool(jobs):
            out.append({"id":sid,"url":s["url"],"kind":"unknown","jobs":[],"issues":["invalid_kind"]});continue
        result={"id":sid,"url":s["url"],"kind":kind,"jobs":[],"issues":[]}
        try:result["kind_evidence"]=refs(a.get("kind_refs"),s["quotes"],kind!="unknown")
        except ValueError:
            result["issues"].append("invalid_kind_evidence")
            if kind!="jobs":result["kind"]="unknown"
        for j in jobs:
            try:result["jobs"].append(validate_job(item,s,j))
            except ValueError as e:result["issues"].append(str(e))
        if kind=="jobs" and not result["jobs"]:result["kind"]="unknown"
        out.append(result)
    if seen!=set(source):return {"error":"missing_sections","sections":out}
    return {"sections":out,"verified_vacancy":False,"source_incomplete":item["source_incomplete"]}

def summarize(record):
    sections=record.get("sections",[])
    jobs=[j for s in sections for j in s["jobs"]]
    return {"sections":len(sections),"jobs":len(jobs),"statuses":dict(Counter(j["status"] for j in jobs)),
            "attributions":dict(Counter(j["attribution"] for j in jobs)),
            "issues":sum(len(s["issues"]) for s in sections)+sum(len(j["issues"]) for j in jobs),
            "kind_counts":dict(Counter(s["kind"] for s in sections))}

def run(queue,prompt,key,state,path,limit,override=False,requester=groq_audit.request_once,sleeper=time.sleep,clock=time.time):
    if not 1<=limit<=MAX_CALLS:raise ValueError("invalid limit")
    audit_state.prune(state,clock())
    results=[];calls=0;used=0;stop=None;rate={}
    for entry in queue:
        item=entry["item"];request=body(item,prompt);fid=audit_state.fingerprint(item,request)
        if fid in state["entries"]:
            result=dict(state["entries"][fid]["result"],cache_hit=True)
        else:
            if calls>=limit:stop="call_cap";break
            charge=len(json.dumps(request,ensure_ascii=False).encode())+MAX_OUTPUT+512
            if not override and used+charge>80000:stop="run_budget_cap";break
            if calls:sleeper(65)
            if not audit_state.reserve(state,path,charge,clock(),enforce_token_budget=not override):
                stop="rolling_daily_budget";break
            used+=charge;calls+=1
            try:
                raw,remaining,tokens=requester(request,key)
                result=validate(item,raw)
            except HTTPError as e:
                diagnostic=groq_audit.safe_http_diagnostic(e)
                if e.code==400 and diagnostic["category"]=="json_generation_failed":
                    # A single unparseable model response must not discard the rest
                    # of the experiment. No automatic retry or fabricated answer.
                    result={"error":"json_generation_failed","diagnostic":diagnostic,"sections":[]}
                    results.append(dict(result,facility_id=item["facility_id"],baseline=entry["baseline"],summary=summarize(result)))
                    continue
                stop="http_"+str(e.code);result={"error":stop,"diagnostic":diagnostic,"sections":[]}
            except Exception:
                stop="provider_error";result={"error":stop,"sections":[]}
            if not stop:
                # Persist only well-formed complete responses. Retain usage even on failure.
                if not result.get("error"):
                    state["entries"][fid]={"time":clock(),"result":result}
                    audit_state.save_state(path,state)
                try:
                    if remaining is None or tokens is None:stop="rate_headers_missing"
                    else:
                        rate={"remaining_requests":int(remaining),"remaining_tokens":int(tokens)}
                        if min(rate.values())<0:stop="invalid_rate_headers"
                        elif rate["remaining_requests"]<=1:stop="provider_daily_requests_low"
                except (ValueError,TypeError):stop="invalid_rate_headers"
        results.append(dict(result,facility_id=item["facility_id"],baseline=entry["baseline"],summary=summarize(result)))
        if stop:break
    audit_state.save_state(path,state)
    return {"cohort_size":len(queue),"calls":calls,"estimated_budget_used":used,"stop_reason":stop,"provider_remaining":rate,
            "cache_hits":sum(bool(r.get("cache_hit")) for r in results),"complete_responses":sum(not r.get("error") for r in results),
            "response_errors":dict(Counter(r["error"] for r in results if r.get("error"))),
            "remaining_incomplete":len(queue)-sum(not r.get("error") for r in results),
            "results":results,"published":False,"independent_accuracy_verified":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--saved",default="baseline/v14_report")
    p.add_argument("--state",default="checkpoint/audit_state.json")
    p.add_argument("--limit",type=int,default=12)
    p.add_argument("--output",default="v145_report")
    p.add_argument("--prepare-only",action="store_true")
    p.add_argument("--override-local-token-budget",action="store_true")
    a=p.parse_args();saved=Path(a.saved);out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    queue=build_queue(json.loads((saved/"queue.json").read_text()),json.loads((saved/"results.json").read_text())["results"])
    prompt=PROMPT_PATH.read_text(encoding="utf-8")
    (out/"queue.json").write_text(json.dumps(queue,ensure_ascii=False,indent=2))
    (out/"prompt.md").write_text(prompt)
    print(json.dumps({"cohort":len(queue),"sections":sum(x["original_sections"] for x in queue),"source":"fixed_v143_same_excerpts"},ensure_ascii=False))
    if a.prepare_only:return
    if os.environ.get("GROQ_FREE_PLAN_CONFIRMED")!="yes" or os.environ.get("V145_FREE_CONFIRMED")!="yes":p.error("free plan confirmation required")
    key=os.environ.get("GROQ_API_KEY")
    if not key:p.error("missing API key")
    state=audit_state.load_state(a.state,required=True)
    result=run(queue,prompt,key,state,a.state,a.limit,a.override_local_token_budget)
    (out/"results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False))
    if result["stop_reason"] and (result["stop_reason"].startswith("http_") or result["stop_reason"]=="provider_error"):raise SystemExit(2)
if __name__=="__main__":main()
