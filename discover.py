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

UA = "MediscopePilot/0.3"
RECRUIT = re.compile(r"採用|求人|募集|リクルート|recruit|career|employment", re.I)
DOCTOR = re.compile(r"医師募集|医師採用|医師求人|医師.{0,20}(?:募集|採用|求人)|(?:募集|採用).{0,12}医師|doctor.{0,12}(?:recruit|job)", re.I)
EXCLUDE = re.compile(r"歯科医師|研修医|初期研修|専攻医|医師事務|医師補助")
DENY = re.compile(r"スクレイピング.{0,30}(?:禁止|お断り)|自動.{0,15}(?:取得|収集).{0,20}禁止|無断.{0,12}(?:転載|複製).{0,12}禁止")
MAX_BYTES = 1500000
LOCK = Lock()
HOST_LOCKS = {}
LAST = {}
ROBOTS = {}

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
        time.sleep(max(0, 1.5-(time.monotonic()-LAST.get(host,0))))
        try:
            with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":UA,"Accept":"text/html,text/plain,*/*;q=0.1"}),timeout=10) as r:
                raw = r.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES: raise ValueError("response too large")
                return r.status, r.headers, raw
        except HTTPError as e:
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
        if tag in self.BLOCK and not self.chrome: self.parts.append("\n")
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
PATH_RECRUIT=re.compile(r"recruit|career|saiyo|saiyou|bosyu|bosh[uū]|kyujin|求人|採用|募集|rec[_-]|staff",re.I)
def classify_doctor(text,today=None,url=""):
    year=(today or datetime.now(timezone.utc)).year
    stale=[]; live=[]; uncertain=[]
    lines=[x.strip(" |") for x in text.splitlines() if x.strip(" |")]
    context=bool(RECRUIT.search(text) or PATH_RECRUIT.search(unquote(url)))
    clean_text=EXCLUDE.sub(" ",text)
    filled=FILLED.search(clean_text)
    if filled:
        return "historical_or_closed",filled.group(0)
    for n,line in enumerate(lines):
        clean=EXCLUDE.sub(" ",line)
        # Table cells stay together, headings can be followed by nearby job fields.
        window=" ".join(lines[max(0,n-1):n+3])
        role=ROLE.search(clean)
        explicit=STRICT_DOCTOR.search(clean)
        structured=role and context and JOB_CONTEXT.search(window) and (PATH_RECRUIT.search(unquote(url)) or re.search(r"募集職種|募集要項|募集科目|勤務場所|勤務地|随時受付|募集中",window)) and not re.search(r"医師紹介|担当医師|医師一覧|医師会|医師監修|医師しか採用",clean)
        if not (explicit or structured): continue
        evidence=clean[:240]
        years=[int(x) for x in YEAR.findall(clean)]
        if CLOSED.search(clean) or (years and max(years)<year-1):
            stale.append(evidence)
        elif re.search(r"問い合わせ|お問い合わせ|詳細は.{0,10}連絡",clean) and not re.search(r"募集中|募集します|募集しています|募集要項",clean):
            uncertain.append(evidence)
        elif re.search(r"医師紹介|医師事務|医師補助",clean) and not re.search(r"医師\s*を\s*募集|医師募集|医師求人",clean):
            continue
        else:
            live.append(evidence)
    if live and (stale or CLOSED.search(clean_text)):
        return "manual_review",live[0]
    if live: return "doctor_candidate",live[0]
    if stale: return "historical_or_closed",stale[0]
    if uncertain: return "manual_review",uncertain[0]
    return "recruitment_candidate",""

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
        if re.search(r"医師|doctor",label,re.I) and not EXCLUDE.search(label): score+=2
        out[dest]=max(score,out.get(dest,0))
    return sorted(out,key=lambda x:(-out[x],x))

def rediscovery_leads(f):
    from urllib.parse import urlencode
    q=f.get("name","")+" "+f.get("address","")+" 公式 医療機関"
    return "https://www.google.com/search?"+urlencode({"q":q})

def discover(f):
    start=time.monotonic()
    result=dict(facility_id=f["facility_id"],input_url=f["website"],resolved_url=None,status="not_found",candidates=[],error_detail=None)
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
        if DENY.search(page.all_text): raise PermissionError("possible usage restriction")
        queue=[url]+links(page,url)[:8]
        seen=set()
        while queue and len(seen)<12:
            target=queue.pop(0)
            if target in seen: continue
            seen.add(target)
            if target==url: current=page; final=url
            else:
                # External recruitment hosts and PDF links are recorded for manual review only.
                if not same_org(target,url) or urlsplit(target).path.lower().endswith(".pdf"):
                    result["candidates"].append(dict(url=target,evidence="",kind="manual_review")); continue
                try:
                    final,body=get_page(target)
                    current=Page(body)
                    if DENY.search(current.all_text): raise PermissionError("possible usage restriction")
                except Exception as e:
                    result["candidates"].append(dict(url=target,evidence="",kind="unverified",error=str(e)[:180])); continue
            kind,evidence=classify_doctor(current.text,url=final)
            if evidence or RECRUIT.search(current.text) and (target!=url or re.search(r"(?:看護師|医療事務|スタッフ|職員).{0,8}募集",current.text)) or (target!=url and PATH_RECRUIT.search(unquote(final))):
                result["candidates"].append(dict(url=final,evidence=evidence,kind=kind,scope="group_or_facility_unverified" if urlsplit(final).hostname!=urlsplit(url).hostname else "facility_or_group_unverified"))
            if target!=url:
                queue.extend(x for x in links(current,final)[:5] if x not in seen)
        result["candidates"]=list({(x["url"],x["kind"]):x for x in result["candidates"]}.values())
        if any(x["kind"]=="doctor_candidate" for x in result["candidates"]):
            result["status"]="doctor_candidate"
        elif any(x["kind"] in ("recruitment_candidate","historical_or_closed") or (x["kind"]=="manual_review" and x.get("evidence")) for x in result["candidates"]):
            result["status"]="recruitment_candidate"
    except PermissionError as e:
        result["status"]="blocked"; result["error_detail"]=str(e)[:200]
    except Exception as e:
        result["status"]="error"; result["error_detail"]=str(e)[:200]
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
    for i in range(0,len(previous),20):
        ids=[r["facility_id"] for r in previous[i:i+20]]
        rows=api("facilities",{"select":"facility_id,website,name,address","facility_id":"in.("+",".join('"'+x.replace('"','\\"')+'"' for x in ids)+")","limit":100})
        selected.extend(rows)
    assert {r["facility_id"] for r in selected}=={r["facility_id"] for r in previous}
    return sorted(selected,key=lambda x:x["facility_id"])

def main():
    from collections import Counter
    start=time.monotonic()
    started_at=datetime.now(timezone.utc).isoformat()
    rows=sample()
    assert len(rows)==100 and len({r["facility_id"] for r in rows})==100
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(discover,rows))
    elapsed=round(time.monotonic()-start,2)
    with open("pilot_results.json","w",encoding="utf-8") as f: json.dump(results,f,ensure_ascii=False,indent=2)
    with open("pilot_review.csv","w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["facility_id","input_url","status","candidate_urls","manual_truth","manual_notes"])
        for r in results: w.writerow([r["facility_id"],r["input_url"],r["status"]," | ".join(c["url"] for c in r["candidates"]),"",""])
    summary={"facilities":len(results),"status_counts":dict(Counter(r["status"] for r in results)),"elapsed_seconds":elapsed,"mean_facility_seconds":round(sum(r["elapsed_ms"] for r in results)/100000,2),"baseline_run_id":"caf5304c-a4cd-5cd1-a12d-a58f0f57e5e1","engine_version":"0.3","precision_recall":"not measured; manual review required"}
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
()*+,;~-._"),""))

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
        time.sleep(max(0, 1.5-(time.monotonic()-LAST.get(host,0))))
        try:
            with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":UA,"Accept":"text/html,text/plain,*/*;q=0.1"}),timeout=10) as r:
                raw = r.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES: raise ValueError("response too large")
                return r.status, r.headers, raw
        except HTTPError as e:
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
            url=urljoin(url,headers["Location"]); continue
        if status in (401,403,429): raise PermissionError("HTTP "+str(status))
        if status!=200: raise ValueError("HTTP "+str(status))
        if "html" not in headers.get_content_type(): raise ValueError("non-HTML")
        return url,decode(raw,headers)
    raise ValueError("redirect limit")

class Page(HTMLParser):
    """Keep navigation links for discovery, but exclude navigation text from evidence."""
    HIDDEN={"script","style","noscript","template"}
    CHROME={"header","footer","nav","aside"}
    BLOCK={"p","div","li","h1","h2","h3","h4","tr","td","section","article","br"}
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.links=[]; self.parts=[]; self.all_parts=[]; self.a=None
        self.hidden=[]; self.chrome=[]; self.feed(html)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag in self.HIDDEN: self.hidden.append(tag)
        if tag in self.CHROME: self.chrome.append(tag)
        if tag in self.BLOCK and not self.chrome: self.parts.append("\n")
        if tag=="a":
            self.a=[attrs.get("href","") or "",(attrs.get("title","") or "")+" "+(attrs.get("aria-label","") or "")]
        if tag=="img" and self.a: self.a[1]+=" "+(attrs.get("alt","") or "")
    def handle_endtag(self,tag):
        if tag in self.hidden: self.hidden.remove(tag)
        if tag in self.chrome: self.chrome.remove(tag)
        if tag in self.BLOCK and not self.chrome: self.parts.append("\n")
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
def classify_doctor(text, today=None):
    year=(today or datetime.now(timezone.utc)).year
    stale=[]; live=[]
    for line in text.splitlines():
        clean=EXCLUDE.sub(" ",line)
        if not STRICT_DOCTOR.search(clean): continue
        evidence=clean[:240]
        years=[int(x) for x in YEAR.findall(clean)]
        if CLOSED.search(clean) or (years and max(years)<year-1):
            stale.append(evidence)
        elif re.search(r"医師紹介|医師事務|医師補助",clean) and not re.search(r"医師\s*を\s*募集|医師募集|医師求人",clean):
            continue
        else:
            live.append(evidence)
    if live and stale: return "manual_review",live[0]
    if live and CLOSED.search(text): return "manual_review",live[0]
    if live: return "doctor_candidate",live[0]
    if stale: return "historical_or_closed",stale[0]
    return "recruitment_candidate",""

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
        dest=urldefrag(urljoin(url,href.strip()))[0]
        p=urlsplit(dest)
        if p.scheme not in ("http","https") or not p.hostname: continue
        if not RECRUIT.search(label+" "+p.path): continue
        score=4 if STRICT_DOCTOR.search(label) else 2 if RECRUIT.search(label) else 1
        if re.search(r"医師|doctor",label,re.I) and not EXCLUDE.search(label): score+=2
        out[dest]=max(score,out.get(dest,0))
    return sorted(out,key=lambda x:(-out[x],x))

def discover(f):
    start=time.monotonic()
    result=dict(facility_id=f["facility_id"],input_url=f["website"],resolved_url=None,status="not_found",candidates=[],error_detail=None)
    try:
        url,html=get_page(f["website"]); result["resolved_url"]=url
        page=Page(html)
        if DENY.search(page.all_text): raise PermissionError("possible usage restriction")
        queue=[url]+links(page,url)[:5]
        seen=set()
        while queue and len(seen)<6:
            target=queue.pop(0)
            if target in seen: continue
            seen.add(target)
            if target==url: current=page; final=url
            else:
                # External recruitment hosts and PDF links are recorded for manual review only.
                if not same_org(target,url) or urlsplit(target).path.lower().endswith(".pdf"):
                    result["candidates"].append(dict(url=target,evidence="",kind="manual_review")); continue
                try:
                    final,body=get_page(target)
                    current=Page(body)
                    if DENY.search(current.all_text): raise PermissionError("possible usage restriction")
                except Exception as e:
                    result["candidates"].append(dict(url=target,evidence="",kind="unverified",error=str(e)[:180])); continue
            kind,evidence=classify_doctor(current.text)
            if evidence or target!=url:
                result["candidates"].append(dict(url=final,evidence=evidence,kind=kind,scope="facility_unverified" if urlsplit(final).hostname!=urlsplit(url).hostname else "facility_or_group_unverified"))
            if target!=url:
                queue.extend(x for x in links(current,final)[:3] if x not in seen)
        result["candidates"]=list({(x["url"],x["kind"]):x for x in result["candidates"]}.values())
        if any(x["kind"]=="doctor_candidate" for x in result["candidates"]):
            result["status"]="doctor_candidate"
        elif result["candidates"]:
            result["status"]="recruitment_candidate"
    except PermissionError as e:
        result["status"]="blocked"; result["error_detail"]=str(e)[:200]
    except Exception as e:
        result["status"]="error"; result["error_detail"]=str(e)[:200]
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
    for i in range(0,len(previous),20):
        ids=[r["facility_id"] for r in previous[i:i+20]]
        rows=api("facilities",{"select":"facility_id,website","facility_id":"in.("+",".join('"'+x.replace('"','\\"')+'"' for x in ids)+")","limit":100})
        selected.extend(rows)
    assert {r["facility_id"] for r in selected}=={r["facility_id"] for r in previous}
    return sorted(selected,key=lambda x:x["facility_id"])

def main():
    from collections import Counter
    start=time.monotonic()
    started_at=datetime.now(timezone.utc).isoformat()
    rows=sample()
    assert len(rows)==100 and len({r["facility_id"] for r in rows})==100
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(discover,rows))
    elapsed=round(time.monotonic()-start,2)
    with open("pilot_results.json","w",encoding="utf-8") as f: json.dump(results,f,ensure_ascii=False,indent=2)
    with open("pilot_review.csv","w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f); w.writerow(["facility_id","input_url","status","candidate_urls","manual_truth","manual_notes"])
        for r in results: w.writerow([r["facility_id"],r["input_url"],r["status"]," | ".join(c["url"] for c in r["candidates"]),"",""])
    summary={"facilities":len(results),"status_counts":dict(Counter(r["status"] for r in results)),"elapsed_seconds":elapsed,"mean_facility_seconds":round(sum(r["elapsed_ms"] for r in results)/100000,2),"baseline_run_id":"caf5304c-a4cd-5cd1-a12d-a58f0f57e5e1","engine_version":"0.2","precision_recall":"not measured; manual review required"}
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
