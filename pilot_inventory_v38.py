"""V3.8 bounded inventory pilot for the existing Mediscope repository.
One authorized session per facility, no production writes except safety registry.
The persistent SQLite file is the checkpoint; keep it private.
"""
import argparse, json, os, re, time, zipfile, hashlib
from pathlib import Path
from urllib.parse import urlsplit
from site_inventory_v38 import Inventory,canonical,origin,robots_sitemaps,MAX_BODY,classify,HTML

class DeferredInventory(Exception):pass

def crawl_slice(inv,f,transport,*,max_documents=12):
    """Transport is responsible for current policy, identity and same-origin checks.
    Fresh preflight is mandatory each slice, including resumes.
    """
    fid=f['facility_id'];inv.add_facility(f);root=inv.root(fid)
    if not inv.storage_available() or inv.db.execute('SELECT stop_reason FROM facility WHERE id=?',(fid,)).fetchone()[0]:return
    try:
        at,ctype,body,text,sitemaps=transport.preflight(root,f)
        with inv.db:
            for source,href in sitemaps:inv.add_edge(fid,source,href,'robots Sitemap','sitemap',at)
        # Root is a refreshed policy/identity snapshot. All other captured URLs stay completed.
        inv.record(fid,root,'html',at,ctype,body,text)
    except (PermissionError,DeferredInventory,ValueError,OSError) as e:
        if 'budget' not in str(e):inv.stop(fid,'preflight:'+str(e)[:180])
        return
    for _ in range(max_documents):
        if not transport.available() or not inv.storage_available():break
        r=inv.next(fid)
        if not r:break
        u,kind=r['url'],r['kind'];inv.begin(fid,u)
        try:
            at,ctype,body,text=transport.get(u,kind)
            inv.record(fid,u,kind,at,ctype,body,text)
        except PermissionError as e:
            inv.mark(fid,u,'blocked',str(e)[:180]);inv.stop(fid,str(e)[:180]);break
        except DeferredInventory as e:
            if str(e)=='budget_before_request':inv.mark(fid,u,'pending','budget');break
            inv.mark(fid,u,'manual_review',str(e)[:180]);
            if str(e).startswith(('policy','terms','robots')):inv.stop(fid,str(e)[:180]);break
        except (ValueError,OSError) as e:
            inv.mark(fid,u,'failed',str(e)[:180]);break

class ExistingTransport:
    """Reuse the actual existing Fetcher.allowed/raw/deny logic and raw_get.
    No redirects followed here; a redirected document needs manual review.
    Only explicit robots sitemap and HTML anchors can introduce URLs.
    """
    def __init__(self,api,denied,root,deadline,facility):
        import hospital_live_review as live, discover, clinic_discovery as clinic
        from pilot_v29_external import IntegrityFetcher
        from structured_evidence_v13 import identity
        from capture_integrity_v292 import error_kind
        self.live,self.discover,self.clinic=live,discover,clinic
        self.identity,self.error_kind=identity,error_kind
        self.facility=facility;self.root=root;self.deadline=deadline;self.terms=set();self.sitemaps=[];outer=self
        class Guarded(IntegrityFetcher):
            def raw(self,u):
                if origin(u)!=origin(root):raise live.Deferred('strict_origin')
                if urlsplit(u).path.lower().endswith('.pdf'):
                    if live.host(u) in self.denied:raise PermissionError('previously_denied_host')
                    if not outer.available():raise live.Deferred('request_or_time_budget')
                    self.requests+=1;s,h,b=discover.raw_get(u)
                    if s in (401,403,429):self.stop_host(u,'HTTP '+str(s))
                else:s,h,b=super().raw(u)
                if urlsplit(u).path=='/robots.txt' and s==200:
                    outer.sitemaps.extend((u,x[0]) for x in robots_sitemaps(b.decode('utf-8-sig',errors='replace')))
                return s,h,b
        self.fetcher=Guarded(api,denied,root,deadline)
    def available(self):return self.fetcher.requests<self.live.MAX_REQUESTS and time.monotonic()<self.deadline-15
    def fetch(self,u,kind):
        if not self.available():raise DeferredInventory('budget_before_request')
        if origin(u)!=origin(self.root):raise DeferredInventory('outside_origin')
        if u!=self.root and classify(self.root,u,'',kind)!='pending':raise DeferredInventory('outside_scope')
        try:
            self.fetcher.allowed(u)
            if not self.available():raise DeferredInventory('budget_before_request')
            status,h,b=self.fetcher.raw(u)
        except self.live.Deferred as e:raise DeferredInventory(str(e)) from e
        if status in (301,302,303,307,308):raise DeferredInventory('redirect_review')
        if status!=200:raise DeferredInventory('HTTP '+str(status))
        if len(b)>MAX_BODY:raise ValueError('body_limit')
        ctype=h.get_content_type();text=None;page=None
        if kind=='html':
            if ctype not in ('text/html','application/xhtml+xml'):raise DeferredInventory('content_type_review')
            text=self.discover.decode(b,h);page=self.fetcher.page_factory(text)
            if '\ufffd' in text or self.error_kind(page.all_text):raise DeferredInventory('html_integrity_review')
            if self.clinic.RESTRICTIONS.search(page.all_text) or self.discover.DENY.search(page.all_text) or re.search(r"(?:scraping|crawling|automated access).{0,100}(?:prohibited|not permitted|not allowed|forbidden)|(?:prohibit|must not).{0,100}(?:scraping|crawling|automated access)",page.all_text,re.I):self.fetcher.stop_host(u,'possible_usage_restriction')
        elif kind=='sitemap':
            if ctype not in ('application/xml','text/xml','text/plain'):raise DeferredInventory('sitemap_content_type_review')
        elif kind=='pdf':
            if ctype!='application/pdf' or not b.startswith(b'%PDF-'):raise DeferredInventory('pdf_content_type_review')
            # Reuse bounded PDF parser; do not store unknown restrictions or unparsed PDF.
            from pdf_review_v34 import parse_pdf,PDFDeferred
            try:parse_pdf(b)
            except PDFDeferred as e:
                if 'restriction' in str(e):self.fetcher.stop_host(u,'possible_usage_restriction_in_pdf')
                raise DeferredInventory(str(e)) from e
        return self.live.now().isoformat(),ctype,b,text,page
    def check_terms(self,u,page):
        # A new policy link is checked before storing or expanding the page.
        terms=set()
        for href,label in page.links:
            if self.clinic.TERMS.search(self.clinic.norm(label)) or re.search(r'terms of (?:use|service)|site policy',label,re.I):
                v=canonical(u,href)
                if not v:raise DeferredInventory('terms_invalid_link')
                if v!=u:terms.add(v)
        if len(terms|self.terms)>2:raise DeferredInventory('terms_scope_review')
        for v in sorted(terms-self.terms):
            if origin(v)!=origin(self.root):raise DeferredInventory('terms_external_review')
            try:_,_,_,_,doc=self.fetch(v,'html')
            except DeferredInventory as e:raise DeferredInventory('terms:'+str(e)) from e
            nested={canonical(v,h) for h,l in doc.links if self.clinic.TERMS.search(self.clinic.norm(l)) or re.search(r'terms of (?:use|service)|site policy',l,re.I)}-{v,u}
            if nested-(terms|self.terms):raise DeferredInventory('terms_nested_review')
            self.terms.add(v)
    def preflight(self,root,f):
        a,c,b,t,p=self.fetch(root,'html');self.check_terms(root,p)
        ident=self.identity(self.facility,p)['whole_page']
        if not (ident['name'] and (ident['phone'] or ident['address'])):raise DeferredInventory('facility_identity_review')
        # No authorization from robots sitemap declaration until robots was checked and root verified.
        return a,c,b,t,self.sitemaps
    def get(self,u,kind):
        a,c,b,t,p=self.fetch(u,kind)
        if p is not None:self.check_terms(u,p)
        return a,c,b,t

def freeze_prior_stops(inv,rows,path):
    # Known development replay only. Freeze prior unavailable/denied scope;
    # no label input and no reuse of historical URL links as authorization.
    b=Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest()!='d3e53200c1805588c37ae9256157541e336faa6b574fb2d971d392b779e435fc':raise ValueError('prior capture hash mismatch')
    with zipfile.ZipFile(path) as z:
        obs=[json.loads(l) for l in z.read('observations.jsonl').splitlines()]
    if len(obs)!=len(rows) or {o['facility']['facility_id'] for o in obs}!={r['facility_id'] for r in rows}:raise ValueError('prior capture cohort drift')
    for o in obs:
        if o['capture_status']!='observed':
            fid=o['facility']['facility_id'];old=o.get('result',{}).get('reason') or o['capture_status']
            if not inv.db.execute('SELECT stop_reason FROM facility WHERE id=?',(fid,)).fetchone()[0]:inv.stop(fid,'prior_unavailable_review:'+old)

def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--prior-capture',required=True);p.add_argument('--prepare-only',action='store_true');p.add_argument('--limit',type=int,default=4);p.add_argument('--minutes',type=int,default=15);a=p.parse_args()
    from pilot_v33 import load_rows,guarded_api
    import pilot_v25 as v25
    from pilot_v15 import blind_meta
    rows=load_rows();inv=Inventory(a.state)
    for r in rows:inv.add_facility(r)
    freeze_prior_stops(inv,rows,a.prior_capture)
    if a.prepare_only:print(json.dumps(inv.summary(),ensure_ascii=False));inv.close();return
    if os.getenv('V38_FREE_CONFIRMED')!='yes' or not 1<=a.limit<=8 or not 5<=a.minutes<=20:p.error('confirm free allowance and bounded arguments')
    api=guarded_api(v25.discover.api);denied=v25.clinic.denied_hosts(api);locks=v25.HostLocks();deadline=time.monotonic()+(a.minutes-2)*60
    v25.discover.UA='MediscopePilot/1.6'
    count=0
    # On resume, demonstrate continuation on previously started facilities first.
    # Never use reference labels to choose facilities.
    def order(r):
        n=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(r['facility_id'],)).fetchone()[0]
        return (int(n==0) if os.getenv('V38_RESUME_FIRST')=='yes' else int(n>0),n,r['facility_id'])
    selected=sorted(rows,key=order)
    previous=inv.summary();sessions=[]
    for r in selected:
        fid=r['facility_id']
        if count>=a.limit or time.monotonic()>=deadline or not inv.storage_available():break
        if fid in v25.SKIP or v25.live.host(r['website']) in denied:
            inv.stop(fid,'prior_denied_no_retry');continue
        if not inv.next(fid):continue
        f=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
        if len(f)!=1 or blind_meta(f[0])!=blind_meta(r) or not f[0]['website_url_valid']:
            inv.stop(fid,'master_changed');continue
        with locks.get(r['website']):
            before=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(fid,)).fetchone()[0]
            t=ExistingTransport(api,denied,inv.root(fid),deadline,f[0])
            crawl_slice(inv,r,t,max_documents=12)
            after=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(fid,)).fetchone()[0]
            sessions.append(dict(facility_id=fid,previous_snapshots=before,new_snapshots=after-before,requests=t.fetcher.requests,stop_reason=inv.db.execute('SELECT stop_reason FROM facility WHERE id=?',(fid,)).fetchone()[0]))
        count+=1
    print(json.dumps(dict(inv.summary(),previous=previous,sessions=sessions),ensure_ascii=False));inv.close()
if __name__=='__main__':main()
