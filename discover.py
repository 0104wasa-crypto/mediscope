"""Mediscope pilot: bounded public-site discovery, not a vacancy verifier."""
import csv, json, os, re, time, socket, ipaddress, random, uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit, urljoin, urldefrag, urlencode, quote, unquote, urlunsplit
from urllib.robotparser import RobotFileParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from html.parser import HTMLParser
from threading import Lock

UA = "MediscopePilot/0.7"
RECRUIT = re.compile(r"採用|求人|募集|リクルート|recruit|career|employment", re.I)
DOCTOR = re.compile(r"医師募集|医師採用|医師求人|医師.{0,20}(?:募集|採用|求人)|(?:募集|採用).{0,12}医師|doctor.{0,12}(?:recruit|job)", re.I)
EXCLUDE = re.compile(r"歯科医師|研修医|初期研修|専攻医|医師事務|医師補助")
DENY = re.compile(r"スクレイピング.{0,30}(?:禁止|お断り)|自動.{0,15}(?:取得|収集).{0,20}禁止|無断.{0,12}(?:転載|複製).{0,12}禁止")
MAX_BYTES = 5000000
LOCK = Lock()
HOST_LOCKS = {}
LAST = {}
ROBOTS = {}
DENIED_HOSTS = set()

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def normalize_url(url):
    p=urlsplit(url.strip())
    host=(p.hostname or "").replace(" ","").replace("\u3000","").encode("idna").decode("ascii")
    if p.username or p.password or not host: raise ValueError("invalid URL")
    netloc=host+(":"+str(p.port) if p.port else "")
    return urlunsplit((p.scheme,netloc,quote(p.path,safe="/%:@!$&'()*+,;=-._~"),quote(p.query,safe="%=&?/:@!$'()*+,;~-._"),""))

def safe_url(url):
    p = urlsplit(url)
    if p.scheme not in ("https","http") or not p.hostname or p.username or p.password:
        raise ValueError("unsupported URL")
    if p.port not in (None,80,443):
        raise ValueError("unsupported port")
    ips = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme=="https" else 80))
    if not ips or any(not ipaddress.ip_address(a[4][0]).is_global for a in ips):
        raise ValueError("non-public address")
    return p

def raw_get(url):
    p = safe_url(url)
    host = p.hostname.lower()
    with LOCK:
        lock = HOST_LOCKS.setdefault(host, Lock())
    with lock:
        if host in DENIED_HOSTS: raise PermissionError('host_denied_in_this_run')
        time.sleep(max(0, 1.5-(time.monotonic()-LAST.get(host,0))))
        try:
            with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":UA,"Accept":"text/html,text/plain,*/*;q=0.1"}),timeout=10) as r:
                raw = r.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES: raise ValueError("response too large")
                return r.status, r.headers, raw
        except HTTPError as e:
            if e.code in (401,403,429):
                DENIED_HOSTS.add(host)
            return e.code,e.headers,b""
        finally:
            LAST[host]=time.monotonic()

def allowed(url):
    p = safe_url(url)
    origin = p.scheme+"://"+p.netloc
    with LOCK:
        cached=ROBOTS.get(origin)
    if cached is None:
        target=origin+"/robots.txt"
        try:
            for _ in range(6):
                status, headers, raw=raw_get(target)
                if status in (301,302,303,307,308) and headers.get("Location"):
                    target=urljoin(target,headers["Location"])
                    continue
                break
            else:
                raise PermissionError("robots_redirect_limit")
            if status in (404,410):
                cached=(True,"robots_absent")
            elif status==200:
                body=raw.decode("utf-8-sig",errors="replace")
                if re.search(r"<(?:html|!doctype|head|body)\b",body,re.I):
                    cached=(False,"robots_unexpected_html")
                else:
                    parser=RobotFileParser()
                    parser.parse(body.splitlines())
                    delay=parser.crawl_delay(UA)
                    rate=parser.request_rate(UA)
                    # Conservative: defer sites requesting slower rates.
                    if (delay and delay>1.5) or (rate and rate.seconds/max(rate.requests,1)>1.5):
                        cached=(False,"robots_slow_rate_manual_review")
                    else:
                        cached=(parser,"robots_disallow")
            else:
                cached=(False,"robots_http_"+str(status))
        except Exception as e:
            cached=(False,"robots_fetch_error:"+type(e).__name__)
        with LOCK: ROBOTS[origin]=cached
    rule, reason=cached
    if not (rule if isinstance(rule,bool) else rule.can_fetch(UA,url)):
        raise PermissionError(reason)
    return True

def decode(raw,headers):
    charset=headers.get_content_charset()
    m=re.search(br'charset\s*=\s*["\x27]?\s*([a-zA-Z0-9_-]+)',raw[:4096],re.I)
    for enc in [charset,m.group(1).decode() if m else None,"utf-8","cp932","euc-jp"]:
        if enc:
            try: return raw.decode(enc)
            except (LookupError,UnicodeError): pass
    return raw.decode("utf-8",errors="replace")

def get_page(url):
    for _ in range(5):
        allowed(url)
        status,headers,raw=raw_get(url)
        if status in (301,302,303,307,308) and headers.get("Location"):
            url=normalize_url(urljoin(url,headers["Location"])); continue
        if status in (401,403,429): raise PermissionError("HTTP "+str(status))
        if status!=200: raise ValueError("HTTP "+str(status))
        if "html" not in headers.get_content_type(): raise ValueError("non-HTML")
        return url,decode(raw,headers)
    raise ValueError("redirect limit")

class Page(HTMLParser):
    """Keep navigation links for discovery, but exclude navigation text from evidence."""
    HIDDEN={"script","style","noscript","template"}
    CHROME={"header","footer","nav","aside"}
    BLOCK={"p","div","li","h1","h2","h3","h4","tr","td","th","section","article","br"}
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.links=[]; self.parts=[]; self.all_parts=[]; self.a=None
        self.hidden=[]; self.chrome=[]; self.feed(html)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag in self.HIDDEN: self.hidden.append(tag)
        if tag in self.CHROME: self.chrome.append(tag)
        if tag in self.BLOCK and not self.chrome: self.parts.append(" | " if tag in {"td","th"} else "\n")
        if tag=="a":
            self.a=[attrs.get("href","") or "",(attrs.get("title","") or "")+" "+(attrs.get("aria-label","") or "")]
        if tag=="img" and self.a: self.a[1]+=" "+(attrs.get("alt","") or "")
    def handle_endtag(self,tag):
        if tag in self.hidden: self.hidden.remove(tag)
        if tag in self.chrome: self.chrome.remove(tag)
        if tag in self.BLOCK and not self.chrome: self.parts.append(" | " if tag in {"td","th"} else "\n")
        if tag=="a" and self.a: self.links.append(self.a); self.a=None
    def handle_data(self,data):
        if not self.hidden:
            self.all_parts.append(data)
            if not self.chrome: self.parts.append(data)
            if self.a: self.a[1]+=" "+data
    @property
    def text(self): return "\n".join(re.sub(r"[ \t\r]+"," ",x).strip() for x in "".join(self.parts).splitlines() if x.strip())
    @property
    def all_text(self): return " ".join(self.all_parts)

STRICT_DOCTOR=re.compile(r"(?:常勤|非常勤|勤務|外来|当直)?医師\s*(?:[（(][^）)\n]{1,25}[）)])?\s*(?:を\s*)?(?:の\s*)?(?:募集|採用情報|求人情報|求人|採用募集)|(?:募集職種|募集対象|募集科目)\s*[:：]?\s*(?:常勤|非常勤)?医師|(?:募集|求人)\s*[:：]\s*(?:常勤|非常勤)?医師",re.I)
CLOSED=re.compile(r"募集(?:を|は)?(?:終了|停止|休止|締め切|締切)|現在.{0,12}募集(?:していません|しておりません|はありません|なし)|受付終了|採用予定なし|募集終了")
YEAR=re.compile(r"(?<!\d)(20\d{2})\s*(?:年(?:度)?|[./-]\d{1,2}[./-]\d{1,2})")
FILLED=re.compile(r"医師(?:の募集|枠|について)?\s*(?:は|が|を)?\s*(?:充足|定員に達|募集休止|募集停止|募集終了|募集なし|募集しておりません|募集していません)|医師.{0,12}現在.{0,8}募集.{0,8}(?:なし|ありません|おりません)")
ROLE=re.compile(r"(?:常勤|非常勤|当直|救急|勤務|専門|外来)?医師|救急医|産婦人科医|非常勤医|常勤医")
JOB_CONTEXT=re.compile(r"募集職種|募集要項|募集科目|勤務場所|勤務地|採用日|応募資格|給与|勤務時間|雇用形態|随時受付|募集中|若干名|常勤|非常勤|当直|スポット")
PATH_RECRUIT=re.compile(r"recruit|career|saiyo|saiyou|bosyu|boshu|bosh[uū]|kyujin|求人|採用|募集|rec[_-]|ishijinjibu",re.I)
from job_classifier import page_evidence, integrate, classify_doctor, physician_detail
from hybrid_review import export_review_queue

def doctor_evidence(text):
    kind,evidence=classify_doctor(text)
    return evidence if kind=="doctor_candidate" else ""

def org_domain(host):
    labels=(host or "").lower().rstrip(".").split(".")
    # Only common well-understood suffixes; unknown suffixes require review.
    if len(labels)>=3 and ".".join(labels[-2:]) in {"co.jp","or.jp","ne.jp","ac.jp","go.jp","gr.jp"}:
        return ".".join(labels[-3:])
    if len(labels)>=2 and labels[-1] in {"com","org","net","jp"} and ".".join(labels[-2:]) not in {"co.jp","or.jp","ne.jp","ac.jp","go.jp","gr.jp","lg.jp","ad.jp","ed.jp"}:
        if labels[-2] in {"github","wordpress","blogspot","wixsite","jimdosite","amebaownd","weebly","fc2","webnode","sakura","onamae","cloudfront","azurewebsites","herokuapp","vercel","netlify"}: return None
        if labels[-1]=="jp" and len(labels)>2: return None
        return ".".join(labels[-2:])
    return None

def same_org(a,b):
    x,y=urlsplit(a).hostname,urlsplit(b).hostname
    if x==y: return True
    d=org_domain(x)
    return bool(d and d==org_domain(y))


def links(page,url):
    out={}
    for href,label in page.links:
        try: dest=normalize_url(urldefrag(urljoin(url,href.strip()))[0])
        except (ValueError,UnicodeError): continue
        p=urlsplit(dest)
        if p.scheme not in ("http","https") or not p.hostname: continue
        if not (RECRUIT.search(label+" "+unquote(p.path)) or PATH_RECRUIT.search(unquote(p.path)) or (PATH_RECRUIT.search(unquote(url)) and (ROLE.search(label) or re.search(r"doctor|physician",p.path,re.I)))): continue
        score=4 if STRICT_DOCTOR.search(label) else 2 if RECRUIT.search(label) else 1
        if physician_detail(dest): score+=8
        if re.search(r"医師人事|法人.*採用|グループ.*採用|医師採用サイト",label): score+=7
        if re.search(r"看護師|看護部|介護|ボランティア",label) and not ROLE.search(label): score-=5
        if re.search(r"医師|doctor",label,re.I) and not EXCLUDE.search(label): score+=2
        out[dest]=max(score,out.get(dest,0))
    return sorted(out,key=lambda x:(-out[x],x))

def approved_group_urls(f,home):
    """Only pre-reviewed official links, never arbitrary job boards.
    Registry is separate from evaluation labels; each entry has a source URL.
    """
    from pathlib import Path
    path=Path("validation/official_group_links.csv")
    if not path.exists(): return []
    with path.open(encoding="utf-8-sig",newline="") as file:
        rows=list(csv.DictReader(file))
    return [normalize_url(row["recruitment_url"]) for row in rows if row["facility_id"]==f["facility_id"] and row["source_url"] and same_org(row["source_url"],home)]

def rediscovery_leads(f):
    from urllib.parse import urlencode
    q=f.get("name","")+" "+f.get("address","")+" 公式 医療機関"
    return "https://www.google.com/search?"+urlencode({"q":q})

def discover(f):
    start=time.monotonic()
    result=dict(facility_id=f["facility_id"],input_url=f["website"],resolved_url=None,status="not_found",candidates=[],error_detail=None)
    pages=[]
    incomplete=False
    critical_incomplete=False
    try:
        initial=normalize_url(f["website"])
        try:
            url,html=get_page(initial)
        except ValueError as e:
            # Only retry a same-origin root for missing paths, never after denial.
            p=urlsplit(initial)
            if str(e)!="HTTP 404" or p.path in ("","/"): raise
            url,html=get_page(urlunsplit((p.scheme,p.netloc,"/","","")))
        result["resolved_url"]=url
        page=Page(html)
        if DENY.search(page.all_text):
            DENIED_HOSTS.add(urlsplit(url).hostname.lower())
            raise PermissionError("possible usage restriction")
        approved=set(approved_group_urls(f,url))
        queue=[url]+sorted(approved)+links(page,url)[:8]
        seen=set()
        while queue and len(seen)<12:
            queue.sort(key=lambda u: (u!=url,not physician_detail(u)))
            target=queue.pop(0)
            if target in seen: continue
            seen.add(target)
            if target==url: current=page; final=url
            else:
                # External recruitment hosts and PDF links are recorded for manual review only.
                if (not same_org(target,url) and target not in approved) or urlsplit(target).path.lower().endswith(".pdf"):
                    result["candidates"].append(dict(url=target,evidence="",kind="manual_review")); continue
                try:
                    final,body=get_page(target)
                    if not same_org(final,url) and not any(same_org(final,a) for a in approved):
                        result["candidates"].append(dict(url=final,evidence="",kind="manual_review")); continue
                    current=Page(body)
                    if DENY.search(current.all_text):
                        DENIED_HOSTS.add(urlsplit(final).hostname.lower())
                        raise PermissionError("possible usage restriction")
                except PermissionError as e:
                    result["candidates"].append(dict(url=target,evidence="",kind="unverified",error=str(e)[:180]))
                    if urlsplit(target).hostname==urlsplit(url).hostname: break
                    continue
                except Exception as e:
                    result["candidates"].append(dict(url=target,evidence="",kind="unverified",error=str(e)[:180])); continue
            evidence=page_evidence(current.text,final)
            evidence.update(url=final,scope="group_or_facility_unverified" if urlsplit(final).hostname!=urlsplit(url).hostname else "facility_or_group_unverified")
            pages.append(evidence)
            if evidence.get("review_context"):
                result.setdefault("ai_context",[]).append(dict(url=final,text=evidence["review_context"],scope=evidence["scope"]))
            kind={"active":"doctor_candidate","review":"manual_review","closed":"historical_or_closed","historical":"historical_or_closed","excluded":"recruitment_candidate"}[evidence["page_decision"]]
            if evidence["signals"] or (target!=url and evidence["recruitment_page"] and not re.search(r"/(?:dr[_-]?staff|staff|profile|members?)(?:[./_-]|$)",urlsplit(final).path,re.I)):
                result["candidates"].append(dict(url=final,kind=kind,evidence=evidence["signals"][0]["text"] if evidence["signals"] else "",scope=evidence["scope"],page_decision=evidence["page_decision"],signals=evidence["signals"],physician_closure=evidence["physician_closure"]))
            if target!=url:
                queue.extend(x for x in links(current,final)[:5] if x not in seen)
        missing=[x["url"] for x in result["candidates"] if x["kind"] in ("unverified","manual_review") and not x.get("evidence")]
        missing.extend(u for u in queue if u not in seen)
        incomplete=bool(missing)
        critical_incomplete=any(physician_detail(u) for u in missing)
        result["candidates"]=list({(x["url"],x["kind"]):x for x in result["candidates"]}.values())
        verdict=integrate(pages,incomplete,critical_incomplete)
        if verdict["decision"]=="active_candidate":
            result["status"]="doctor_candidate"
        elif any(x["kind"] in ("doctor_candidate","recruitment_candidate","historical_or_closed") or (x["kind"]=="manual_review" and x.get("evidence")) for x in result["candidates"]):
            result["status"]="recruitment_candidate"
    except PermissionError as e:
        result["status"]="blocked"; result["error_detail"]=str(e)[:200]
    except Exception as e:
        result["status"]="error"; result["error_detail"]=str(e)[:200]
    verdict=integrate(pages,incomplete or result["status"] in ("blocked","error"),critical_incomplete)
    result["job_decision"]=verdict["decision"]
    result["decision_reason"]=verdict["reason"]
    result["review_type"]=verdict["review_type"]
    result["candidates"].append(dict(url=result["resolved_url"] or result["input_url"],kind="facility_decision",**verdict))
    if result["status"] in ("blocked","error","not_found"):
        result["candidates"].append(dict(url=rediscovery_leads(f),kind="official_search_lead",evidence="",scope="unverified_manual_only"))
    result["elapsed_ms"]=round((time.monotonic()-start)*1000)
    result["checked_at"]=datetime.now(timezone.utc).isoformat()
    return result

def api(path,params=None,body=None):
    base=os.environ["SUPABASE_URL"].rstrip("/")
    if base!="https://fwhzstchvkkjhqiyyfpj.supabase.co": raise ValueError("wrong project")
    key=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    headers={"apikey":key,"Content-Type":"application/json","Prefer":"resolution=merge-duplicates,return=minimal"}
    if not key.startswith("sb_secret_"): headers["Authorization"]="Bearer "+key
    req=Request(base+"/rest/v1/"+path+("?" + urlencode(params) if params else ""),headers=headers,data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None)
    try:
        with build_opener(NoRedirect()).open(req,timeout=30) as r:
            data=r.read(); return json.loads(data) if data else None
    except HTTPError as e:
        detail=e.read(2000).decode("utf-8",errors="replace").replace(key,"[REDACTED]")
        raise RuntimeError(f"Supabase {path}: HTTP {e.code}: {detail}") from None

def sample():
    baseline="caf5304c-a4cd-5cd1-a12d-a58f0f57e5e1"
    previous=api("discovery_results",{"select":"facility_id,status","run_id":"eq."+baseline,"order":"facility_id","limit":1000})
    assert len(previous)==100 and len({r["facility_id"] for r in previous})==100
    selected=[]
    if os.environ.get("MEDISCOPE_COHORT","development")=="holdout":
        with open("validation/holdout_ids.csv",encoding="utf-8") as f:
            cohort=list(csv.DictReader(f))
        assert len(cohort)==100 and len({r["facility_id"] for r in cohort})==100
        assert not {r["facility_id"] for r in cohort}&{r["facility_id"] for r in previous}
        previous=cohort
    for i in range(0,len(previous),20):
        ids=[r["facility_id"] for r in previous[i:i+20]]
        rows=api("facilities",{"select":"facility_id,website,name,address,prefecture,facility_type","facility_id":"in.("+",".join('"'+x.replace('"','\\"')+'"' for x in ids)+")","limit":100})
        selected.extend(rows)
    assert {r["facility_id"] for r in selected}=={r["facility_id"] for r in previous}
    return sorted(selected,key=lambda x:x["facility_id"])

def main():
    from collections import Counter
    start=time.monotonic()
    started_at=datetime.now(timezone.utc).isoformat()
    rows=sample()
    with open("blind_review.csv","w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["facility_id","name","prefecture","facility_type","address","website","official_site_status","verified_official_url","recruitment_page_status","recruitment_urls","doctor_job_status","facility_attribution","doctor_job_urls","evidence_excerpt","checked_at_jst","notes"])
        for r in rows: w.writerow([r.get(k,"") for k in ("facility_id","name","prefecture","facility_type","address","website")]+[""]*10)
    assert len(rows)==100 and len({r["facility_id"] for r in rows})==100
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(discover,rows))
    export_review_queue(results,rows)
    for r in results: r.pop("ai_context",None)
    elapsed=round(time.monotonic()-start,2)
    with open("pilot_results.json","w",encoding="utf-8") as f: json.dump(results,f,ensure_ascii=False,indent=2)
    with open("pilot_review.csv","w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["facility_id","input_url","status","job_decision","decision_reason","review_type","candidate_urls","manual_truth","manual_notes"])
        for r in results: w.writerow([r["facility_id"],r["input_url"],r["status"],r["job_decision"],r["decision_reason"],r["review_type"]," | ".join(c["url"] for c in r["candidates"]),"",""])
    summary={"facilities":len(results),"status_counts":dict(Counter(r["status"] for r in results)),"elapsed_seconds":elapsed,"mean_facility_seconds":round(sum(r["elapsed_ms"] for r in results)/100000,2),"baseline_run_id":"caf5304c-a4cd-5cd1-a12d-a58f0f57e5e1","engine_version":"0.7","cohort":os.environ.get("MEDISCOPE_COHORT","development"),"review_counts":dict(Counter(r["review_type"] for r in results if r["review_type"])),"job_decision_counts":dict(Counter(r["job_decision"] for r in results)),"precision_recall":"not measured; manual review required"}
    with open("pilot_summary.json","w",encoding="utf-8") as f: json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    run_id=str(uuid.uuid5(uuid.NAMESPACE_URL,"mediscope:"+os.environ.get("GITHUB_RUN_ID",str(uuid.uuid4()))+":"+os.environ.get("GITHUB_RUN_ATTEMPT","1")))
    run=dict(run_id=run_id,started_at=started_at,finished_at=None,sample_size=len(results),summary=summary,status="running")
    api("discovery_runs",{"on_conflict":"run_id"},[run])
    mapped=[dict(run_id=run_id,facility_id=r["facility_id"],status=r["status"],homepage_url=r["resolved_url"] or r["input_url"],candidates=r["candidates"],elapsed_ms=r["elapsed_ms"],error=r["error_detail"],checked_at=r["checked_at"]) for r in results]
    for i in range(0,len(mapped),20): api("discovery_results",{"on_conflict":"run_id,facility_id"},mapped[i:i+20])
    run.update(finished_at=datetime.now(timezone.utc).isoformat(),status="completed")
    api("discovery_runs",{"on_conflict":"run_id"},[run])
if __name__=="__main__": main()
