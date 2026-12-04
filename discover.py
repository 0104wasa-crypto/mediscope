"""Mediscope pilot: bounded public-site discovery, not a vacancy verifier."""
import csv, json, os, re, time, socket, ipaddress, random, uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit, urljoin, urldefrag, urlencode
from urllib.robotparser import RobotFileParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from html.parser import HTMLParser
from threading import Lock

UA = "MediscopePilot/0.1"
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
        status, headers, raw=raw_get(origin+"/robots.txt")
        if status in (404,410):
            cached=True
        elif status==200:
            parser=RobotFileParser()
            parser.parse(raw.decode("utf-8",errors="replace").splitlines())
            cached=parser if not parser.crawl_delay(UA) or parser.crawl_delay(UA)<=1.5 else False
        else:
            cached=False
        with LOCK: ROBOTS[origin]=cached
    return cached if isinstance(cached,bool) else cached.can_fetch(UA,url)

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
        if not allowed(url): raise PermissionError("robots unavailable/disallowed")
        status,headers,raw=raw_get(url)
        if status in (301,302,303,307,308) and headers.get("Location"):
            url=urljoin(url,headers["Location"]); continue
        if status in (401,403,429): raise PermissionError("HTTP "+str(status))
        if status!=200: raise ValueError("HTTP "+str(status))
        if "html" not in headers.get_content_type(): raise ValueError("non-HTML")
        return url,decode(raw,headers)
    raise ValueError("redirect limit")

class Page(HTMLParser):
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.links=[]; self.parts=[]; self.a=None; self.skip=0
        self.feed(html)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag in ("script","style"): self.skip+=1
        if tag=="a":
            self.a=[attrs.get("href",""),attrs.get("title","")+" "+attrs.get("aria-label","")]
        if tag=="img" and self.a: self.a[1]+=" "+attrs.get("alt","")
    def handle_endtag(self,tag):
        if tag in ("script","style"): self.skip=max(0,self.skip-1)
        if tag=="a" and self.a: self.links.append(self.a); self.a=None
    def handle_data(self,data):
        if not self.skip:
            self.parts.append(data)
            if self.a: self.a[1]+=" "+data
    @property
    def text(self): return re.sub(r"\s+"," "," ".join(self.parts))

def doctor_evidence(text):
    clean=EXCLUDE.sub(" ",text)
    m=DOCTOR.search(clean)
    return clean[max(0,m.start()-20):m.end()+60] if m else ""

def links(page,url):
    out={}
    for href,label in page.links:
        dest=urldefrag(urljoin(url,href))[0]
        p=urlsplit(dest)
        if p.scheme not in ("http","https") or not p.hostname: continue
        if not RECRUIT.search(label+" "+p.path): continue
        score=4 if DOCTOR.search(label) else 2 if RECRUIT.search(label) else 1
        out[dest]=max(score,out.get(dest,0))
    return sorted(out,key=lambda x:(-out[x],x))

def discover(f):
    start=time.monotonic()
    result=dict(facility_id=f["facility_id"],input_url=f["website"],resolved_url=None,status="not_found",candidates=[],error_detail=None)
    try:
        url,html=get_page(f["website"]); result["resolved_url"]=url
        page=Page(html)
        if DENY.search(page.text): raise PermissionError("possible usage restriction")
        queue=[url]+links(page,url)[:5]
        seen=set()
        while queue and len(seen)<6:
            target=queue.pop(0)
            if target in seen: continue
            seen.add(target)
            if target==url: current=page; final=url
            else:
                # External recruitment hosts and PDF links are recorded for manual review only.
                if urlsplit(target).hostname!=urlsplit(url).hostname or urlsplit(target).path.lower().endswith(".pdf"):
                    result["candidates"].append(dict(url=target,evidence="",kind="manual_review")); continue
                try:
                    final,body=get_page(target)
                    current=Page(body)
                    if DENY.search(current.text): raise PermissionError("possible usage restriction")
                except Exception as e:
                    result["candidates"].append(dict(url=target,evidence="",kind="unverified",error=str(e)[:180])); continue
            evidence=doctor_evidence(current.text)
            if evidence or target!=url:
                result["candidates"].append(dict(url=final,evidence=evidence,kind="doctor_candidate" if evidence else "recruitment_candidate"))
            if target!=url:
                queue.extend(x for x in links(current,final)[:3] if x not in seen)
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
    selected=[]
    for pref in ("東京都","神奈川県","埼玉県","千葉県"):
        for kind,n in (("hospital",5),("clinic",20)):
            rows=[]; offset=0
            while True:
                batch=api("facilities",{"select":"facility_id,website","prefecture":"eq."+pref,"facility_type":"eq."+kind,"website_url_valid":"eq.true","order":"facility_id","limit":500,"offset":offset})
                rows.extend(batch)
                if len(batch)<500: break
                offset+=500
            selected.extend(random.Random(20261204).sample(rows,n))
    return selected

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
    summary={"facilities":len(results),"status_counts":dict(Counter(r["status"] for r in results)),"elapsed_seconds":elapsed,"mean_facility_seconds":round(sum(r["elapsed_ms"] for r in results)/100000,2),"precision_recall":"not measured; manual review required"}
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
