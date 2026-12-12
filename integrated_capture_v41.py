"""Unified bounded page-discovery transport for V4.1.
Existing robots/deny/rate controls; same normalized master host/path only.
No cross-domain fetch, session queries, guessed paths, forms or vacancy claims.
All actual anchors (including external review links) and XML discovery retained.
"""
import collections,gzip,hashlib,json,re,time
from pathlib import Path
from urllib.parse import urlsplit,unquote,urlunsplit,parse_qsl
import hospital_live_review as live
import clinic_discovery as clinic
import discover
from pilot_v23 import StructuredPageV23
from pilot_v15 import blind_meta
from capture_integrity_v292 import error_kind
from identity_recovery_v391 import identity_evidence,IDENTITY_LINK,TERMS,RESTRICT
from site_inventory_v38 import canonical,classify,HTML,parse_sitemap,robots_sitemaps,jobposting,MAX_BODY
from inventory_priority_v382 import edge_score,ACTION,ACTION_LABEL
from pdf_review_v34 import parse_pdf,PDFDeferred,review_document
import discovery_review_v39 as dr

SECRET_QUERY=re.compile(r'(?:^|&)(?:phpsessid|jsessionid|session(?:id|_id)?|sid|token|access_token|auth_token|password|key|signature|code|state|api_key)=',re.I)
RAW_LIMIT=2*1024*1024
URL_LIMIT=20000
CLASSIFY=dr.classify_link

def public_lead(u):
    if not u or not dr.safe_url(u) or not canonical(u,u):return False
    q=urlsplit(u).query
    if SECRET_QUERY.search(q):return False
    try:return not any(SECRET_QUERY.search(k+'=') for k,v in parse_qsl(q,keep_blank_values=True,max_num_fields=100))
    except ValueError:return False
def scope(root,u,kind='html',label=''):
    if not public_lead(u) or live.host(root)!=live.host(u) or not live.host(root):return False
    p=urlsplit(u);r=urlsplit(root)
    if p.query or p.fragment or p.port not in (None,443 if p.scheme=='https' else 80):return False
    if r.scheme=='https' and p.scheme!='https':return False
    if ACTION.search(unquote(p.path)) or ACTION_LABEL.search(dr.norm(label)):return False
    # The existing V3.8 path and file rules, allowing only an actually
    # observed HTTP->HTTPS or www alias destination in the same normalized host.
    if kind!='sitemap' and '.' in r.path.rstrip('/').rsplit('/',1)[-1]:
        prefix=r.path.rsplit('/',1)[0]
        if prefix and not (p.path==prefix or p.path.startswith(prefix+'/')):return False
    synthetic=urlunsplit((r.scheme,r.netloc,p.path,'',''))
    return classify(root,synthetic,label,kind)=='pending'
def kind_of(u,kind='html'):
    return 'sitemap' if kind=='sitemap' else 'pdf' if urlsplit(u).path.lower().endswith('.pdf') else 'html'
def score(u,kind,label,source):
    lv,_=CLASSIFY(u,label,source)
    p=edge_score(u,kind,label,source)
    # Explicit physician anchors and documents must outrank generic sitemap,
    # medical staff directories, and nonphysician recruitment.
    return max(p,1200 if lv>=2 else 850 if lv==1 else 0)
def terminal(e):
    return isinstance(e,PermissionError) or any(x in str(e).lower() for x in ('robots','terms','restriction','budget','downgrade','denied','raw_storage'))

class Transport(live.Fetcher):
    def __init__(self,api,denied,root,deadline):
        super().__init__(api,denied,root,deadline)
        self.robots_mode=False;self.robots_https=False;self.document_https=False
        self.sitemaps=[];self.trace=[];self.terms=set()
    def allowed(self,u):
        self.robots_mode=True;self.robots_https=False
        try:return super().allowed(u)
        except live.Deferred as e:raise live.Deferred('robots_check:'+str(e)) from e
        finally:self.robots_mode=False
    def document_scope(self,u,kind):
        return scope(self.root,u,kind)
    def allow_query(self,u):
        return False
    def raw(self,u):
        if not public_lead(u) or live.host(u)!=live.host(self.root):raise live.Deferred('origin_review')
        p=urlsplit(u)
        if (p.query and (self.robots_mode or not self.allow_query(u))) or p.fragment or p.port not in (None,443 if p.scheme=='https' else 80):raise live.Deferred('url_scope_review')
        if p.scheme=='http' and (urlsplit(self.root).scheme=='https' or (self.robots_https if self.robots_mode else self.document_https)):raise live.Deferred('https_downgrade_review')
        k=kind_of(u)
        if self.robots_mode:
            if p.path!='/robots.txt' and not scope(self.root,u,'html'):raise live.Deferred('robots_scope_review')
            if p.scheme=='https':self.robots_https=True
        else:
            # XML is reached only as a declared sitemap by get(); raw also
            # needs to accept its extension for the current authorized request.
            if p.path.lower().endswith('.xml'):k='sitemap'
            if not self.document_scope(u,k):raise live.Deferred('outside_facility_scope')
            if p.scheme=='https':self.document_https=True
        # Existing per-host throttling, DNS/public IP checks, 20-request cap
        # and denial registry, including PDF which the legacy HTML raw excludes.
        if live.host(u) in self.denied:raise PermissionError('previously_denied_host')
        if time.monotonic()>=self.deadline-15 or self.requests>=live.MAX_REQUESTS:raise live.Deferred('request_or_time_budget')
        self.requests+=1
        status,h,b=discover.raw_get(u)
        self.trace.append(dict(url=u,status=status,kind='robots' if self.robots_mode else k))
        if status in (401,403,429):self.stop_host(u,'HTTP '+str(status))
        if self.robots_mode and status==200:
            if h.get_content_type() not in ('text/plain','application/octet-stream') and not re.search(br'<(?:html|!doctype|head|body)\b',b,re.I):raise live.Deferred('robots_content_type_review')
            if not re.search(br'<(?:html|!doctype|head|body)\b',b,re.I):
                try:txt=b.decode('utf-8-sig',errors='strict')
                except UnicodeError as e:raise live.Deferred('robots_encoding_review') from e
                if '\x00' in txt:raise live.Deferred('robots_binary_review')
                self.sitemaps.extend((u,v) for v,_,_ in robots_sitemaps(txt))
        return status,h,b
    def fetch(self,u,kind):
        # Exactly the observed URL, then bounded actual same-host redirects.
        for _ in range(4):
            if not self.document_scope(u,kind):raise live.Deferred('outside_facility_scope')
            if urlsplit(u).scheme=='http' and self.document_https:raise live.Deferred('https_downgrade_review')
            self.allowed(u);status,h,b=self.raw(u)
            if status in (301,302,303,307,308):
                nxt=canonical(u,h.get('Location',''))
                if not nxt or nxt==u or not scope(self.root,nxt,kind):raise live.Deferred('redirect_scope_review')
                u=nxt;continue
            if status!=200:raise live.Deferred('HTTP '+str(status))
            if len(b)>MAX_BODY:raise ValueError('body_limit')
            ct=h.get_content_type();t=None;p=None
            if kind=='html':
                if ct not in ('text/html','application/xhtml+xml'):raise live.Deferred('content_type_review')
                t=discover.decode(b,h)
                p=StructuredPageV23(t)
                if '\ufffd' in t or error_kind(p.all_text):raise live.Deferred('html_integrity_review')
                if clinic.RESTRICTIONS.search(p.all_text) or discover.DENY.search(p.all_text) or RESTRICT.search(p.all_text):self.stop_host(u,'possible_usage_restriction')
            elif kind=='pdf':
                if ct!='application/pdf' or not b.startswith(b'%PDF-'):raise live.Deferred('pdf_content_type_review')
                try:p=parse_pdf(b)
                except PDFDeferred as e:
                    if 'restriction' in str(e):self.stop_host(u,'possible_usage_restriction_in_pdf')
                    raise live.Deferred(str(e)) from e
            else:
                if ct not in ('application/xml','text/xml','text/plain'):raise live.Deferred('sitemap_content_type_review')
                p=parse_sitemap(b)
            return u,live.now().isoformat(),ct,b,t,p
        raise live.Deferred('redirect_limit')
    def terms_check(self,u,page):
        terms=set()
        for h,l in page.links:
            if TERMS.search(dr.norm(l)) or clinic.TERMS.search(dr.norm(l)):
                v=canonical(u,h)
                if not v:raise live.Deferred('terms_invalid_link')
                if v!=u:terms.add(v)
        if len(terms|self.terms)>2:raise live.Deferred('terms_scope_review')
        for v in sorted(terms-self.terms):
            if not scope(self.root,v,'html'):raise live.Deferred('terms_external_review')
            try:dest,_,_,_,_,doc=self.fetch(v,'html')
            except (live.Deferred,ValueError,OSError) as e:raise live.Deferred('terms:'+str(e)) from e
            nested={canonical(dest,h) for h,l in doc.links if TERMS.search(dr.norm(l)) or clinic.TERMS.search(dr.norm(l))}-{v,dest,u}
            if nested-(terms|self.terms):raise live.Deferred('terms_nested_review')
            self.terms.add(v)

def capture(f,t,rawdir,*,document_limit=14,context_rank=None):
    meta=blind_meta(f);root=f['website'];fid=f['facility_id']
    pages=[];pdfs=[];queue={};seen=set();issues=[];snapshots=[];raw_bytes=0
    identity='unresolved';stop='';sitemap_count=0
    rawdir=Path(rawdir)/hashlib.sha256(fid.encode()).hexdigest()[:24]
    edge_total=0
    def save(u,at,ct,b):
        nonlocal raw_bytes
        sha=hashlib.sha256(b).hexdigest();data=gzip.compress(b,mtime=0)
        if raw_bytes+len(data)>RAW_LIMIT:raise live.Deferred('raw_storage_budget')
        rawdir.mkdir(parents=True,exist_ok=True);path=rawdir/(sha+'.gz')
        if not path.exists():path.write_bytes(data);raw_bytes+=len(data)
        snapshots.append(dict(url=u,checked_at=at,content_type=ct,sha256=sha,raw_file=str(path.relative_to(rawdir.parent.parent)),bytes=len(b)))
    def enqueue(u,label,source,kind,bonus=0):
        if not public_lead(u) or u in seen or not scope(root,u,kind,label):return
        if kind=='html' and urlsplit(u).scheme=='http' and t.document_https:return
        if len(queue)>=URL_LIMIT and u not in queue:return
        sc=max(score(u,kind,label,source),bonus)
        # Do not fetch irrelevant binaries or general media PDFs. Physician
        # PDFs and explicit recruitment PDF paths remain candidates.
        if kind=='pdf' and sc<700:return
        item=(sc,u,kind,label,source)
        if u not in queue or sc>queue[u][0]:queue[u]=item
    def record_html(u,at,ct,b,text,p,stage):
        nonlocal identity,edge_total
        t.terms_check(u,p);save(u,at,ct,b)
        e=identity_evidence(f,p.all_text)
        if stage in ('root','identity'):
            if e['supported']:identity='name_contact'
            elif identity=='unresolved' and e['name']:identity='literal_name_only'
        parser=HTML(text);edges=[]
        rank=context_rank(u,p.structure.units) if context_rank else None
        for h,l,k in parser.links:
            if parser.base_seen and not re.match(r'^https?://',h,re.I):continue
            v=canonical(u,h);kind=kind_of(v,k)
            if not public_lead(v):continue
            if edge_total>=URL_LIMIT:
                issues.append(dict(url=u,reason='facility_edge_limit'));break
            edges.append(dict(url=v,from_url=u,link_label=l,kind=kind));edge_total+=1
            enqueue(v,l,u,kind,rank(v,l) if rank else 0)
        # Retain structured JobPosting title as a review cue only; raw literal
        # JSON is archived, but no inferred employment or vacancy promotion.
        jobs,err=jobposting(parser.json_scripts)
        units=list(p.structure.units)
        for j in jobs:
            title=j.get('raw_object',{}).get('title')
            if isinstance(title,str) and dr.physician(title) and not dr.OTHER.search(title) and dr.HIRING.search(title):
                # Keep JSON evidence separate from HTML body; links/ordinary
                # text determine level. Do not fabricate visible body units.
                issues.append(dict(url=u,reason='literal_jobposting_title_review',quote=title[:300]))
        pages.append(dict(url=u,checked_at=at,units=units,observed_links=edges,source_kind='html',stage=stage,identity=e,links_truncated=parser.overflow,structured_title_count=len(jobs)))
        if parser.overflow:issues.append(dict(url=u,reason='anchor_or_json_limit'))
        return edges
    try:
        start=canonical(root,root)
        if not start or not scope(root,start):raise live.Deferred('master_url_review')
        u,at,ct,b,text,p=t.fetch(start,'html')
        seen.update((start,u));edges=record_html(u,at,ct,b,text,p,'root')
        # Contact support is useful for attribution, not a prerequisite for
        # retaining an observed recruitment anchor. Name-only navigation
        # remains same-host, same-facility path and review-only.
        if identity=='unresolved':
            for e in [e for e in edges if IDENTITY_LINK.fullmatch(dr.norm(e['link_label'])) and scope(root,e['url'],'html')][:2]:
                if e['url'] in seen:continue
                seen.add(e['url'])
                try:
                    x,at,ct,b,text,p=t.fetch(e['url'],'html')
                    if x not in seen or x==e['url']:seen.add(x);record_html(x,at,ct,b,text,p,'identity')
                except (PermissionError,live.Deferred,ValueError,OSError) as exc:
                    issues.append(dict(url=e['url'],reason=str(exc)[:180]))
                    if terminal(exc):raise
                if identity!='unresolved':break
        if identity=='unresolved':stop='facility_identity_review'
        else:
            for s,v in t.sitemaps:enqueue(canonical(s,v),'robots Sitemap',s,'sitemap')
            while queue and len(snapshots)<document_limit and t.requests<live.MAX_REQUESTS and time.monotonic()<t.deadline-15:
                candidates=[item for item in queue.values() if item[1] not in seen and (item[2]!='sitemap' or sitemap_count<3)]
                if not candidates:break
                sc,v,k,label,source=min(candidates,key=lambda a:(-a[0],a[1]));queue.pop(v);seen.add(v)
                # After a secure root redirect, never request another HTTP document.
                if urlsplit(v).scheme=='http' and t.document_https:continue
                try:
                    x,at,ct,b,text,p=t.fetch(v,k)
                    if x!=v and x in seen:continue
                    seen.add(x)
                    if k=='html':record_html(x,at,ct,b,text,p,'discovery')
                    elif k=='sitemap':
                        sitemap_count+=1;save(x,at,ct,b);es=[]
                        for h,l,typ in p:
                            v2=canonical(x,h);k2=kind_of(v2,typ)
                            if not public_lead(v2) or not scope(root,v2,k2,l):continue
                            if edge_total>=URL_LIMIT:
                                issues.append(dict(url=x,reason='facility_edge_limit'));break
                            es.append(dict(url=v2,from_url=x,link_label=l,kind=k2));edge_total+=1
                            enqueue(v2,l,x,k2)
                            if len(es)>=URL_LIMIT:break
                        pages.append(dict(url=x,checked_at=at,units=[],observed_links=es,source_kind='sitemap',stage='inventory'))
                    else:
                        save(x,at,ct,b)
                        edge=dict(url=x,from_url=source,link_label=label)
                        d=review_document(f,edge,at,b,p)
                        # A literal role/recruitment line is sufficient for page
                        # review even without specialty or employment.
                        for pp in p:
                            for line in pp['lines']:
                                lv,_=dr.classify_text(x,line)
                                if lv==3 and not any(c['quote']==line for c in d['candidates']):
                                    d['candidates'].append(dict(quote=line,specialty='',employment='',verified_vacancy=False,auto_publish=False))
                        pdfs.append(d)
                except (PermissionError,live.Deferred,ValueError,OSError,UnicodeError) as exc:
                    issues.append(dict(url=v,reason=str(exc)[:180]))
                    if terminal(exc):raise
            if any(v not in seen for v in queue):stop='bounded_frontier_remaining'
            elif t.requests>=live.MAX_REQUESTS:stop='request_budget'
    except (PermissionError,live.Deferred,ValueError,OSError,UnicodeError) as exc:
        stop=str(exc)[:180]
    except Exception as exc:
        stop='capture_error:'+type(exc).__name__
    return dict(facility=meta,capture_status='observed' if pages and not stop else 'partial_review' if pages else 'unavailable_or_no_parsed_page',result=dict(reason=stop or 'bounded_scope_observed',requests=t.requests),pages=pages,pdf_documents=pdfs,identity_strength=identity,snapshots=snapshots,issues=issues,remaining_urls=sum(v not in seen for v in queue),transport_trace=t.trace,raw_bytes=raw_bytes,verified_vacancy=False,auto_publish=False)
