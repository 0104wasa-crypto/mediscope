"""Mediscope pilot: bounded public-site discovery, no job-board scraping."""
import collections
import concurrent.futures
import datetime
import hashlib
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.parse as U
import urllib.request as R
import urllib.error
import urllib.robotparser
import uuid
from html.parser import HTMLParser

AGENT = "MediscopeResearch/0.1"
MAX_BYTES = 2_000_000
LOCK = threading.Lock()
HOST_LOCKS = {}
ROBOTS = {}
STOPPED = set()
RECRUIT = re.compile(r"採用|求人|募集|リクルート|recruit|career|employment|job", re.I)
DOCTOR = re.compile(r"(?<!歯科)医師|ドクター|doctor|physician", re.I)
NEGATIVE = re.compile(r"医師.{0,20}(募集しておりません|募集はありません|募集終了|募集を終了|募集なし)")
CONDITIONS = re.compile(r"勤務|給与|年俸|日給|応募|常勤|非常勤|募集要項")
EXCLUDED = re.compile(r"看護師|薬剤師|医療事務|介護士|歯科医師")
REFUSE = re.compile(r"(人材紹介|紹介会社|紹介業者).{0,45}(お断り|ご遠慮|受け付けておりません)")
# External recruitment providers require individual review; never follow automatically.

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.text, self.anchor = [], [], None
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script","style","noscript"):
            self.skip += 1
        if tag == "a" and not self.skip:
            self.anchor = [dict(attrs).get("href") or "", ""]
            self.anchor[1] += dict(attrs).get("title") or ""
        if tag == "img" and self.anchor is not None:
            self.anchor[1] += dict(attrs).get("alt") or ""
    def handle_endtag(self, tag):
        if tag in ("script","style","noscript"):
            self.skip = max(0,self.skip-1)
        if tag == "a" and self.anchor is not None:
            self.links.append(tuple(self.anchor))
            self.anchor = None
        if tag in ("p","div","li","h1","h2","h3","br","tr"):
            self.text.append("\n")
    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)
            if self.anchor is not None:
                self.anchor[1] += data

def checked_url(url):
    q = U.urlsplit(url)
    if q.scheme not in ("http","https") or not q.hostname or q.username or q.password or q.port not in (None,80,443):
        raise ValueError("unsafe URL")
    for addr in socket.getaddrinfo(q.hostname, q.port or (443 if q.scheme=="https" else 80),type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(addr[4][0]).is_global:
            raise ValueError("non-public address")
    return U.urlunsplit((q.scheme,q.netloc,q.path or "/",q.query,""))

class NoRedirect(R.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

OPENER = R.build_opener(R.ProxyHandler({}),NoRedirect())

def fetch_once(url):
    url=checked_url(url)
    host=U.urlsplit(url).hostname
    with LOCK:
        lock=HOST_LOCKS.setdefault(host,threading.Lock())
    with lock:
        if host in STOPPED:
            raise ValueError("domain access stopped")
        try:
            req=R.Request(url,headers={"User-Agent":AGENT,"Accept":"text/html,text/plain,application/xhtml+xml"})
            with OPENER.open(req,timeout=7) as res:
                raw=res.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES:
                    raise ValueError("response too large")
                charset=res.headers.get_content_charset()
                return raw,charset,res.headers.get_content_type()
        except urllib.error.HTTPError as exc:
            if exc.code in (403,429):
                STOPPED.add(host)
            raise
        finally:
            time.sleep(1)

def robots_allowed(url):
    q=U.urlsplit(url)
    origin=q.scheme+"://"+q.netloc
    with LOCK:
        cached=ROBOTS.get(origin)
    if cached is None:
        try:
            raw,_,_=fetch_once(origin+"/robots.txt")
            rp=urllib.robotparser.RobotFileParser()
            rp.parse(raw.decode("utf-8","replace").splitlines())
            cached=rp
        except urllib.error.HTTPError as e:
            cached=True if e.code in (404,410) else False
        except Exception:
            cached=False
        with LOCK:
            ROBOTS[origin]=cached
    return cached if isinstance(cached,bool) else cached.can_fetch(AGENT,url)

def fetch(url):
    for _ in range(4):
        url=checked_url(url)
        if not robots_allowed(url):
            raise ValueError("robots unavailable or disallowed")
        try:
            raw,charset,kind=fetch_once(url)
        except urllib.error.HTTPError as e:
            if e.code in (301,302,303,307,308) and e.headers.get("Location"):
                url=U.urljoin(url,e.headers["Location"])
                continue
            raise
        if kind not in ("text/html","application/xhtml+xml"):
            raise ValueError("non-HTML: "+kind)
        encodings=[charset,"utf-8","cp932","euc_jp"]
        for enc in encodings:
            if enc:
                try:
                    html=raw.decode(enc)
                    break
                except (UnicodeError,LookupError):
                    pass
        else:
            html=raw.decode("utf-8","replace")
        page=Page()
        page.feed(html)
        return url,page
    raise ValueError("redirect limit")

def classify(page):
    lines=[" ".join(x.split()) for x in "".join(page.text).splitlines()]
    for i,line in enumerate(lines):
        if not DOCTOR.search(line) or NEGATIVE.search(line):
            continue
        if RECRUIT.search(line) and CONDITIONS.search(line):
            return "doctor_recruitment_candidate",line[:240]
        near=" ".join(lines[max(0,i-1):i+3])
        if RECRUIT.search(near) and CONDITIONS.search(near):
            return "doctor_recruitment_candidate",near[:240]
    return "recruitment_page_candidate",""

def ranked_links(page,url):
    host=U.urlsplit(url).hostname
    found={}
    for href,label in page.links:
        if not href or href.startswith(("#","mailto:","tel:","javascript:")):
            continue
        target=U.urldefrag(U.urljoin(url,href))[0]
        try:
            q=U.urlsplit(target)
            if q.scheme not in ("http","https") or not q.hostname or q.username or q.password:
                continue
        except ValueError:
            continue
        hint=label+" "+U.unquote(q.path)
        if not RECRUIT.search(hint):
            continue
        score=2+4*bool(DOCTOR.search(hint))-bool(EXCLUDED.search(hint) and not DOCTOR.search(hint))
        item={"url":target,"label":label[:160],"score":score,"external":q.hostname!=host}
        if target not in found or found[target]["score"]<score:
            found[target]=item
    return sorted(found.values(),key=lambda x:(-x["score"],x["url"]))

def discover(f):
    t=time.monotonic()
    result={"facility_id":f["facility_id"],"status":"error","homepage_url":None,"candidates":[],"error":None}
    try:
        home,page=fetch(f["website"])
        result["homepage_url"]=home
        links=ranked_links(page,home)
        seen={home}
        candidates=[]
        state,evidence=classify(page)
        if state=="doctor_recruitment_candidate":
            candidates.append({"url":home,"state":state,"evidence":evidence})
        # At most four HTML candidate requests; depth two.
        queue=list(links)
        visits=0
        while queue and visits<4:
            item=queue.pop(0)
            u=item["url"]
            if u in seen:
                continue
            seen.add(u)
            if item["external"] or U.urlsplit(u).hostname!=U.urlsplit(home).hostname:
                candidates.append({"url":u,"state":"external_review","label":item["label"]})
                continue
            if U.urlsplit(u).path.lower().endswith(".pdf"):
                candidates.append({"url":u,"state":"pdf_review","label":item["label"]})
                continue
            visits+=1
            try:
                actual,p=fetch(u)
                if U.urlsplit(actual).hostname!=U.urlsplit(home).hostname:
                    candidates.append({"url":actual,"state":"external_review"})
                    continue
                state,evidence=classify(p)
                candidates.append({"url":actual,"state":state,"evidence":evidence,
                    "agency_refusal_candidate":next((x.group(0) for x in REFUSE.finditer("".join(p.text))),None)})
                queue=sorted(queue+ranked_links(p,actual),key=lambda x:-x["score"])
            except Exception as exc:
                candidates.append({"url":u,"state":"fetch_error","error":str(exc)[:180]})
        result["candidates"]=candidates[:20]
        states={c["state"] for c in candidates}
        result["status"]="doctor_candidate" if "doctor_recruitment_candidate" in states else "recruitment_candidate" if "recruitment_page_candidate" in states else "review_required" if candidates or links else "not_found"
    except Exception as exc:
        result["error"]=str(exc)[:240]
    result["elapsed_ms"]=round((time.monotonic()-t)*1000)
    return result

def api(path,method="GET",payload=None):
    base=os.environ["SUPABASE_URL"].rstrip("/")
    key=os.environ["SUPABASE_SECRET_KEY"]
    headers={"apikey":key,"Content-Type":"application/json","Prefer":"return=minimal"}
    if not key.startswith("sb_secret_"):
        headers["Authorization"]="Bearer "+key
    req=R.Request(base+"/rest/v1/"+path,method=method,headers=headers,
                  data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode())
    with R.urlopen(req,timeout=30) as res:
        raw=res.read()
        return json.loads(raw) if raw else None

def sample():
    chosen=[]
    for pref in ("東京都","神奈川県","埼玉県","千葉県"):
        for kind,n in (("hospital",10),("clinic",15)):
            rows=[]
            offset=0
            while True:
                query=U.urlencode({"select":"facility_id,website","prefecture":"eq."+pref,
                    "facility_type":"eq."+kind,"website_url_valid":"eq.true",
                    "order":"facility_id.asc","limit":1000,"offset":offset})
                batch=api("facilities?"+query)
                rows.extend(batch)
                if len(batch)<1000:
                    break
                offset+=len(batch)
            rows.sort(key=lambda r:hashlib.sha256(("mediscope-pilot-v1:"+r["facility_id"]).encode()).digest())
            if len(rows)<n:
                raise RuntimeError("insufficient sample")
            chosen.extend(rows[:n])
    return chosen

def main():
    rows=sample()
    assert len(rows)==100 and len({r["facility_id"] for r in rows})==100
    run_id=str(uuid.uuid4())
    api("discovery_runs","POST",{"run_id":run_id,"sample_size":100})
    started=time.monotonic()
    counts=collections.Counter()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for result in pool.map(discover,rows):
                api("discovery_results","POST",dict(result,run_id=run_id))
                counts[result["status"]]+=1
        status="complete"
    except Exception:
        status="failed"
        raise
    finally:
        summary={"counts":dict(counts),"elapsed_seconds":round(time.monotonic()-started,2)}
        api("discovery_runs?run_id=eq."+run_id,"PATCH",{"status":status,"summary":summary,"finished_at":datetime.datetime.now(datetime.timezone.utc).isoformat()})
        print(json.dumps({"run_id":run_id,**summary},ensure_ascii=False))

if __name__=="__main__":
    main()
