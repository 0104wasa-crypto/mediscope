"""V0.8.5: bounded clinic recruitment-page discovery, not live vacancy confirmation."""
import argparse,csv,json,os,re,time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin,urldefrag,urlsplit
import discover
import hospital_live_review as live
import hospital_review as cached
from hospital_rollout import safe_cell

TABLE="clinic_discovery_v085"
TOTAL=24476
MAX_PAGES=5
MAX_LEADS=24
MAX_BATCH=100
MAX_MINUTES=60
VERSION="0.8.5"
# Text evidence, not a recruitment-like URL alone.
RECRUIT_HEADING=re.compile(r"^(?:当院の)?(?:採用情報|採用案内|求人情報|求人案内|求人募集|職員募集|スタッフ募集|職員採用|スタッフ採用|リクルート|募集要項|採用について|採用|求人|Recruit(?:ment)?|Careers?)(?:[。:： ]*)$",re.I)
ROLE_RECRUIT=re.compile(r"(?:医師|看護師|准看護師|医療事務|受付スタッフ|スタッフ|職員|薬剤師|理学療法士|臨床工学技士|臨床検査技師|放射線技師|事務職|介護職|看護助手)(?:[（(][^）)]{1,20}[）)])?\s*(?:の|を)?\s*(?:募集|採用|求人)")
LINK_LABEL=re.compile(r"採用|求人|募集要項|職員募集|スタッフ募集|医師募集|看護師募集|リクルート|recruit|career|employment",re.I)
NOT_HIRING=re.compile(r"患者(?:様|さん)?募集|治験参加者募集|被験者募集|研修会|セミナー|イベント|ボランティア|モニター募集")
TERMS=re.compile(r"利用規約|サイトのご利用|サイト利用|サイトポリシー|著作権について")
RESTRICTIONS=re.compile(r"(?:スクレイピング|クローリング|自動(?:的な)?(?:アクセス|取得|収集)|データ(?:の)?(?:収集|取得)|無断(?:での)?(?:転載|複製)).{0,45}(?:禁止|お断り|ご遠慮|許可しません)")
def norm(s): return cached.norm(s or "")
def clean_link(base,href):
    try: return discover.normalize_url(urldefrag(urljoin(base,href.strip()))[0])
    except (ValueError,UnicodeError,AttributeError): return ""
def valid_link(u):
    return bool(live.host(u) and len(u)<=1800)
def hiring_label(label):
    s=norm(label)
    return bool((LINK_LABEL.search(s) or ROLE_RECRUIT.search(s)) and not NOT_HIRING.search(s))
def link_candidates(page,base):
    by_url={}
    for href,label in page.links:
        url=clean_link(base,href); s=norm(label)
        if not valid_link(url) or url==base or NOT_HIRING.search(s): continue
        explicit=hiring_label(s)
        path_only=bool(re.search(r"/(?:recruit(?:ment)?|careers?|jobs?|employment|saiyou|kyujin)(?:[/._-]|$)",urlsplit(url).path,re.I))
        if not explicit and not path_only: continue
        score=(6 if explicit else 1)+(4 if re.search(r"医師|doctor|physician",s+" "+urlsplit(url).path,re.I) and not cached.OTHER.search(s) else 0)
        item={"url":url,"link_label":s[:200],"from_url":base,"score":score}
        if url not in by_url or score>by_url[url]["score"]: by_url[url]=item
    return sorted(by_url.values(),key=lambda x:(-x["score"],x["url"]))
def page_record(url,page,facility_name,link,checked):
    # Existing strict classifier separates physician conditions from other roles.
    # A menu/link label by itself is a lead, not evidence that this is a hiring page.
    labels=sorted({norm(label) for _,label in page.links if hiring_label(label)},key=len,reverse=True)
    lines=[]
    for line in cached.source_lines(page.text):
        rem=norm(line).replace(norm(facility_name),"").strip()
        for label in labels:
            if label: rem=rem.replace(label,"").strip()
        if not rem and any(label in norm(line) for label in labels if label): continue
        lines.append(line)
    p=live.classify(url,SimpleNamespace(text="\n".join(lines),all_text=page.all_text),facility_name,checked)
    evidence=[]
    for line in lines:
        s=norm(line)
        if len(s)<=240 and not NOT_HIRING.search(s) and (RECRUIT_HEADING.fullmatch(s) or ROLE_RECRUIT.search(s) or cached.anchor(s) and re.search(r"募集|求人|採用",s) or re.search(r"募集(?:職種|対象|人員)\s*[:：|]\s*(?:常勤|非常勤)?\s*(?:医師|看護師|医療事務|スタッフ|職員)",s)):
            evidence.append(line[:240])
    evidence=list(dict.fromkeys(evidence))[:5]
    if not evidence:
        return None
    return {"url":url,"link_label":(link or {}).get("link_label",""),"from_url":(link or {}).get("from_url",url),
            "recruitment_evidence":evidence,"facility_name_match":p["facility_name_match"],
            "scope":"facility_name_on_page" if p["facility_name_match"] else "facility_or_group_unverified",
            "page_status":p["status"],"blocks":p["blocks"],"closure_quotes":p["closure_quotes"],
            "historical_quotes":p["historical_quotes"],"deadline_expired_quotes":p["deadline_expired_quotes"],
            "agency_refusal_quotes":p["agency_refusal_quotes"],"checked_at":checked.isoformat(),
            "verification":"official_host_page_observed_not_employer_confirmed"}
def process(api,q,denied,deadline,fetcher=live.Fetcher,facility_types=('clinic',),seed_urls=(),page_parser=page_record,homepage_match=None,link_ranker=link_candidates,page_limit=MAX_PAGES,lead_limit=MAX_LEADS,seed_ranker=None):
    if not 1<=page_limit<=12 or not 1<=lead_limit<=200: raise ValueError("experimental discovery bounds")
    f=q["facilities"]; root=q.get("input_url")
    result={"facility_id":q["facility_id"],"official_url":None,"official_status":"uninvestigated",
            "status":"manual_review","checked_at":live.now().isoformat(),"reason":None,"recruitment_pages":[],"manual_leads":[],"requests":0}
    pages=result["recruitment_pages"]; leads=result["manual_leads"]
    def done(status,reason):
        result.update(status=status,reason=reason)
        return result
    def lead(item,reason):
        if len(leads)<lead_limit and not any(x["url"]==item["url"] for x in leads):
            leads.append(dict(url=item["url"],link_label=item.get("link_label",""),from_url=item.get("from_url"),reason=reason))
    if f["facility_type"] not in facility_types: raise RuntimeError("wrong facility type")
    if not root or root!=f.get("website") or not f.get("website_url_valid") or not valid_link(root):
        result["official_status"]="missing_url"; return done("needs_official_url","missing_or_changed_master_url")
    if live.host(root) in denied:
        result["official_status"]="unavailable"; return done("blocked","previously_denied_host")
    fetch=fetcher(api,denied,root,deadline)
    def get(u):
        final,page=fetch.page(u)
        if RESTRICTIONS.search(page.all_text):
            fetch.stop_host(final,"possible_usage_restriction")
        return final,page
    try:
        home,page=get(root)
        if not (homepage_match(f,page) if homepage_match is not None else live.name_match(f["name"],page.all_text)):
            result["official_status"]="uncertain"
            lead({"url":home},"homepage_facility_attribution_uncertain")
            return done("manual_review","homepage_facility_attribution_uncertain")
        result["official_url"]=home
        result["official_status"]="verified_name_match" if live.name_match(f["name"],page.all_text) else "contact_match_candidate"
        terms=[]
        for href,label in page.links:
            if TERMS.search(norm(label)):
                u=clean_link(home,href)
                if valid_link(u) and u!=home and u not in terms: terms.append(u)
        if len(terms)>2: return done("manual_review","multiple_terms_manual_review")
        for u in terms:
            if not live.approved(u,root):
                lead({"url":u,"from_url":home},"external_terms_manual"); return done("manual_review","terms_not_checked")
            try: get(u)
            except live.Deferred as e:
                lead({"url":u,"from_url":home},str(e)); return done("manual_review","terms_not_checked")
        rec=page_parser(home,page,f["name"],None,live.now())
        if rec: pages.append(rec)
        queue=link_ranker(page,home)
        for u in seed_urls:
            if valid_link(u) and live.approved(u,root) and u!=home and not any(x["url"]==u for x in queue):
                queue.append({"url":u,"link_label":"","from_url":home,"score":seed_ranker(u) if seed_ranker else 9})
        queue.sort(key=lambda x:(-x["score"],x["url"]))
        seen={root,home,*terms}; fetched=1
        while queue and fetched<page_limit:
            item=queue.pop(0); u=item["url"]
            if u in seen: continue
            seen.add(u)
            if not live.approved(u,root):
                lead(item,"external_or_pdf_manual_only"); continue
            try:
                final,doc=get(u); fetched+=1
                if final!=u and final in seen: continue
                seen.add(final)
                rec=page_parser(final,doc,f["name"],item,live.now())
                if rec:
                    if not any(p["url"]==final for p in pages): pages.append(rec)
                    if not rec["facility_name_match"]: lead(item,"recruitment_page_facility_scope_uncertain")
                else: lead(item,"recruitment_text_not_confirmed")
                queue.extend(x for x in link_ranker(doc,final) if x["url"] not in seen)
                queue.sort(key=lambda x:(-x["score"],x["url"]))
            except live.Deferred as e:
                lead(item,str(e))
                if "budget" in str(e): break
            except (OSError,ValueError,UnicodeError) as e:
                lead(item,type(e).__name__)
        for item in queue:
            if item["url"] not in seen: lead(item,"page_limit_manual_only")
        scoped=[p for p in pages if p["facility_name_match"]]
        if any(p["page_status"]=="live_positive_candidate" for p in scoped) and not any(p["closure_quotes"] or p["historical_quotes"] or p["deadline_expired_quotes"] for p in pages):
            return done("doctor_candidate","physician_recruitment_text_on_name_matched_page")
        if scoped:
            return done("recruitment_found","recruitment_text_observed_doctor_status_separate")
        if pages or leads: return done("manual_review","recruitment_leads_or_scope_uncertain")
        return done("not_found","no_recruitment_evidence_in_bounded_scope")
    except PermissionError as e:
        if not result["official_url"]: result["official_status"]="unavailable"
        return done("blocked",str(e)[:200])
    except live.Deferred as e:
        if not result["official_url"]: result["official_status"]="uncertain"
        return done("manual_review",str(e)[:200])
    except (OSError,ValueError,UnicodeError) as e:
        if not result["official_url"]: result["official_status"]="unavailable"
        return done("error",type(e).__name__)
    finally: result["requests"]=fetch.requests

def read_pages(api,table,params,order):
    offset=0
    while True:
        rows=api(table,dict(params,order=order,limit=100,offset=offset))
        yield from rows
        if len(rows)<100: break
        offset+=100
def denied_hosts(api):
    denied={r["host"] for r in read_pages(api,live.DENIED,{"select":"host"},"host")}
    # Seed clinic hosts from earlier denied pilot outcomes, even if that pilot
    # did not persist the deny registry; never retry an earlier denied host.
    new={}
    params={"select":"facility_id,homepage_url,facilities!inner(website,facility_type)","status":"eq.blocked","facilities.facility_type":"eq.clinic"}
    for r in read_pages(api,"discovery_results",params,"facility_id,run_id"):
        master=r["facilities"].get("website")
        for u in (master,r.get("homepage_url")):
            h=live.host(u)
            if h and live.host(master)==h and h not in denied: new[h]="previous_clinic_discovery_blocked"
    if new:
        api(live.DENIED,{"on_conflict":"host"},[{"host":h,"reason":v} for h,v in new.items()])
        denied.update(new)
    return denied
def pending(api,limit,priority,prefecture):
    if not 1<=limit<=MAX_BATCH: raise ValueError("batch limit")
    q={"select":"facility_id,input_url,priority,prefecture,queue_order,facilities!inner(facility_id,facility_type,name,website,website_url_valid,address,prefecture)","status":"eq.pending","order":"priority,queue_order,prefecture,facility_id","limit":limit}
    if priority: q["priority"]="eq."+str(priority)
    if prefecture!="all": q["prefecture"]="eq."+prefecture
    rows=api(TABLE,q)
    if len({r["facility_id"] for r in rows})!=len(rows) or any(r["facilities"]["facility_type"]!="clinic" for r in rows): raise RuntimeError("invalid queue")
    return rows
def persist(api,q,r):
    if q["facility_id"]!=r["facility_id"]: raise RuntimeError("facility mismatch")
    # PostgREST upsert also validates the INSERT tuple's NOT NULL columns,
    # even when a conflict will update an existing row.
    payload=dict(r,**{k:q[k] for k in ("priority","prefecture","queue_order","input_url")})
    api(TABLE,{"on_conflict":"facility_id"},[payload])

def check_db_write(api):
    # Exercise the exact production upsert on an existing pending row with
    # identical values. Do not crawl, mark a facility checked, or change its data.
    rows=api(TABLE,{"select":"*","status":"eq.pending","order":"facility_id","limit":1})
    if not rows: raise RuntimeError("no pending row available for integration check")
    before=rows[0]
    persist(api,before,before)
    after=api(TABLE,{"select":"*","facility_id":"eq."+before["facility_id"],"limit":1})
    if after!=[before]: raise RuntimeError("DB round-trip modified queue state")
    print("DB write/read round-trip PASS; queue unchanged; zero site requests",flush=True)

def run(api,limit,priority,prefecture,minutes,batch_id,processor=process,clock=time.monotonic):
    if not 10<=minutes<=MAX_MINUTES: raise ValueError("minute limit")
    deadline=clock()+(minutes-5)*60
    denied=denied_hosts(api)
    selected=pending(api,limit,priority,prefecture)
    saved=[]
    for q in selected:
        if clock()>=deadline: break
        r=processor(api,q,denied,deadline)
        if r["facility_id"]!=q["facility_id"]: raise RuntimeError("facility mismatch")
        if clock()>=deadline and r["status"]!="blocked": break
        r["batch_id"]=batch_id
        persist(api,q,r)
        saved.append(dict(r,name=q["facilities"]["name"],prefecture=q["prefecture"],priority=q["priority"]))
        print("Saved",q["facility_id"],r["status"],r["requests"],flush=True)
    return {"selected":len(selected),"saved":len(saved),"stop_reason":"batch_complete" if len(saved)==len(selected) else "time_budget"},saved
def report(api,folder="clinic_report",batch=None,saved=None):
    rows=api("clinic_progress_v085",{"select":"*","order":"priority,prefecture,status","limit":200})
    if sum(r["facilities"] for r in rows)!=TOTAL: raise RuntimeError("clinic cohort mismatch")
    counts=Counter()
    for r in rows: counts[r["status"]]+=r["facilities"]
    summary={"version":VERSION,"total":TOTAL,"status_counts":dict(counts),"pending":counts["pending"],
             "checked":TOTAL-counts["pending"]-counts["needs_official_url"],"missing_url":counts["needs_official_url"],
             "requests":sum(r["requests"] or 0 for r in rows),"ai_calls":0,"batch":batch}
    path=Path(folder); path.mkdir(parents=True,exist_ok=True)
    (path/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    with (path/"progress.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["priority","prefecture","status","facilities","requests"]); w.writeheader(); w.writerows(rows)
    if saved is not None:
        with (path/"batch_results.csv").open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f); w.writerow(["facility_id","name","prefecture","priority","official_status","official_url","status","reason","checked_at","requests","recruitment_pages_json","manual_leads_json"])
            for r in saved: w.writerow([safe_cell(x) for x in (r["facility_id"],r["name"],r["prefecture"],r["priority"],r["official_status"],r["official_url"],r["status"],r["reason"],r["checked_at"],r["requests"],json.dumps(r["recruitment_pages"],ensure_ascii=False),json.dumps(r["manual_leads"],ensure_ascii=False))])
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    return summary
def main():
    p=argparse.ArgumentParser(); p.add_argument("--report-only",action="store_true"); p.add_argument("--check-db-write",action="store_true"); p.add_argument("--limit",type=int,default=25); p.add_argument("--priority",type=int,choices=[0,1,2,3,4],default=1); p.add_argument("--prefecture",choices=["all","東京都","神奈川県","埼玉県","千葉県"],default="all"); p.add_argument("--minutes",type=int,default=30); a=p.parse_args()
    discover.UA="MediscopePilot/0.8.5"
    if a.check_db_write: check_db_write(discover.api); report(discover.api); return
    if a.report_only: report(discover.api); return
    if os.environ.get("ROLLOUT_FREE_CONFIRMED")!="yes": p.error("confirm remaining free allowance and zero paid overage")
    batch_id=os.environ.get("GITHUB_RUN_ID","manual")+":"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    try:
        batch,saved=run(discover.api,a.limit,a.priority,a.prefecture,a.minutes,batch_id)
    except Exception:
        # Preserve cumulative progress even when a later save fails.
        report(discover.api)
        raise
    report(discover.api,batch=batch,saved=saved)
if __name__=="__main__": main()
