"""V4.3 review-only role triage and registry-aware handoff.

Reads a normal V4.1 report and its private checkpoint, or a V4.2 review report
and the same checkpoint. Works on folders or archives. No network, reference
labels, master mutations, confirmed vacancies or automatic publication.
"""
import argparse,csv,collections,gzip,hashlib,io,json,re,unicodedata,zipfile
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit
OTHER=r'看護師|准看護|看護補助|看護助手|助産師|保健師|薬剤師|理学療法士|作業療法士|言語聴覚士|医療事務|医事課|事務員|事務職|受付|介護福祉士|介護士|介護職|臨床工学技士|臨床検査技師|診療放射線技師|放射線技師|ソーシャルワーカー|リハビリ助手|リハ助手|管理栄養士|歯科医師|研修医|専攻医|医師事務作業補助者'
NON=re.compile(OTHER)
DOC=re.compile(r'医師|医員|ドクター|勤務医|専門医|physician|doctor',re.I)
RECRUIT=re.compile(r'募集|採用|求人|職員公募')
ROLE_FIELD=re.compile(r'^\s*[【\[（(]?(?:募集職種|求人職種|応募職種|募集区分|職種(?:/仕事内容)?)[】\]）)]?\s*(?:[|:：*]\s*)?')
ROLE_HEADING=re.compile(r'^(?:【[^】]{1,16}】\s*)?(?:[●○・①②③④⑤\d.\s]*)(?:正・准)?(?:'+OTHER+r')(?:さん|スタッフ|職員)?(?:[\s（(【\[・/、,正職員常勤非常勤パートアルバイト]+[^。]{0,35})?$')
NAV=re.compile(r'(?:HOME|ホーム|トップ).{0,180}医師(?:の)?紹介.{0,180}(?:採用|求人)',re.I)

def require(condition,message):
    if not condition:raise ValueError(message)
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or ''))).strip()
def digest(b):return hashlib.sha256(b).hexdigest()
def key(u):
    p=urlsplit(u);return (p.scheme,p.netloc.lower(),p.path or '/',p.query)

def signal(page):
    """Use explicit role rows/role headings, not page-wide co-occurrence."""
    units=page.get('units',[]);other=[];doctor=[];ambiguous=False
    for i,v in enumerate(units):
        t=norm(v.get('text'));prev=norm(units[i-1].get('text')) if i else ''
        if not t or NAV.search(t):continue
        fld=ROLE_FIELD.match(t);prevfield=bool(ROLE_FIELD.fullmatch(prev))
        headfield=bool(ROLE_FIELD.fullmatch(norm(v.get('heading_path',[{}])[-1].get('text'))) if v.get('heading_path') else False)
        roletext=t[fld.end():].strip() if fld else t
        rolecontext=bool(fld and roletext or prevfield or headfield)
        cleaned=NON.sub('',roletext)
        if DOC.search(cleaned):
            if rolecontext and len(roletext)<=250 and not re.search(r'医師紹介|医師の紹介|医師の方|医師会|医師との|医師と連携',roletext) and (v.get('structure_integrity') or prevfield and units[i-1].get('structure_integrity')):
                doctor.append(t)
            if not re.search(r'医師(?:の)?紹介|医師一覧|医師事務|医師会|医師の処方|医師と(?:連携|協働)|医師による|医師(?:、[^。]{0,40})?とともに',t):ambiguous=True
        if NON.search(roletext) and not DOC.search(cleaned) and len(t)<=250 and (rolecontext or ROLE_HEADING.fullmatch(t) or RECRUIT.search(t) and len(t)<=85):other.append(t)
    for e in page.get('observed_links',[]):
        l=norm(e.get('link_label'));path=urlsplit(e.get('url','')).path
        if DOC.search(NON.sub('',l)) and not re.search(r'医師(?:の)?紹介|医師一覧|医師会|医師事務',l):ambiguous=True
        if re.search(r'(?:recruit|career|job|saiyo|bosyu).{0,60}(?:doctor|physician)',path,re.I) and not re.search(r'resident|training',path,re.I):ambiguous=True
    return {'doctor_role_quotes':list(dict.fromkeys(doctor))[:5],'other_role_quotes':list(dict.fromkeys(other))[:5],'ambiguous_doctor':ambiguous}

class Archive:
    def __init__(self,path):self.path=Path(path);self.z=None
    def __enter__(self):
        if not self.path.is_dir():self.z=zipfile.ZipFile(self.path)
        return self
    def __exit__(self,*args):
        if self.z:self.z.close()
    def read(self,n):
        p=PurePosixPath(n)
        require(not p.is_absolute() and '..' not in p.parts and '\\' not in n,'unsafe archive path')
        if self.z:return self.z.read(n)
        fp=(self.path/n).resolve()
        require(fp.is_relative_to(self.path.resolve()),'outside archive')
        return fp.read_bytes()
    def exists(self,n):return n in self.z.namelist() if self.z else (self.path/n).is_file()

def read(z,n):return list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig'))))
def write(p,rows,fields):
    with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in rows:
            w.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for k,v in r.items()})
def load_records(z):
    m=json.loads(z.read('manifest.json'));r={}
    for n,h in m['files'].items():
        if n.startswith('records/') and n.endswith('.json'):
            b=z.read(n);require(digest(b)==h,'record hash drift');v=json.loads(b);fid=v['facility']['facility_id']
            require(fid not in r,'duplicate record');r[fid]=v
    require(len(r)==m['facility_count'],'checkpoint facility count drift')
    return m,r

def load_report(path):
    with Archive(path) as z:
        if z.exists('all_facilities_with_routes.csv'):
            return read(z,'all_facilities_with_routes.csv'),read(z,'muse_primary_urls.csv'),read(z,'registry_routes_all_master.csv')
        # Normal production-oriented discovery output: apply reviewed registry
        # and proof refinements as a postprocessing stage, not a new crawl.
        from organization_review_v42 import routes,refine,enrich,read_json,REG,MASTER
        fs=read(z,'handoff/all_facilities.csv');us=read(z,'handoff/muse_primary_urls.csv')
        master=read_json(MASTER);require(master['facility_count']==len(master['facilities']),'master count drift')
        rr,unmatched=routes(read_json(REG),master['facilities'])
        primary,secondary,changes=refine(us)
        fs,stale=enrich(fs,primary,rr)
        return fs,primary,rr

def combined_queue(f,q):
    if q in ('doctor_priority','doctor_role_list_review'):return 'captured_doctor_priority'
    if int(f['registry_supported_doctor_route_count']):return 'registry_doctor_route'
    if q=='general_review':return 'general_review'
    if int(f['registry_route_count']):return 'registry_portal_review'
    return q

def run(report,checkpoint,out):
    out=Path(out);out.mkdir(exist_ok=False)
    fs,urls,registry=load_report(report)
    ids={x['facility_id'] for x in fs}
    require(bool(fs) and len(ids)==len(fs),'duplicate or empty facilities')
    require(all(x['facility_id'] in ids for x in urls),'orphan URL')
    require(all(str(x['verified_vacancy'])=='False' and str(x['auto_publish'])=='False' and x['recruitment_status']=='要確認' for x in fs+urls),'publication drift')
    by=collections.defaultdict(list);changes=[];verified=0
    with Archive(checkpoint) as z:
        m,records=load_records(z);require(set(records)==ids,'checkpoint cohort drift')
        for f in fs:
            r=records[f['facility_id']]
            require(all((r['facility'].get(k) or '')==f[k] for k in ('name','address','website','prefecture','facility_type')),'master metadata drift')
        for u in urls:
            x=dict(u,role_review='unchanged',role_evidence='',role_evidence_sha256='',role_evidence_at='');r=records[u['facility_id']];by[u['facility_id']].append(x)
            if int(u['priority'])!=1:continue
            p=next((p for p in r.get('pages',[]) if p.get('source_kind','html')=='html' and key(p['url'])==key(u['review_url'])),None)
            if not p:continue
            s=next((s for s in r['snapshots'] if s['url']==p['url'] and s['checked_at']==p['checked_at']),None)
            if not s:continue
            b=z.read(s['raw_file']);require(digest(b)==m['files'][s['raw_file']],'compressed snapshot hash drift')
            raw=gzip.decompress(b);require(digest(raw)==s['sha256'] and len(raw)==s['bytes'],'raw snapshot hash drift');verified+=1
            sig=signal(p)
            if sig['doctor_role_quotes'] and r.get('identity_strength')=='name_contact':
                x.update(role_review='explicit_doctor_role_list',role_evidence=' | '.join(sig['doctor_role_quotes']))
            elif sig['other_role_quotes'] and not sig['ambiguous_doctor'] and not p.get('links_truncated'):
                x.update(role_review='other_role_body_secondary',role_evidence=' | '.join(sig['other_role_quotes']))
            if x['role_review']!='unchanged':
                x.update(role_evidence_sha256=s['sha256'],role_evidence_at=s['checked_at']);changes.append(x)
    result=[]
    for f in fs:
        rs=by[f['facility_id']];secondary=[x for x in rs if x['role_review']=='other_role_body_secondary']
        main=[x for x in rs if x['role_review']!='other_role_body_secondary'];explicit=[x for x in main if x['role_review']=='explicit_doctor_role_list'];q=f['refined_handoff_queue']
        if q=='general_review' and explicit:q='doctor_role_list_review'
        elif q=='general_review' and rs and not main and int(f['registry_route_count'])==0:q='other_role_body_secondary'
        result.append(dict(f,previous_review_queue=f['review_queue'],role_review_queue=q,combined_review_queue=combined_queue(f,q),main_url_count=len(main),secondary_body_url_count=len(secondary),main_review_urls=' | '.join(x['review_url'] for x in main),explicit_doctor_role_urls=' | '.join(x['review_url'] for x in explicit)))
    allurls=[x for rs in by.values() for x in rs];main=[x for x in allurls if x['role_review']!='other_role_body_secondary'];secondary=[x for x in allurls if x['role_review']=='other_role_body_secondary']
    fields=list(result[0]);uf=list(allurls[0]) if allurls else ['facility_id','review_url','role_review','role_evidence','role_evidence_sha256','role_evidence_at']
    primary={'doctor_priority','doctor_role_list_review','general_review'};combined_high={'captured_doctor_priority','registry_doctor_route'};combined_main=combined_high|{'general_review'}
    for name,rs in [('all_facilities',result),('muse_primary_facilities',[x for x in result if x['role_review_queue'] in primary]),('muse_secondary_facilities',[x for x in result if x['role_review_queue']=='other_role_body_secondary']),('muse_registry_review',[x for x in result if int(x['registry_route_count'])>0]),('muse_unresolved',[x for x in result if x['role_review_queue']=='unresolved']),('muse_priority_combined',[x for x in result if x['combined_review_queue'] in combined_high]),('muse_primary_combined',[x for x in result if x['combined_review_queue'] in combined_main]),('muse_dispatch',[x for x in result if x['combined_review_queue'] in combined_main|{'registry_portal_review','unresolved'}])]:write(out/(name+'.csv'),rs,fields)
    for name,rs in [('all_review_urls',allurls),('muse_primary_urls',main),('secondary_other_role_urls',secondary),('role_evidence_changes',changes)]:write(out/(name+'.csv'),rs,uf)
    write(out/'registry_routes_all_master.csv',registry,list(registry[0]) if registry else ['facility_id','review_url'])
    fresh=[x for x in result if x.get('cohort','').startswith('fresh_')]
    summary=dict(facilities=len(fs),verified_page_checks=verified,old_urls=len(urls),primary_urls=len(main),secondary_urls=len(secondary),queues=dict(collections.Counter(x['role_review_queue'] for x in result)),fresh_queues=dict(collections.Counter(x['role_review_queue'] for x in fresh)),combined_queues=dict(collections.Counter(x['combined_review_queue'] for x in result)),fresh_combined_queues=dict(collections.Counter(x['combined_review_queue'] for x in fresh)),new_requests=0,published=False,reference_labels_used=False)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--report',required=True);p.add_argument('--checkpoint',required=True);p.add_argument('--out',required=True);a=p.parse_args();run(a.report,a.checkpoint,a.out)
