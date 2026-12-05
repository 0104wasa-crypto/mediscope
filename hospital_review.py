"""V0.8.2: conservative review of saved official-page evidence, never a live vacancy verification."""
import argparse,csv,hashlib,json,re,time,unicodedata
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
import discover
from hospital_rollout import safe_cell

VERSION="0.8.2"
TABLE="hospital_review_v082"
TOTAL=1521
ROLE=r"(?:常勤|非常勤|スポット|健診|当直|内科|外科|中途|専任|専従)?(?:の)?\s*(?:医師|診察医|読影医)"
ANCHOR=re.compile(ROLE+r"(?:[（(][^）)\n]{1,35}[）)])?\s*(?:を|の)?\s*(?:募集(?:中|してい(?:ます|る)|しております|します|いたします|要項)?|採用(?:情報|募集)?|求人(?:情報)?)|(?:募集職種|募集対象|募集人員)\s*[:：| ]+\s*"+ROLE)
HEADING=re.compile(r"^(?:(?:常勤|非常勤|スポット|健診|当直|内科|外科|中途|専任|専従|消化器内科|人工透析)[・ /　]*){0,3}医師(?:[（(][^）)]{1,35}[）)])?(?:募集|採用|求人|募集要項)?$")
POSITIVE=re.compile(r"(?:募集中|募集しています|募集しております|募集します|募集いたします|随時募集|随時受付|募集を行って(?:い|おり)ます)")
CLOSE=re.compile(r"充足|定員に達|募集(?:を|は)?(?:終了|停止|休止|締め切|締切)|募集(?:は)?(?:なし|ありません|していません|しておりません)|(?:応募|募集|求人)受付終了")
OTHER=re.compile(r"歯科医師|研修医|初期研修|専攻医|医師事務|医師補助|看護師|看護助手|薬剤師|介護職|医療事務|事務職|理学療法士|作業療法士|臨床検査技師|放射線技師")
PROFILE=re.compile(r"医師紹介|医師一覧|医師の紹介|診療を行|診療して|在籍|勤務しています|で対応|診察の介助|医師の指示|診療時間|外来担当|休診")
AGENCY=re.compile(r"(?:人材紹介(?:会社|業者|事業者)?|紹介会社|紹介業者|職業紹介(?:事業者)?|エージェント).{0,65}(?:お断り|ご遠慮|受け付けておりません|受け付けません|利用しません|禁止)")
FIELDS={
 "employment":r"雇用形態|勤務形態|募集形態|募集職種|募集対象",
 "specialty":r"募集科目|募集診療科|診療科目|診療科",
 "weekday":r"勤務曜日|募集曜日|勤務日(?:数)?|募集日",
 "hours":r"勤務時間|就業時間|勤務帯|時間帯",
 "pay":r"給与|報酬|日給|時給|年俸|年収|賃金",
}
FIELD_RX=re.compile(r"^(?P<label>"+ "|".join(x for x in FIELDS.values())+r")\s*(?:[:：|]\s*|\s+|$)(?P<value>.*)$")
TYPES=re.compile(r"非常勤|常勤|スポット")
SPECIALTIES=re.compile(r"人工透析|血液透析|消化器内科|消化器外科|内視鏡|一般内科|総合診療|循環器内科|呼吸器内科|腎臓内科|糖尿病内科|神経内科|脳神経内科|整形外科|脳神経外科|救急科|麻酔科|皮膚科|眼科|耳鼻咽喉科|泌尿器科|精神科|小児科|産婦人科|放射線科|リハビリテーション科|内科|外科")
DAYS=re.compile(r"([月火水木金土日])(?:曜(?:日)?|(?=[・、,／/]))")
HOURS=re.compile(r"日勤|午前|午後|夜間|当直|半日|終日|[0-2]?\d[:：][0-5]\d\s*[～〜~－-]\s*[0-2]?\d[:：][0-5]\d")
PAY=re.compile(r"(?:年収|年俸|月給|日給|時給|報酬|給与)\s*[:：]?\s*(?:約)?[\d,.，]+(?:万|千)?円(?:\s*[～〜~－-]\s*[\d,.，]+(?:万|千)?円?)?")
def unique(xs): return list(dict.fromkeys(xs))
def source_lines(value):
    # Saved context sometimes contains literal escaped line breaks.
    return [x.strip(" \t|") for x in (value or "").replace("\\n","\n").splitlines() if x.strip(" \t|")]
def norm(s): return unicodedata.normalize("NFKC",s).strip()
def anchor(line):
    s=norm(line)
    return bool(not OTHER.search(s) and not PROFILE.search(s) and (ANCHOR.search(s) or HEADING.fullmatch(s)))
def past(line,year):
    return any(int(y)<year-1 for y in re.findall(r"(?<!\d)(20\d{2})(?=年度|年|[/-]\d{1,2}[/-])",norm(line)))
def fields(block):
    out={k:[] for k in FIELDS}
    def add(k,value,quote):
        if value and len(value)<=240 and not OTHER.search(value) and not PROFILE.search(value):
            item={"value":value,"quote":quote}
            if item not in out[k]: out[k].append(item)
    for i,line in enumerate(block):
        s=norm(line)
        if i==0:
            for value in unique(TYPES.findall(s)): add("employment",value,line)
        m=FIELD_RX.match(s)
        if m:
            key=next(k for k,rx in FIELDS.items() if re.fullmatch(rx,m["label"]))
            value=m["value"].strip(" |:")
            quote=line
            if not value and i+1<len(block) and not FIELD_RX.match(norm(block[i+1])) and not anchor(block[i+1]):
                value=block[i+1]; quote=line+"\n"+block[i+1]
            add(key,value,quote)
        # Inline pay is acceptable only where the unit is explicitly named.
        for value in PAY.findall(s): add("pay",value,line)
    return out
def review_page(url,lines,year,scope,previous_closure=False):
    blocks=[]; explicit_closed=[]; explicit_old=[]; agency=[]
    for i,line in enumerate(lines):
        if AGENCY.search(norm(line)): agency.append(line)
        if not anchor(line): continue
        block=[line]
        for nxt in lines[i+1:i+9]:
            if anchor(nxt) or OTHER.search(norm(nxt)) or PROFILE.search(norm(nxt)): break
            block.append(nxt)
        txt="\n".join(block)
        if CLOSE.search(norm(txt)):
            explicit_closed.append(next(x for x in block if CLOSE.search(norm(x))))
            continue
        if past(txt,year):
            explicit_old.append(next(x for x in block if past(x,year)))
            continue
        f=fields(block)
        positive=next((x for x in block if POSITIVE.search(norm(x))),None)
        # A bare heading is never enough. Explicit current wording or a physician
        # section with at least two different labelled condition fields is required.
        labels=sum(bool(v) for k,v in f.items() if k!="employment")
        strong=bool(positive or labels>=2)
        blocks.append({"status":"active_candidate" if strong else "needs_review",
            "anchor":line,"status_quote":positive or (line if strong else None),"fields":f})
    # Closure and stale evidence have precedence; conflicting roles are not merged.
    active=any(b["status"]=="active_candidate" for b in blocks)
    closed=bool(explicit_closed or previous_closure)
    if closed or explicit_old:
        status="needs_review" if active else "historical_or_closed" if explicit_closed or explicit_old else "needs_review"
    elif active and scope!="group_or_facility_unverified": status="active_candidate"
    elif blocks or active: status="needs_review"
    else: status="no_evidence"
    return {"url":url,"scope":scope,"status":status,"blocks":blocks,"closure_quotes":unique(explicit_closed),"historical_quotes":unique(explicit_old),"agency_refusal_quotes":unique(agency),"source_limited":True}
def review(row):
    source={k:row.get(k) for k in ("status","checked_at","homepage_url","job_decision","decision_reason","candidates","ai_context")}
    fingerprint=hashlib.sha256(json.dumps(source,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    year=datetime.fromisoformat(row["checked_at"].replace("Z","+00:00")).year
    contexts=defaultdict(list); candidates=defaultdict(list)
    for c in row.get("ai_context") or []:
        if c.get("url"): contexts[c["url"]].append(c)
    for c in row.get("candidates") or []:
        if c.get("kind") in ("doctor_candidate","recruitment_candidate","historical_or_closed","manual_review") and c.get("page_decision") and c.get("url"):
            candidates[c["url"]].append(c)
    pages=[]
    for url in sorted(set(contexts)|set(candidates)):
        if urlsplit(url).scheme not in ("https","http"): continue
        cs=candidates[url]; ctx=contexts[url]
        scope="group_or_facility_unverified" if any(c.get("scope")=="group_or_facility_unverified" for c in cs+ctx) else "facility_or_group_unverified"
        # Keep independent fragments separate: never fabricate adjacency between
        # different signals or between an old snippet and a context excerpt.
        fragments=[source_lines(x.get("text")) for x in ctx]
        fragments.extend(source_lines(s.get("text")) for c in cs for s in c.get("signals",[]) if s.get("text"))
        parts=[review_page(url,l,year,scope,any(c.get("physician_closure") for c in cs)) for l in fragments if l]
        if not parts: continue
        statuses={p["status"] for p in parts}
        blocks=[]
        for p in parts:
            for b in p["blocks"]:
                if b not in blocks: blocks.append(b)
        closure=unique(x for p in parts for x in p["closure_quotes"])
        historical=unique(x for p in parts for x in p["historical_quotes"])
        old=bool(closure or historical or any(c.get("physician_closure") for c in cs))
        if old: status="needs_review" if any(b["status"]=="active_candidate" for b in blocks) else "historical_or_closed" if closure or historical else "needs_review"
        elif "active_candidate" in statuses: status="active_candidate"
        elif "needs_review" in statuses: status="needs_review"
        else: status="no_evidence"
        pages.append({"url":url,"scope":scope,"status":status,"blocks":blocks,"closure_quotes":closure,"historical_quotes":historical,"agency_refusal_quotes":unique(x for p in parts for x in p["agency_refusal_quotes"]),"source_limited":True})
    statuses={p["status"] for p in pages}
    if row["status"] in ("blocked","error","needs_official_url"):
        status,reason="unavailable",row["status"]
    elif "active_candidate" in statuses and ("historical_or_closed" in statuses or any(p["closure_quotes"] or p["historical_quotes"] for p in pages) or row.get("decision_reason")=="closure_conflict"):
        status,reason="needs_review","conflicting_evidence"
    elif "active_candidate" in statuses:
        status,reason="active_candidate","explicit_cached_physician_evidence"
    elif "historical_or_closed" in statuses and "needs_review" not in statuses:
        status,reason="historical_or_closed","explicit_cached_closure_or_old_date"
    elif "needs_review" in statuses or row.get("job_decision")=="needs_review" or row["status"]=="doctor_candidate":
        status,reason="needs_review","insufficient_or_ambiguous_cached_evidence"
    else: status,reason="no_evidence","no_physician_evidence_in_saved_scope"
    return {"facility_id":row["facility_id"],"source_checked_at":row["checked_at"],"source_hash":fingerprint,"reviewed_at":datetime.now(timezone.utc).isoformat(),"version":VERSION,"status":status,"reason":reason,"pages":pages,"next_action":"manual_or_authorized_live_review" if status!="unavailable" else "respect_denial_or_resolve_source_manually"}

def read_all(api,table,select):
    rows=[]
    for offset in range(0,TOTAL+100,100):
        part=api(table,{"select":select,"order":"facility_id","limit":100,"offset":offset})
        rows.extend(part)
        if len(part)<100: break
    if len({r["facility_id"] for r in rows})!=len(rows): raise RuntimeError("duplicate IDs")
    return rows
def run(api):
    src=read_all(api,"hospital_discovery_v08","facility_id,status,checked_at,homepage_url,job_decision,decision_reason,candidates,ai_context")
    if len(src)!=TOTAL or any(r["status"]=="pending" or not r["checked_at"] for r in src): raise RuntimeError("incomplete source cohort")
    old={r["facility_id"]:r for r in read_all(api,TABLE,"facility_id,source_hash,version")}
    order={"doctor_candidate":0,"recruitment_candidate":1}
    saved=0; batch=[]
    for r in sorted(src,key=lambda r:(order.get(r["status"],2),r["facility_id"])):
        item=review(r); prior=old.get(r["facility_id"],{})
        if prior.get("source_hash")==item["source_hash"] and prior.get("version")==VERSION: continue
        batch.append(item)
        if len(batch)>=25:
            api(TABLE,{"on_conflict":"facility_id"},batch); saved+=len(batch); batch=[]
            print("Saved",saved,flush=True)
    if batch: api(TABLE,{"on_conflict":"facility_id"},batch); saved+=len(batch)
    print("Saved total",saved,flush=True)

def report(api,folder="hospital_review_report"):
    src=read_all(api,"hospital_discovery_v08","facility_id,status,facilities!inner(name,prefecture,address,phone)")
    rows=read_all(api,TABLE,"facility_id,status,reason,pages,source_checked_at,reviewed_at,next_action")
    if len(src)!=TOTAL or len(rows)!=TOTAL or {r["facility_id"] for r in src}!={r["facility_id"] for r in rows}: raise RuntimeError("review cohort incomplete")
    meta={r["facility_id"]:r for r in src}
    folder=Path(folder); folder.mkdir(exist_ok=True)
    counts=Counter(r["status"] for r in rows)
    pref=defaultdict(Counter); transition=defaultdict(Counter)
    with (folder/"facility_review.csv").open("w",encoding="utf-8-sig",newline="") as f, (folder/"physician_evidence.csv").open("w",encoding="utf-8-sig",newline="") as g:
        w=csv.writer(f); v=csv.writer(g)
        w.writerow(["facility_id","name","prefecture","previous_status","review_status","reason","next_action","source_checked_at","reviewed_at"])
        v.writerow(["facility_id","name","prefecture","address","phone","page_url","facility_status","page_status","block_status","anchor","status_quote","employment","specialty","weekday","hours","pay","field_evidence_json","agency_refusal_quotes","source_checked_at","verification"])
        for r in rows:
            m=meta[r["facility_id"]]; facility=m["facilities"]
            pref[facility["prefecture"]][r["status"]]+=1; transition[m["status"]][r["status"]]+=1
            w.writerow([safe_cell(x) for x in (r["facility_id"],facility["name"],facility["prefecture"],m["status"],r["status"],r["reason"],r["next_action"],r["source_checked_at"],r["reviewed_at"])])
            for p in r["pages"]:
                for b in p["blocks"]:
                    fields=b["fields"]
                    v.writerow([safe_cell(x) for x in (r["facility_id"],facility["name"],facility["prefecture"],facility["address"],facility.get("phone"),p["url"],r["status"],p["status"],b["status"],b["anchor"],b["status_quote"],*(" / ".join(x["value"] for x in fields[k]) for k in FIELDS),json.dumps(fields,ensure_ascii=False)," / ".join(p["agency_refusal_quotes"]),r["source_checked_at"],"cached_unverified")])
    with (folder/"page_review.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["facility_id","name","prefecture","page_url","page_status","scope","closure_quotes","historical_quotes","agency_refusal_quotes","source_checked_at"])
        for r in rows:
            m=meta[r["facility_id"]]["facilities"]
            for p in r["pages"]:
                w.writerow([safe_cell(x) for x in (r["facility_id"],m["name"],m["prefecture"],p["url"],p["status"],p["scope"]," / ".join(p["closure_quotes"])," / ".join(p["historical_quotes"])," / ".join(p["agency_refusal_quotes"]),r["source_checked_at"])])
    result={"version":VERSION,"total":len(rows),"status_counts":dict(counts),"prefecture_counts":pref,"transition":transition,"live_site_requests":0,"ai_calls":0}
    (folder/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False),flush=True)
def main():
    p=argparse.ArgumentParser(); p.add_argument("--report-only",action="store_true"); a=p.parse_args()
    if not a.report_only: run(discover.api)
    report(discover.api)
if __name__=="__main__": main()
