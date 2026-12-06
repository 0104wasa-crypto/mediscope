"""Focused, resumable official-host review. Live evidence is not employer confirmation."""
import argparse,csv,hashlib,json,os,re,time
from collections import Counter
from datetime import datetime,timezone,date,timedelta
from pathlib import Path
from urllib.parse import urlsplit,urljoin,urldefrag
from urllib.robotparser import RobotFileParser
import discover
import hospital_review as cached
from hospital_rollout import safe_cell

TABLE="hospital_live_review_v0821"
DENIED="hospital_live_denied_hosts"
VERSION="0.8.2.1"
MAX_PAGES=6
MAX_REQUESTS=20
MAX_MINUTES=120
def now(): return datetime.now(timezone.utc)
def host(url):
    try:
        p=urlsplit(url or "")
        if p.scheme not in ("http","https") or p.username or p.password or p.port not in (None,80,443): return ""
        return (p.hostname or "").lower().removeprefix("www.")
    except ValueError: return ""
def approved(url,root):
    return bool(host(root) and host(url)==host(root) and not re.search(r"\.pdf(?:$|[?#])",url,re.I))
def clean_name(s):
    return re.sub(r"[\s　・()（）]","",cached.norm(s))
def name_match(name,text):
    # Exact facility name or a suffix separated from a legal entity name by whitespace.
    parts=re.split(r"[\s　]+",name.strip())
    candidates=[clean_name(name)]
    if len(parts)>1 and re.search(r"法人|大学|組合",parts[0]): candidates.append(clean_name(parts[-1]))
    text=clean_name(text)
    return next((n for n in candidates if len(n)>=4 and n in text),None)
class Deferred(Exception): pass
class Fetcher:
    page_factory=None
    def __init__(self,api,denied,root,deadline):
        self.api=api; self.denied=denied; self.root=root; self.deadline=deadline
        self.requests=0; self.robots={}
    def stop_host(self,url,reason):
        h=host(url)
        if h:
            self.denied.add(h)
            self.api(DENIED,{"on_conflict":"host"},[{"host":h,"reason":reason[:200],"recorded_at":now().isoformat()}])
        raise PermissionError(reason)
    def raw(self,url):
        if not approved(url,self.root): raise Deferred("external_or_pdf_manual_only")
        if host(url) in self.denied: raise PermissionError("previously_denied_host")
        if time.monotonic()>=self.deadline or self.requests>=MAX_REQUESTS: raise Deferred("request_or_time_budget")
        self.requests+=1
        status,headers,body=discover.raw_get(url)
        if status in (401,403,429): self.stop_host(url,"HTTP "+str(status))
        return status,headers,body
    def allowed(self,url):
        p=urlsplit(url); origin=p.scheme+"://"+p.netloc
        if origin not in self.robots:
            target=origin+"/robots.txt"
            try:
                # Do not follow robots redirects to an external host.
                for _ in range(3):
                    status,headers,body=self.raw(target)
                    if status in (301,302,303,307,308) and headers.get("Location"):
                        target=discover.normalize_url(urljoin(target,headers["Location"]))
                        if not approved(target,self.root): raise Deferred("external_robots_redirect")
                        continue
                    break
                else: raise Deferred("robots_redirect_limit")
                if status in (404,410): self.robots[origin]=True
                elif status==200:
                    text=body.decode("utf-8-sig",errors="replace")
                    if re.search(r"<(?:html|!doctype|head|body)\b",text,re.I): raise Deferred("robots_unexpected_html")
                    # The stdlib parser does not reliably handle fractional crawl delays.
                    if re.search(r"(?im)^\s*crawl-delay\s*:\s*\d+\.\d+",text): self.stop_host(url,"robots_fractional_delay_manual")
                    parser=RobotFileParser(); parser.parse(text.splitlines())
                    delay=parser.crawl_delay(discover.UA)
                    rate=parser.request_rate(discover.UA)
                    if (delay and delay>1.5) or (rate and rate.seconds/max(rate.requests,1)>1.5): self.stop_host(url,"robots_slow_rate")
                    self.robots[origin]=parser
                else: self.stop_host(url,"robots_http_"+str(status))
            except PermissionError: raise
            except Deferred: raise
            except Exception as e: raise Deferred("robots_unavailable:"+type(e).__name__) from e
        rule=self.robots[origin]
        if rule is not True and not rule.can_fetch(discover.UA,url): self.stop_host(url,"robots_disallow")
    def page(self,url):
        url=discover.normalize_url(url)
        for _ in range(4):
            if not approved(url,self.root): raise Deferred("external_redirect_or_pdf")
            self.allowed(url)
            status,headers,body=self.raw(url)
            if status in (301,302,303,307,308) and headers.get("Location"):
                url=discover.normalize_url(urljoin(url,headers["Location"])); continue
            if status!=200: raise Deferred("HTTP "+str(status))
            if "html" not in headers.get_content_type(): raise Deferred("non_html_manual_only")
            page=(self.page_factory or discover.Page)(discover.decode(body,headers))
            if discover.DENY.search(page.all_text): self.stop_host(url,"possible_usage_restriction")
            return url,page
        raise Deferred("redirect_limit")
def classify(url,page,name,checked):
    lines=cached.source_lines(page.text)
    scope=name_match(name,page.all_text)
    p=cached.review_page(url,lines,checked.year,"facility_or_group_unverified" if scope else "group_or_facility_unverified")
    # Require explicitly current wording in the physician section. A job description
    # alone, a generic heading or an undated historic advert cannot be confirmed.
    # Catch explicit deadlines in the same scoped block, including this year.
    for b in p["blocks"]:
        quote=b.get("status_quote") or ""
        b["status"]="live_positive_candidate" if b["status"]=="active_candidate" and cached.POSITIVE.search(cached.norm(quote)) and scope else "needs_review"
    expired=[]; future=[]
    for i,line in enumerate(lines):
        if not cached.anchor(line): continue
        block=[line]
        for nxt in lines[i+1:i+9]:
            if cached.anchor(nxt) or cached.OTHER.search(cached.norm(nxt)): break
            block.append(nxt)
        for v in block:
            s=cached.norm(v)
            if not re.search(r"締切|締め切|応募期限|募集期限|募集期間|受付期間",s): continue
            dates=[]
            for y,m,d in re.findall(r"(20\d{2})[年/.-](\d{1,2})[月/.-](\d{1,2})",s):
                try: dates.append(date(int(y),int(m),int(d)))
                except ValueError: pass
            if dates and max(dates)<checked.date(): expired.append(v)
            elif dates and min(dates)>checked.date() and re.search(r"募集期間|受付期間",s): future.append(v)
    positive=any(b["status"]=="live_positive_candidate" for b in p["blocks"])
    closed=bool(p["closure_quotes"] or p["historical_quotes"] or expired)
    if closed: status="needs_review" if positive else "historical_or_closed" if scope else "needs_review"
    elif future: status="needs_review"
    elif positive: status="live_positive_candidate"
    elif p["blocks"] or p["status"]=="needs_review": status="needs_review"
    else: status="no_evidence"
    # All field values stay tied to the role section, not the facility's master specialties.
    p.update(status=status,facility_name_match=scope,deadline_expired_quotes=expired,future_period_quotes=future,source_limited=False,checked_at=checked.isoformat())
    return p

def plan(row,prior,root):
    candidates=[]
    for p in prior.get("pages",[]):
        if p.get("blocks"): candidates.append((0 if p.get("status")=="active_candidate" else 1,p.get("url","")))
    for c in row.get("candidates",[]):
        if c.get("kind") in ("doctor_candidate","manual_review","recruitment_candidate","historical_or_closed"):
            candidates.append((2 if c.get("kind")=="doctor_candidate" else 3,c.get("url","")))
    return list(dict.fromkeys(u for _,u in sorted(candidates) if u and u!=root))
def process(api,queue,source,prior,denied,deadline,fetcher=Fetcher):
    f=source["facilities"]; root=source.get("homepage_url")
    pages=[]; leads=[]; result={"facility_id":queue["facility_id"],"checked_at":now().isoformat(),"pages":pages,"manual_leads":leads,"requests":0}
    def done(status,reason):
        result.update(status=status,reason=reason); return result
    if queue["source_hash"]!=prior["source_hash"]: return done("needs_review","source_changed_requeue_required")
    if not f.get("website_url_valid") or not root or not approved(root,f.get("website")): return done("needs_review","master_host_mismatch_or_missing")
    if host(root) in denied: return done("unavailable","previously_denied_host")
    fetch=fetcher(api,denied,root,deadline)
    visited=set(); pending=plan(source,prior,root); errors=[]
    try:
        home,page=fetch.page(root); visited.update((root,home))
        if not name_match(f["name"],page.all_text):
            return done("needs_review","homepage_facility_attribution_uncertain")
        # Check explicitly linked site terms before recruitment pages.
        terms=[]
        for href,label in page.links:
            if re.search(r"利用規約|サイトのご利用|サイト利用|サイトポリシー|著作権について",label):
                try: u=discover.normalize_url(urldefrag(urljoin(home,href))[0])
                except (ValueError,UnicodeError): continue
                if u not in terms: terms.append(u)
        if len(terms)>2: return done("needs_review","multiple_terms_manual_review")
        for u in terms:
            if not approved(u,root):
                leads.append({"url":u,"reason":"external_terms_manual"}); return done("needs_review","terms_not_checked")
            try: final,_=fetch.page(u); visited.update((u,final))
            except Deferred as e:
                leads.append({"url":u,"reason":str(e)}); return done("needs_review","terms_not_checked")
        pages.append(classify(home,page,f["name"],now()))
        pending.extend(discover.links(page,home))
        fetched=1
        while pending and fetched<MAX_PAGES:
            u=pending.pop(0)
            if u in visited: continue
            visited.add(u)
            if not approved(u,root):
                leads.append({"url":u,"reason":"external_or_pdf_manual_only"}); continue
            if time.monotonic()>=deadline: raise Deferred("request_or_time_budget")
            try:
                final,doc=fetch.page(u); visited.add(final); fetched+=1
                pages.append(classify(final,doc,f["name"],now()))
                pending.extend(x for x in discover.links(doc,final) if x not in visited)
            except Deferred as e:
                errors.append(str(e)); leads.append({"url":u,"reason":str(e)})
                if "budget" in str(e): break
        for u in dict.fromkeys(pending):
            if u not in visited: leads.append({"url":u,"reason":"page_limit_manual_only"})
        statuses={p["status"] for p in pages}
        conflict=any(p["closure_quotes"] or p["historical_quotes"] or p["deadline_expired_quotes"] or p["future_period_quotes"] for p in pages)
        if "live_positive_candidate" in statuses and (conflict or errors):
            return done("needs_review","conflicting_or_incomplete_live_evidence")
        if "live_positive_candidate" in statuses:
            return done("live_positive_candidate","explicit_live_text_facility_name_matched")
        if "historical_or_closed" in statuses and not errors and "needs_review" not in statuses:
            return done("historical_or_closed","explicit_closure_or_expired_in_scope")
        if "needs_review" in statuses or leads or errors: return done("needs_review","insufficient_or_incomplete_live_evidence")
        return done("no_evidence","no_physician_evidence_in_fetched_pages")
    except PermissionError as e: return done("unavailable",str(e)[:200])
    except Deferred as e: return done("needs_review",str(e)[:200])
    except (OSError,ValueError,UnicodeError) as e: return done("unavailable",type(e).__name__)
    finally: result["requests"]=fetch.requests

def seed_denied(api,sources):
    denied=set()
    offset=0
    while True:
        part=api(DENIED,{"select":"host","order":"host","limit":100,"offset":offset})
        denied.update(r["host"] for r in part)
        if len(part)<100: break
        offset+=100
    new={}
    for r in sources:
        if r["status"]=="blocked":
            for u in (r.get("homepage_url"),r["facilities"].get("website")):
                h=host(u)
                if h and h not in denied: new[h]="previous_discovery_blocked"
        for c in r.get("candidates",[]):
            if c.get("kind")=="unverified" and re.search(r"robots|HTTP (?:401|403|429)|restriction|host_denied",str(c.get("error","")),re.I):
                h=host(c.get("url"))
                if h and h not in denied: new[h]="previous_discovery_denial"
    if new:
        api(DENIED,{"on_conflict":"host"},[{"host":h,"reason":r} for h,r in new.items()])
        denied.update(new)
    return denied
def run(api,phase,minutes,limit):
    deadline=time.monotonic()+(minutes-5)*60
    sources=cached.read_all(api,"hospital_discovery_v08","facility_id,status,homepage_url,candidates,facilities!inner(name,website,website_url_valid,prefecture,address,phone)")
    reviews=cached.read_all(api,cached.TABLE,"facility_id,source_hash,pages")
    if len(sources)!=1521 or len(reviews)!=1521: raise RuntimeError("incomplete source cohort")
    sm={r["facility_id"]:r for r in sources}; rm={r["facility_id"]:r for r in reviews}
    denied=seed_denied(api,sources)
    queue=cached.read_all(api,TABLE,"facility_id,priority,source_hash,status")
    if Counter(r["priority"] for r in queue)!={1:118,2:414}: raise RuntimeError("unexpected target cohort")
    if phase==2 and any(r["priority"]==1 and r["status"]=="pending" for r in queue): raise RuntimeError("finish phase 1 first")
    selected=sorted((r for r in queue if r["priority"]==phase and r["status"]=="pending"),key=lambda r:r["facility_id"])[:limit]
    for q in selected:
        if time.monotonic()>=deadline: break
        r=process(api,q,sm[q["facility_id"]],rm[q["facility_id"]],denied,deadline)
        # Time interruption leaves the current item pending; persistent denials survive.
        if time.monotonic()>=deadline and r["status"]!="unavailable": break
        api(TABLE,{"on_conflict":"facility_id"},[dict(r,priority=q["priority"],source_hash=q["source_hash"])])
        print("Saved",q["facility_id"],r["status"],r["requests"],flush=True)

def report(api,folder="hospital_live_report"):
    rows=cached.read_all(api,TABLE,"facility_id,priority,status,checked_at,reason,pages,manual_leads,requests")
    meta={r["facility_id"]:r["facilities"] for r in cached.read_all(api,"hospital_discovery_v08","facility_id,facilities!inner(name,prefecture,address,phone)")}
    folder=Path(folder); folder.mkdir(exist_ok=True)
    counts=Counter((r["priority"],r["status"]) for r in rows)
    with (folder/"facility_review.csv").open("w",encoding="utf-8-sig",newline="") as f, (folder/"physician_evidence.csv").open("w",encoding="utf-8-sig",newline="") as g, (folder/"page_review.csv").open("w",encoding="utf-8-sig",newline="") as h:
        w=csv.writer(f); v=csv.writer(g); z=csv.writer(h)
        w.writerow(["facility_id","name","prefecture","priority","status","reason","checked_at","requests","manual_leads_json"])
        v.writerow(["facility_id","name","prefecture","address","phone","page_url","facility_status","page_status","block_status","anchor","status_quote","employment","specialty","weekday","hours","pay","field_evidence_json","checked_at","verification"])
        z.writerow(["facility_id","page_url","status","facility_name_match","closure_quotes","historical_quotes","deadline_expired_quotes","agency_refusal_quotes","checked_at"])
        for r in rows:
            m=meta[r["facility_id"]]
            w.writerow([safe_cell(x) for x in (r["facility_id"],m["name"],m["prefecture"],r["priority"],r["status"],r["reason"],r["checked_at"],r["requests"],json.dumps(r["manual_leads"],ensure_ascii=False))])
            for p in r["pages"]:
                z.writerow([safe_cell(x) for x in (r["facility_id"],p["url"],p["status"],p["facility_name_match"]," / ".join(p["closure_quotes"])," / ".join(p["historical_quotes"])," / ".join(p["deadline_expired_quotes"])," / ".join(p["agency_refusal_quotes"]),p["checked_at"])])
                for b in p["blocks"]:
                    fields=b["fields"]
                    v.writerow([safe_cell(x) for x in (r["facility_id"],m["name"],m["prefecture"],m["address"],m.get("phone"),p["url"],r["status"],p["status"],b["status"],b["anchor"],b["status_quote"],*(" / ".join(x["value"] for x in fields[k]) for k in cached.FIELDS),json.dumps(fields,ensure_ascii=False),p["checked_at"],"live_text_not_employer_confirmed")])
    summary={"version":VERSION,"target_total":len(rows),"phase_counts":{str(i):{s:n for (p,s),n in counts.items() if p==i} for i in (1,2)},"requests":sum(r["requests"] for r in rows),"ai_calls":0}
    (folder/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)
def main():
    p=argparse.ArgumentParser(); p.add_argument("--phase",type=int,choices=[1,2],default=1); p.add_argument("--minutes",type=int,default=60); p.add_argument("--limit",type=int,default=118); p.add_argument("--report-only",action="store_true"); a=p.parse_args()
    discover.UA="MediscopePilot/0.8.2.1"
    if a.report_only: report(discover.api); return
    if os.environ.get("ROLLOUT_FREE_CONFIRMED")!="yes": p.error("confirm free remaining allowance and disabled paid overage")
    if not 10<=a.minutes<=MAX_MINUTES or not 1<=a.limit<=118: p.error("invalid bounds")
    run(discover.api,a.phase,a.minutes,a.limit)
    report(discover.api)
if __name__=="__main__": main()
