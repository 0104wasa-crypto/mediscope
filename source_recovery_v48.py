"""Offline source recovery for the private shadow. No network, reference labels,
master edits, automatic fetch permission, or vacancy assertions."""
import argparse, collections, csv, gzip, hashlib, io, json, re, unicodedata, zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, quote

FIELDS = ['facility_id','name','master_website','candidate_url','source_url','link_label','observed_at','source_sha256','route_kind','review_reason','policy_state','authorized_for_fetch','verified_vacancy','auto_publish']
CAP=10*1024*1024
DOCTOR=re.compile(r'医師|医員|ドクター|勤務医|physician|doctor',re.I)
OTHER=re.compile(r'歯科医師|医師事務|研修医|専攻医|看護|薬剤|介護|臨床工学|検査技師|放射線技師|医療事務|事務職')
HIRING=re.compile(r'採用|募集|求人|募集要項|recruit|career|saiyo|saiyou|kyujin|job|employment|bosyu',re.I)
NAV=re.compile(r'^(?:一般)?医師(?:の方(?:へ|はこちら)?|向け|はこちら|の皆様へ)?[→▶»\s]*$')
EXCLUDE=re.compile(r'医師(?:の)?紹介|医師一覧|医師会|医師の診察|患者募集|医師による|医師への相談|履歴書|応募フォーム|entry.form|privacy.policy|個人情報保護|問い合わせフォーム',re.I)
STOP=re.compile(r'prior_policy|robots|restriction|terms|denied|blocked|HTTP\s*(?:401|403|429)|downgrade',re.I)
MIGRATE=re.compile(r'gaierror|URLError|HTTP\s*(?:404|410)|redirect_scope_review|external_robots_redirect',re.I)
ACADEMIC=re.compile(r'医学科.*(?:内科学|外科学|臨床|診療|病理|麻酔|放射線|小児|産婦人|精神|眼科|耳鼻|皮膚|整形|泌尿).*(?:教授|講師|助教).*募集要項')
SECRET=re.compile(r'(?:^|&)(?:token|key|session|sid|signature|password|auth|code|state|access_token)=',re.I)
THIRD={'m3.com','career.m3.com','doda.jp','indeed.com','jp.indeed.com','mynavi.jp','medpeer.jp','recruit.co.jp','job-medley.com','doctor-agent.com','e-doctor.ne.jp','dr-10.com'}

def need(x,msg):
    if not x:raise ValueError(msg)
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or ''))).strip()
def digest(b):return hashlib.sha256(b).hexdigest()
def host(u):return (urlsplit(u).hostname or '').lower().removeprefix('www.')
def safe(u):
    try:
        p=urlsplit(u); h=host(u)
        return bool(p.scheme in ('https','http') and h and '.' in h and re.fullmatch(r'[a-z0-9.-]+',h) and not h.endswith(('.local','.internal','.localhost')) and not re.fullmatch(r'[0-9.]+',h) and not any(h==x or h.endswith('.'+x) for x in THIRD) and not p.username and not p.password and not p.fragment and p.port in (None,443 if p.scheme=='https' else 80) and not SECRET.search(p.query) and not re.search(r'[%]25|[\x00-\x20\\]',u,re.I) and (not p.query or re.fullmatch(r'job=[a-zA-Z0-9_-]{1,80}',p.query)))
    except (ValueError,TypeError):return False
def key(u):
    p=urlsplit(u);return (host(u),re.sub(r'%[a-f0-9]{2}',lambda m:m.group().upper(),re.sub(r'[^\x00-\x7f]+',lambda m:quote(m.group()),p.path),flags=re.I).rstrip('/') or '/',p.query)
def classify(source,u,label):
    if not safe(u) or not safe(source) or key(u)==key(source):return ''
    l=norm(label); path=urlsplit(u).path; sp=urlsplit(source).path
    if not l or len(l)>250 or EXCLUDE.search(l) or OTHER.search(l):return ''
    if DOCTOR.search(l) and HIRING.search(l+' '+path):return 'explicit_doctor_recruitment_link'
    if NAV.fullmatch(l) and HIRING.search(sp+' '+path):return 'doctor_role_navigation'
    if NAV.fullmatch(l):return 'ambiguous_doctor_navigation'
    if path.lower().endswith('.pdf') and ACADEMIC.search(l):return 'clinical_academic_document_review'
    return ''
class Anchors(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.current=None;self.links=[];self.base=False;self.hidden=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='base':self.base=True
        if tag in ('script','style'):self.hidden+=1
        if tag=='a':self.current=[a.get('href',''),[]]
        if tag=='img' and self.current and a.get('alt'):self.current[1].append(a['alt'])
    def handle_data(self,d):
        if self.current and not self.hidden:self.current[1].append(d)
    def handle_endtag(self,tag):
        if tag in ('script','style') and self.hidden:self.hidden-=1
        if tag=='a' and self.current:
            self.links.append((self.current[0],norm(' '.join(self.current[1]))));self.current=None

def read(z,n):return list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig'))))
def write(out,n,rows,fields):
    with (out/n).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in rows:w.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for k,v in r.items()})
def raw(z,n,sha):
    need(re.fullmatch(r'[0-9a-f]{64}',sha),'invalid raw digest')
    need(not n.startswith('/') and '..' not in Path(n).parts and '\\' not in n,'unsafe archive name')
    with gzip.GzipFile(fileobj=io.BytesIO(z.read(n))) as f:b=f.read(CAP+1)
    need(len(b)<=CAP and digest(b)==sha,'raw digest mismatch');return b

def run(checkpoint,followup,out):
    out=Path(out);out.mkdir(exist_ok=False)
    with zipfile.ZipFile(checkpoint) as c,zipfile.ZipFile(followup) as s:
        manifest=json.loads(c.read('manifest.json'));a=json.loads(s.read('shadow/audit.json'));need(a['published'] is False,'published artifact')
        fs=read(s,'shadow/all_facilities.csv');old=read(s,'shadow/muse_review_urls.csv');manual=read(s,'shadow/manual_review.csv')
        by={f['facility_id']:f for f in fs};need(len(by)==len(fs)==manifest['facility_count'],'facility drift')
        need(all(x['auto_publish']=='False' and x['verified_vacancy']=='False' for x in fs+old),'publication drift')
        known={(x['facility_id'],key(x['review_url'])) for x in old};rout={};records={};verified=set();blocked=set()
        for n,h in manifest['files'].items():
            if n.startswith('records/') and n.endswith('.json'):
                b=c.read(n);need(digest(b)==h,'record hash drift');r=json.loads(b);f=r['facility'];fid=f['facility_id']
                need(fid in by and fid not in records and all(f[k]==by[fid][k] for k in ('name','website','address','prefecture','facility_type')),'master drift')
                need(r['auto_publish'] is False and r['verified_vacancy'] is False,'record promotion drift');records[fid]=r
                if STOP.search(r['result']['reason']) or any(STOP.search(i.get('reason','')) for i in r.get('issues',[])) or any(t.get('status') in (401,403,429) for t in r.get('transport_trace',[])):blocked.add(fid)
        need(set(records)==set(by),'checkpoint coverage')
        for e in a['events']:
            if STOP.search(e['result']) or e['result']=='policy_quarantine':blocked.add(e['facility_id'])
        def add(fid,src,u,label,sha,at,origin):
            reason=classify(src,u,label)
            if not reason:return
            k=(fid,key(u))
            if k in known:return
            row=dict(facility_id=fid,name=by[fid]['name'],master_website=by[fid]['website'],candidate_url=u,source_url=src,link_label=label,observed_at=at,source_sha256=sha,route_kind=origin,review_reason=reason,policy_state='prior_stop_manual_only' if fid in blocked else 'manual_scope_review_required',authorized_for_fetch=False,verified_vacancy=False,auto_publish=False)
            scores={'explicit_doctor_recruitment_link':4,'doctor_role_navigation':3,'ambiguous_doctor_navigation':2,'clinical_academic_document_review':1}
            if k not in rout or scores[reason]>scores[rout[k]['review_reason']]:rout[k]=row
        for fid,r in records.items():
            ss={(x['url'],x['checked_at']):x for x in r['snapshots']}
            for p in r['pages']:
                if p.get('source_kind','html')!='html':continue
                for e in p.get('observed_links',[]):
                    src=p['url'];u=e['url'];label=e.get('link_label','')
                    if e.get('from_url')!=src or not classify(src,u,label) or (fid,key(u)) in known:continue
                    snap=ss[(src,p['checked_at'])];n=snap['raw_file'];sha=snap['sha256']
                    if (fid,n) not in verified:
                        need(digest(c.read(n))==manifest['files'][n],'compressed raw digest mismatch');raw(c,n,sha);verified.add((fid,n))
                    add(fid,src,u,label,sha,p['checked_at'],'v45_observed_anchor')
        for e in a['events']:
            if e['result'] not in ('navigation','doctor_body','organization_only','conflicting_workplace') or not e.get('raw') or e.get('external') is not True:continue
            fid=e['facility_id'];need(fid in by,'orphan followup');src=e['url'];n='shadow/'+e['raw'];b=raw(s,n,e['sha'])
            try:parser=Anchors();parser.feed(b.decode('utf-8-sig'))
            except (UnicodeDecodeError,ValueError):continue
            if parser.base:continue
            for href,label in parser.links:
                u=urljoin(src,href)
                add(fid,src,u,label,e['sha'],e['at'],'v47_external_observed_anchor')
        routes=sorted(rout.values(),key=lambda x:(x['facility_id'],x['review_reason'],x['candidate_url']))
        counts=collections.Counter(x['facility_id'] for x in routes);mb=collections.defaultdict(list)
        for m in manual:
            need(m['facility_id'] in by and m['auto_update']=='False','manual drift');mb[m['facility_id']].append(m)
        coverage=[];sourceq=[]
        for fid,f in sorted(by.items()):
            reason=f['capture_stop_reason'];auto=int(f.get('v46_autonomous_count') or 0);hasdoctor=any(x['facility_id']==fid and x['review_tier']=='doctor_body' and x['scope'] in ('facility_site_review','external_workplace_review') for x in old)
            state='doctor_body_candidate' if hasdoctor else 'source_recovery_review' if MIGRATE.search(reason) else 'policy_or_identity_manual_review' if fid in blocked or f['identity_strength']=='unresolved' else 'observed_route_review' if counts[fid] else 'other_candidates_review' if auto else 'no_verified_route_review'
            coverage.append(dict(facility_id=fid,name=f['name'],website=f['website'],prefecture=f['prefecture'],facility_type=f['facility_type'],capture_stop_reason=reason,review_state=state,existing_doctor_body_candidate=hasdoctor,new_observed_routes=counts[fid],verified_vacancy=False,auto_publish=False))
            if state in ('source_recovery_review','policy_or_identity_manual_review','no_verified_route_review') or (mb[fid] and not hasdoctor):
                sourceq.append(dict(facility_id=fid,name=f['name'],address=f['address'],previous_website=f['website'],reason=reason,review_state=state,observed_route_count=counts[fid],lookup=f['name']+' '+f['address']+' 公式 医師 採用',proposed_official_root='',official_identity_evidence_url='',official_identity_quote='',recruitment_root='',official_recruitment_link_evidence_url='',official_recruitment_link_quote='',reviewed_at='',review_status='',policy_review='',authorized_for_fetch=False,auto_update=False))
    write(out,'observed_review_routes.csv',routes,FIELDS)
    write(out,'facility_coverage.csv',coverage,list(coverage[0]))
    write(out,'official_source_review.csv',sourceq,list(sourceq[0]) if sourceq else ['facility_id','review_status'])
    summary=dict(facilities=len(coverage),existing_candidate_urls=len(old),new_observed_review_routes=len(routes),new_observed_route_facilities=len(counts),route_reasons=dict(collections.Counter(x['review_reason'] for x in routes)),coverage_states=dict(collections.Counter(x['review_state'] for x in coverage)),official_source_review_facilities=len(sourceq),prior_stop_facilities=len(blocked),verified_checkpoint_sources=len(verified),requests=0,published=False,reference_labels_used=False)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(summary,ensure_ascii=False));return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--checkpoint',required=True);p.add_argument('--followup',required=True);p.add_argument('--out',required=True);run(**vars(p.parse_args()))
