"""Portable verification experiment; same 17 development checks, no live crawling."""
import argparse
import copy
import json
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
import audit_state
import ai_section_prompt_v146 as base
import ai_job_prompt_v145 as prior
from structured_evidence_v13 import PHYS, EXCLUDED, OTHER, CLOSE, norm

PROMPT=Path("validation/muse_prompt_v0_4.md")
ARM="low2048"
EXPERIMENT="1.4.7"
OTHER_ROLE=re.compile(r"受付スタッフ|受付事務|医療事務|看護師|准看護師|薬剤師|歯科医師|研修医|専攻医|事務スタッフ|理学療法士|作業療法士|臨床検査技師")
HIRING=re.compile(r"募集|採用|求人|応募職種")
OLD_ASOF=re.compile(r"(20\d{2}|令和\s*\d+)\s*年(?:\s*\d{1,2}\s*月)?(?:\s*\d{1,2}\s*日)?\s*(?:現在|時点)")
OPEN_EXTRA=re.compile(r"募集中|募集(?:を)?(?:行って)?(?:います|おります|いたします|します)|応募可能|随時募集|随時受付")
COUNT=re.compile(r"^(?:募集人員|募集人数|採用人数)\s*[|｜:：]")
DETAIL=re.compile(r"^(業務内容|応募資格|勤務時間|勤務条件|勤務曜日|給与|報酬|処遇|年俸|応募方法|必要書類|選考方法)\s*[|｜:：]")
WORK_LABEL=re.compile(r"[■●・\s]*(?:勤務地|勤務先|勤務場所|就業場所|配属先|募集施設|配属予定先)[：:\s]*")
EMPLOY=re.compile(r"非常勤|準常勤|常勤|スポット|当直")

def restore_order(queue,observations):
    byid={r["cohort"]["facility_id"]:r for r in observations}
    if len(observations)!=60 or len(byid)!=60:raise ValueError("wrong frozen V1.3 cohort")
    out=[]
    for x in queue:
        old=x["evidence"];texts={e["text"] for e in old}
        candidates=[]
        for p in byid[x["facility_id"]]["structured_pages"]:
            if p["url"]!=x["url"]:continue
            for s in p["sections"]:
                if s["heading"]!=x["heading"]:continue
                lines=[u["text"] for u in s["units"]]
                if not lines or lines[0]!=s["heading"]:lines.insert(0,s["heading"])
                if texts<=set(lines):candidates.append((p,lines))
        if len(candidates)!=1:
            out.append(dict(x,source_order_verified=False,restored_section=False,restore_reason="ambiguous_or_missing_original_section"))
            continue
        p,lines=candidates[0]
        # Old IDs refer to the same literal strings. New occurrences receive new IDs.
        old_ids={e["text"]:e["id"] for e in old}
        next_id=max(int(e["id"][1:]) for e in old)+1
        seen=set();evidence=[]
        for line in lines:
            if not isinstance(line,str) or not line.strip():continue
            if line in old_ids and line not in seen:eid=old_ids[line]
            else:
                eid=f"E{next_id:03d}";next_id+=1
            seen.add(line);evidence.append({"id":eid,"text":line})
        assert set(e["id"] for e in old)<=set(e["id"] for e in evidence)
        out.append(dict(x,evidence=evidence,source_order_verified=True,restored_section=True,
                        source_incomplete=bool(x["source_incomplete"] or p.get("truncated")),
                        source_checked_at=p.get("checked_at"),restore_reason="unique_original_section"))
    return out

def old_asof(s,checked):
    for m in OLD_ASOF.finditer(norm(s)):
        y=m.group(1)
        year=2018+int(re.search(r"\d+",y).group()) if y.startswith("令和") else int(y)
        if year<checked.year:return True
    return False

def explicit_phys(s):
    return bool(PHYS.search(EXCLUDED.sub("",s)))

def repair(item,raw):
    """Only recover directly supported missing references/fields; keep raw answer separately."""
    repaired=copy.deepcopy(raw);changes=[]
    if not isinstance(repaired,dict) or not isinstance(repaired.get("jobs"),list):return repaired,changes
    evidence=item["evidence"];byid={e["id"]:e["text"] for e in evidence}
    def valid_ids(v):
        return isinstance(v,list) and all(isinstance(i,str) and i in byid for i in v) and len(set(v))==len(v)
    def change(j,key,value,reason):
        if j.get(key)!=value:
            j[key]=value;changes.append(reason)
    # An unambiguous other-role recruitment heading can supply missing classification evidence.
    if repaired.get("kind")=="non_target" and repaired.get("kind_ids")==[] and not repaired["jobs"]:
        h=item["heading"]
        ids=[e["id"] for e in evidence if e["text"]==h]
        if ids and OTHER_ROLE.search(h) and HIRING.search(h) and not any(explicit_phys(e["text"]) for e in evidence):
            change(repaired,"kind_ids",ids[:1],"explicit_other_role_heading")
    for j in repaired["jobs"]:
        if not isinstance(j,dict):continue
        roles=j.get("role_ids");statuses=j.get("status_ids");fields=j.get("field_ids")
        if not valid_ids(roles) or not roles or not valid_ids(statuses):continue
        local=list(dict.fromkeys(roles+statuses))
        st="\n".join(byid[i] for i in statuses)
        checked=date.fromisoformat(item["observation_date"])
        if j.get("status")=="open_wording" and old_asof(st,checked) and OPEN_EXTRA.search(norm(st)) and not CLOSE.search(norm(st)):
            change(j,"status","historical","explicit_prior_year_asof")
        # A role/status quote can also support an employment field; only one explicit form.
        if valid_ids(fields):
            forms={m.group() for i in local for m in EMPLOY.finditer(norm(byid[i]))}
            # Do not extract 常勤 from 非常勤, or infer regular employment from 常勤登用制度.
            if len(forms)==1:
                form=next(iter(forms))
                support=[i for i in local if form in byid[i] and explicit_phys(byid[i])
                         and not re.search(r"登用|常勤換算",byid[i])]
                if support and j.get("employment") in ("",None,form):
                    change(j,"employment",form,"explicit_employment_in_role_or_status")
                    change(j,"field_ids",list(dict.fromkeys(fields+support)),"reuse_employment_evidence")
            # Existing extracted fields can reuse literal role/status quotes.
            fields=j["field_ids"]
            for k in ("specialty","employment"):
                value=j.get(k)
                if isinstance(value,str) and value:
                    support=[i for i in local if value in byid[i] and not (k=="employment" and value=="常勤" and "非常勤" in byid[i])]
                    if support:change(j,"field_ids",list(dict.fromkeys(j["field_ids"]+support)),"reuse_literal_field_evidence")
        # If a single physician job cites only a recruitment headcount, preserve detailed
        # requirements instead of claiming current opening. Need two distinct labeled fields,
        # no competing other job roles, no explicit opening/closure in the supplied section.
        if j.get("status")=="open_wording" and len(repaired["jobs"])==1 and any(COUNT.search(byid[i]) for i in statuses):
            alltext="\n".join(byid.values())
            details=[(e["id"],DETAIL.search(e["text"])) for e in evidence]
            labels={m.group(1) for _,m in details if m}
            physician_heading=explicit_phys(item["heading"])
            competing=any(OTHER_ROLE.search(e["text"]) and HIRING.search(e["text"]) for e in evidence)
            if physician_heading and len(labels)>=2 and not competing and not OPEN_EXTRA.search(norm(alltext)) and not CLOSE.search(norm(alltext)):
                change(j,"status","requirements_only","headcount_is_not_open_wording")
                change(j,"status_ids",list(dict.fromkeys(statuses+[i for i,m in details if m])),"explicit_requirements_fields")
        # Restore a missing standalone workplace label only using confirmed original order.
        named=j.get("workplace");work=j.get("workplace_ids")
        if item.get("source_order_verified") and isinstance(named,str) and named and valid_ids(work):
            positions={e["id"]:i for i,e in enumerate(evidence)}
            additions=[]
            for eid in work:
                k=positions[eid]
                if k>0 and named in byid[eid] and WORK_LABEL.fullmatch(evidence[k-1]["text"]):
                    additions.append(evidence[k-1]["id"])
            if additions:change(j,"workplace_ids",list(dict.fromkeys(work+additions)),"restore_adjacent_workplace_label")
    return repaired,changes

def validate(item,raw):
    fixed,changes=repair(item,raw)
    r=base.validate(item,fixed)
    r["verification_repairs"]=changes
    r["source_order_verified"]=item.get("source_order_verified",False)
    if "section" in r and not item.get("source_order_verified"):
        for j in r["section"]["jobs"]:
            # Old excerpt order is not an adjacency proof; same-line label/name still valid.
            named=j.get("workplace")
            if named and j["attribution"]!="unknown":
                same_line=any(prior.WORK.search(e["quote"]) and named in e["quote"][prior.WORK.search(e["quote"]).end():] for e in j["workplace_evidence"])
                if not same_line:j["attribution"]="unknown";j["issues"].append("unverified_source_order")
    return r

def offline_replay(queue,baseline):
    old={(r["facility_id"],r["section_id"]):r for r in baseline["records"]}
    records=[]
    for item in queue:
        k=(item["facility_id"],item["section_id"]);previous=old[k]
        r=validate(item,previous["raw_answer"]) if "raw_answer" in previous else {"error":"no_saved_answer"}
        records.append(dict(r,facility_id=k[0],section_id=k[1]))
    scored=base.score(records)
    return {"development_checks":scored["counts"],"checks":scored["checks"],"records":records,
            "repairs":dict(Counter(c for r in records for c in r.get("verification_repairs",[]))),
            "api_calls":0,"independent_accuracy_verified":False,"published":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--baseline",default="baseline/v146_report")
    p.add_argument("--observations",default="saved/observations.jsonl")
    p.add_argument("--state",default="checkpoint/audit_state.json")
    p.add_argument("--output",default="v147_report")
    p.add_argument("--limit",type=int,default=17)
    p.add_argument("--prepare-only",action="store_true")
    p.add_argument("--override-local-token-budget",action="store_true")
    a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    baseline=Path(a.baseline)
    queue=json.loads((baseline/"queue.json").read_text())
    if len(queue)!=17 or len({(x["facility_id"],x["section_id"]) for x in queue})!=17:raise ValueError("wrong frozen check cohort")
    rows=[json.loads(x) for x in Path(a.observations).read_text().splitlines() if x.strip()]
    restored=restore_order(queue,rows)
    prompt=PROMPT.read_text(encoding="utf-8")
    (out/"queue.json").write_text(json.dumps(restored,ensure_ascii=False,indent=2))
    (out/"prompt.md").write_text(prompt,encoding="utf-8")
    replay=offline_replay(restored,json.loads((baseline/"results.json").read_text()))
    (out/"offline_replay.json").write_text(json.dumps(replay,ensure_ascii=False,indent=2))
    print(json.dumps({"sections":len(restored),"original_order_restored":sum(x["restored_section"] for x in restored),
                      "before_units":sum(len(x["evidence"]) for x in queue),"after_units":sum(len(x["evidence"]) for x in restored),
                      "offline_development_checks":replay["development_checks"],"offline_repairs":replay["repairs"]},ensure_ascii=False))
    if a.prepare_only:return
    if os.environ.get("GROQ_FREE_PLAN_CONFIRMED")!="yes" or os.environ.get("V147_FREE_CONFIRMED")!="yes":p.error("free plan confirmation required")
    key=os.environ.get("GROQ_API_KEY")
    if not key:p.error("missing API key")
    state=audit_state.load_state(a.state,required=True)
    r=base.run(restored,prompt,ARM,key,state,a.state,a.limit,a.override_local_token_budget,validator=validate,experiment=EXPERIMENT)
    (out/"results.json").write_text(json.dumps(r,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in r.items() if k not in ("records","checks")},ensure_ascii=False))
    if r["stop_reason"] and (r["stop_reason"].startswith("http_") or r["stop_reason"]=="provider_error"):raise SystemExit(2)
if __name__=="__main__":main()
