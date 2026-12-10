"""Persistent, bounded official-site inventory. Standard library only.
No guessed paths, JS execution, external requests, or vacancy publication.
Transport must enforce the existing Mediscope robots/terms/deny/rate policy.
"""
import collections, hashlib, json, re, sqlite3, gzip, unicodedata
from html.parser import HTMLParser
from urllib.parse import urlsplit,urlunsplit,urljoin,urldefrag,unquote,quote
from xml.etree import ElementTree as ET
from pathlib import Path
MAX_URLS=20000
MAX_LINKS=10000
MAX_BODY=4*1024*1024
MAX_JSON=512*1024
MAX_SITEMAP=50000
MAX_STATE_BYTES=128*1024*1024
BLOCK_PATH=re.compile(r'(?:^|/)(?:apply|entry|form|login|logout|register|reservation|reserve|contact|inquiry|cart|checkout|admin|wp-admin|wp-login|search|calendar|feed|preview)(?:/|[._-]|$)',re.I)
FILE=re.compile(r'\.(?:jpg|jpeg|png|gif|webp|svg|ico|css|js|woff2?|ttf|zip|docx?|xlsx?|pptx?|mp[34]|avi|mov|exe|csv|json|rss|atom)(?:$|/)',re.I)
JOB=re.compile(r'採用|募集|求人|recruit|career|saiyo|saiyou|kyujin|job|physician|doctor',re.I)
FORM_LABEL=re.compile(r'応募フォーム|応募する|予約|問診|お問い合わせフォーム|ログイン|会員登録')
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or ''))).strip()
def canonical(base,href):
    try:
        u=urldefrag(urljoin(base,href.strip()))[0];p=urlsplit(u)
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80,443) or len(u)>1800 or re.search(r'[\x00-\x20\\]',u):return ''
        # Preserve query/path semantics; do not collapse trailing slashes.
        path=re.sub(r'%[0-9a-fA-F]{2}',lambda m:m.group().upper(),quote(p.path or '/',safe="/%:@!$&'()*+,;=-._~"))
        if re.search(r'%(?:2F|5C|00|2E)',path,re.I) or any(x in ('.','..') for x in unquote(path).split('/')):return ''
        host=p.hostname.encode('idna').decode('ascii').lower()
        if ':' in host:host='['+host+']'
        return urlunsplit((p.scheme,host+(':'+str(p.port) if p.port else ''),path,quote(p.query,safe="%=&?/:@!$'()*+,;~-._"),''))
    except (ValueError,TypeError,AttributeError,UnicodeError):return ''
def origin(u):
    p=urlsplit(u);return p.scheme,p.hostname,p.port or (443 if p.scheme=='https' else 80)
def classify(root,u,label='',kind='html'):
    if not u:return 'invalid'
    if origin(root)!=origin(u):return 'external_review'
    p=urlsplit(u);prefix=urlsplit(root).path.rstrip('/')
    if p.query:return 'query_review'
    if BLOCK_PATH.search(unquote(p.path)) or FORM_LABEL.search(label):return 'interaction_review'
    if kind!='sitemap' and prefix and '.' not in prefix.rsplit('/',1)[-1] and not (p.path==prefix or p.path.startswith(prefix+'/')):return 'outside_facility_path_review'
    if FILE.search(unquote(p.path)):return 'non_document_review'
    if p.path.lower().endswith('.gz'):return 'compressed_document_review'
    if p.path.lower().endswith('.xml') and kind!='sitemap':return 'xml_review'
    return 'pending'
def priority(u,label,kind):return 200 if kind=='sitemap' else 100 if JOB.search(unquote(u)+' '+label) else 10
class HTML(HTMLParser):
    def __init__(self,html):
        super().__init__(convert_charrefs=True);self.links=[];self.anchor=None;self.json_scripts=[];self.script=None;self.script_size=0;self.overflow=False;self.base_seen=False
        self.feed(html);self.close()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='base':self.base_seen=True # external base affects resolution; defer relative links
        if tag=='a':self.anchor=[a.get('href') or '',a.get('aria-label') or a.get('title') or '']
        if tag=='img' and self.anchor:self.anchor[1]+=' '+(a.get('alt') or '')
        if tag=='link' and 'sitemap' in (a.get('rel') or '').lower().split():self.add(a.get('href') or '', 'rel=sitemap','sitemap')
        if tag=='script' and (a.get('type') or '').lower().strip()=='application/ld+json':self.script=[];self.script_size=0
    def handle_data(self,data):
        if self.anchor:self.anchor[1]+=data[:200]
        if self.script is not None:
            self.script_size+=len(data)
            if self.script_size<=MAX_JSON:self.script.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.anchor:self.add(*self.anchor,'html');self.anchor=None
        if tag=='script' and self.script is not None:
            if self.script_size<=MAX_JSON and len(self.json_scripts)<64:self.json_scripts.append(''.join(self.script))
            else:self.overflow=True
            self.script=None
    def add(self,href,label,kind):
        if len(self.links)>=MAX_LINKS:self.overflow=True;return
        if href:self.links.append((href,norm(label)[:250],kind))

def jobposting(scripts):
    """Return literal JSON objects as evidence only; no specialty inference."""
    result=[];errors=0
    for i,s in enumerate(scripts):
        try:
            obj=json.loads(s);stack=[(obj,'$')];n=0
            while stack:
                x,p=stack.pop();n+=1
                if n>10000:raise ValueError('JSON node limit')
                if isinstance(x,dict):
                    t=x.get('@type');t=[t] if isinstance(t,str) else t if isinstance(t,list) else []
                    if any(v in ('JobPosting','https://schema.org/JobPosting','http://schema.org/JobPosting') for v in t):result.append({'script_index':i,'json_path':p,'raw_object':x,'verified_vacancy':False,'auto_publish':False})
                    stack.extend((v,p+'/'+k.replace('~','~0').replace('/','~1')) for k,v in x.items() if isinstance(v,(dict,list)))
                elif isinstance(x,list):stack.extend((v,p+'/'+str(j)) for j,v in enumerate(x) if isinstance(v,(dict,list)))
        except (ValueError,TypeError,RecursionError):errors+=1
    return result,errors

def parse_sitemap(body):
    if len(body)>MAX_BODY or b'\x00' in body or re.search(br'<!\s*(?:DOCTYPE|ENTITY)',body,re.I):raise ValueError('unsafe XML')
    try:root=ET.fromstring(body)
    except ET.ParseError as e:raise ValueError('invalid sitemap XML') from e
    tag=lambda x:x.tag.rsplit('}',1)[-1]
    typ=tag(root)
    if typ not in ('urlset','sitemapindex'):raise ValueError('not sitemap')
    out=[]
    for child in root:
        if tag(child)!=('sitemap' if typ=='sitemapindex' else 'url'):continue
        loc=[x.text.strip() for x in child if tag(x)=='loc' and x.text]
        if len(loc)!=1 or not re.match(r'^https?://',loc[0],re.I):continue
        if len(out)>=MAX_SITEMAP:raise ValueError('sitemap URL limit')
        out.append((loc[0],'sitemap loc','sitemap' if typ=='sitemapindex' else 'html'))
    return out

def robots_sitemaps(body):
    return [(m.group(1).strip(),'robots Sitemap','sitemap') for m in re.finditer(r'(?im)^\s*Sitemap\s*:\s*([^#\r\n]+)',body)][:100]

class Inventory:
    def __init__(self,path):
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.executescript('''PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS facility(id TEXT PRIMARY KEY,master TEXT NOT NULL,metadata TEXT NOT NULL,stop_reason TEXT);
        CREATE TABLE IF NOT EXISTS url(fid TEXT NOT NULL,url TEXT NOT NULL,kind TEXT NOT NULL,state TEXT NOT NULL,priority INTEGER NOT NULL,reason TEXT,PRIMARY KEY(fid,url),FOREIGN KEY(fid) REFERENCES facility(id));
        CREATE TABLE IF NOT EXISTS edge(fid TEXT NOT NULL,source TEXT NOT NULL,url TEXT NOT NULL,label TEXT NOT NULL,kind TEXT NOT NULL,observed_at TEXT NOT NULL,PRIMARY KEY(fid,source,url,label,kind,observed_at));
        CREATE TABLE IF NOT EXISTS snapshot(fid TEXT NOT NULL,url TEXT NOT NULL,checked_at TEXT NOT NULL,content_type TEXT NOT NULL,sha256 TEXT NOT NULL,body_gzip BLOB NOT NULL,PRIMARY KEY(fid,url,checked_at));
        CREATE TABLE IF NOT EXISTS structured(fid TEXT NOT NULL,url TEXT NOT NULL,checked_at TEXT NOT NULL,record TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS issue(fid TEXT NOT NULL,url TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(fid,url,reason));
        CREATE INDEX IF NOT EXISTS pending_idx ON url(fid,state,priority DESC,url);''')
        # No blind retries after interrupted requests. Remaining unstarted URLs survive.
        with self.db:self.db.execute("UPDATE url SET state='interrupted_review',reason='request outcome unknown' WHERE state='inflight'")
    def add_facility(self,f):
        fid=f['facility_id'];root=canonical(f['website'],f['website']);meta=json.dumps(f,ensure_ascii=False,sort_keys=True)
        if not root:raise ValueError('invalid master URL')
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO facility VALUES(?,?,?,NULL)',(fid,root,meta))
            r=self.db.execute('SELECT * FROM facility WHERE id=?',(fid,)).fetchone()
            if r['master']!=root or r['metadata']!=meta:raise ValueError('facility master drift')
            self.add_edge(fid,root,root,'master','html','master')
    def root(self,fid):return self.db.execute('SELECT master FROM facility WHERE id=?',(fid,)).fetchone()[0]
    def add_edge(self,fid,source,href,label,kind,at,*,historical=False):
        root=self.root(fid);u=canonical(source,href)
        if not u:return
        if kind not in ('sitemap','html','pdf'):raise ValueError('unknown document kind')
        if kind=='html' and urlsplit(u).path.lower().endswith('.pdf'):kind='pdf'
        state=classify(root,u,label,kind)
        if historical and state=='pending':state='historical_review' # old edges never authorize fresh access
        current=self.db.execute('SELECT state,kind FROM url WHERE fid=? AND url=?',(fid,u)).fetchone()
        if current is None and self.db.execute('SELECT count(*) FROM url WHERE fid=?',(fid,)).fetchone()[0]>=MAX_URLS:
            self.db.execute('INSERT OR IGNORE INTO issue VALUES(?,?,?)',(fid,source,'inventory_limit'));return
        self.db.execute('INSERT OR IGNORE INTO edge VALUES(?,?,?,?,?,?)',(fid,source,u,label[:250],kind,at))
        self.db.execute('INSERT OR IGNORE INTO url VALUES(?,?,?,?,?,NULL)',(fid,u,kind,state,priority(u,label,kind)))
        if current and (current['state']=='historical_review' or (current['state']=='xml_review' and kind=='sitemap')) and state=='pending':self.db.execute("UPDATE url SET state='pending',kind=?,priority=? WHERE fid=? AND url=?",(kind,priority(u,label,kind),fid,u))
    def stop(self,fid,reason):
        with self.db:self.db.execute('UPDATE facility SET stop_reason=? WHERE id=?',(reason,fid))
    def next(self,fid):
        if self.db.execute('SELECT stop_reason FROM facility WHERE id=?',(fid,)).fetchone()[0]:return None
        return self.db.execute("SELECT * FROM url WHERE fid=? AND state='pending' ORDER BY priority DESC,url LIMIT 1",(fid,)).fetchone()
    def begin(self,fid,u):
        with self.db:
            if self.db.execute("UPDATE url SET state='inflight' WHERE fid=? AND url=? AND state='pending'",(fid,u)).rowcount!=1:raise ValueError('not pending')
    def mark(self,fid,u,state,reason=''):
        if state not in ('pending','captured','manual_review','blocked','failed','prior_observed','prior_failed','interrupted_review'):raise ValueError('bad state')
        with self.db:self.db.execute('UPDATE url SET state=?,reason=? WHERE fid=? AND url=?',(state,reason,fid,u))
    def record(self,fid,u,kind,at,ctype,body,text=None):
        if len(body)>MAX_BODY:raise ValueError('body cap')
        h=hashlib.sha256(body).hexdigest();links=[];jobs=[];issues=[]
        if kind=='html':
            if text is None:raise ValueError('decoded HTML required')
            p=HTML(text);links=p.links; jobs,errors=jobposting(p.json_scripts)
            if p.overflow:issues.append('html_link_or_json_limit')
            if errors:issues.append('jsonld_parse_error')
            if p.base_seen:
                links=[x for x in links if urlsplit(x[0]).scheme in ('http','https')];issues.append('html_base_relative_links_review')
        elif kind=='sitemap':links=parse_sitemap(body)
        elif kind!='pdf':raise ValueError('unknown kind')
        with self.db:
            self.db.execute('INSERT INTO snapshot VALUES(?,?,?,?,?,?)',(fid,u,at,ctype,h,gzip.compress(body,mtime=0)))
            for href,label,k in links:self.add_edge(fid,u,href,label,k,at)
            for j in jobs:self.db.execute('INSERT INTO structured VALUES(?,?,?,?)',(fid,u,at,json.dumps(j,ensure_ascii=False)))
            for issue in issues:self.db.execute('INSERT OR IGNORE INTO issue VALUES(?,?,?)',(fid,u,issue))
            self.db.execute("UPDATE url SET state='captured',reason=NULL WHERE fid=? AND url=?",(fid,u))
        return h
    def summary(self):
        counts=dict(self.db.execute('SELECT state,count(*) FROM url GROUP BY state').fetchall())
        return dict(facilities=self.db.execute('SELECT count(*) FROM facility').fetchone()[0],url_states=counts,snapshots=self.db.execute('SELECT count(*) FROM snapshot').fetchone()[0],structured_job_objects=self.db.execute('SELECT count(*) FROM structured').fetchone()[0],edge_count=self.db.execute('SELECT count(*) FROM edge').fetchone()[0],issues=self.db.execute('SELECT count(*) FROM issue').fetchone()[0],stopped_facilities=self.db.execute('SELECT count(*) FROM facility WHERE stop_reason IS NOT NULL').fetchone()[0],absence_proven=False,published=False)
    def storage_available(self):
        return self.db.execute("PRAGMA page_count").fetchone()[0]*self.db.execute("PRAGMA page_size").fetchone()[0]<MAX_STATE_BYTES-8*MAX_BODY
    def close(self):self.db.close()
