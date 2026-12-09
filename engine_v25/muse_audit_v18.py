"""Offline development replay. Does not publish, crawl, or call AI. Labels never enter inputs."""
import argparse, collections, hashlib, json, re, unicodedata, zipfile
from pathlib import Path
from datetime import date
from urllib.parse import urlsplit

OPEN={'open_wording','conditional_open'}
STATUSES=OPEN|{'requirements_only','closed','expired','historical','same_job_conflict','unknown'}
SCOPES={'explicit_target','contextual_target','explicit_option','other_facility','unknown'}
ROLE=re.compile(r'医師|医員|ドクター|専門医|(?:内科|外科|眼科|皮膚科|麻酔科|精神科|小児科|耳鼻咽喉科)医|\bphysicians?\b|\bdoctors?\b',re.I)
HIRE=re.compile(r'募集|採用|求人|応募|recruit|hiring|vacancy',re.I)
# Negative checks are warnings, not a second semantic classifier. Mixed-role quotes go to review.
CLOSE=re.compile(r'募集.{0,12}(?:終了|休止|停止|締切|締め切|していません|しておりません|行っておりません|ありません|なし)|受付終了|充足|not recruiting|no vacancies|applications? (?:are )?closed',re.I)
NON_EMPLOY=re.compile(r'加盟募集|FCネットワーク|開業支援|開業希望医|医師派遣|患者モニター',re.I)
MULTI=re.compile(r'別施設|関連施設|法人内|グループ内|配属先未定|勤務地未定|他院勤務|複数施設|各院|いずれか|転勤|派遣先')

def norm(s):return unicodedata.normalize('NFKC',s or '')
def compact(s):return re.sub(r'\s+','',norm(s))
def host(s):return (urlsplit(s).hostname or '').lower().removeprefix('www.')
def digest(v):return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def save(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def loadz(z,n):return json.loads(z.read(n).decode('utf-8-sig'))
def load_answers(z,packets):
    bydigest={p['packet_digest']:p for p in packets};out={};seen=set()
    for n in z.namelist():
        if not n.lower().endswith('.json') or n.startswith('__MACOSX/'):continue
        a=loadz(z,n);d=a['packet_digest']
        if d not in bydigest or d in seen:raise ValueError('answer packet mismatch or duplicate')
        seen.add(d);known={b['bundle_id'] for b in bydigest[d]['bundles']}
        for r in a['results']:
            bid=r['bundle_id']
            if bid not in known or bid in out:raise ValueError('answer bundle mismatch or duplicate')
            out[bid]=r['answer']
    allids={b['bundle_id'] for p in packets for b in p['bundles']}
    if set(out)!=allids:raise ValueError('missing v17 answers')
    return out

def prepare(capture_zip,answers_zip):
    with zipfile.ZipFile(capture_zip) as z,zipfile.ZipFile(answers_zip) as a:
        whole=loadz(z,'capture/muse_input.json');packets=[loadz(z,n) for n in z.namelist() if re.fullmatch(r'muse_batches/packet_\d+\.json',n)]
        if any(x['packet_digest']!=digest(x['bundles']) for x in packets):raise ValueError('batch digest mismatch')
        grouped=[b for x in packets for b in x['bundles']]
        if len(grouped)!=len(whole['bundles']) or {b['bundle_id']:b for b in grouped}!={b['bundle_id']:b for b in whole['bundles']}:raise ValueError('batch source mismatch')
        raw=load_answers(a,packets)
        obs={o['facility']['facility_id']:o for o in (json.loads(l) for l in z.read('capture/observations.jsonl').splitlines())}
    if whole['packet_digest']!=digest(whole['bundles']):raise ValueError('capture digest')
    if len(obs)!=100 or len(whole['facilities'])!=100 or len(whole['bundles'])!=400:raise ValueError('unexpected fixed cohort')
    byfac=collections.defaultdict(list);reason_counts=collections.Counter()
    for b in whole['bundles']:
        t=[e['text'] for e in b['evidence']];k=raw[b['bundle_id']]['kind']
        near=any(ROLE.search(s) and any(HIRE.search(q) for q in t[max(i-4,0):i+5]) for i,s in enumerate(t))
        reason=k if k in {'jobs','unknown'} else 'lexical_rescue' if near else None
        if reason:byfac[b['facility_id']].append((b,reason));reason_counts[reason]+=1
    result=[];manifest=[]
    for f in sorted(whole['facilities'],key=lambda f:(f['prefecture'],f['facility_id'])):
        fid=f['facility_id'];o=obs[fid];chosen=byfac[fid]
        pages=[];url_to_page={}
        for p in o['pages']:
            # Preserve raw observed identity hints, not fabricated evidence. No reference labels.
            url=p['url'];pid=f'P{len(pages)+1:02d}'
            if url in url_to_page:raise ValueError('duplicate observed URL')
            url_to_page[url]=pid
            pages.append({'page_id':pid,'url':url,'from_url':p.get('from_url'),'link_label':p.get('link_label',''),'root_url':p.get('root_url'),'root_provenance':p.get('root_provenance'),'identity':p.get('identity',{}),'identity_context':p.get('identity_context',[]),'checked_at':p.get('checked_at')})
        sources=[]
        for b,reason in chosen:
            sources.append({'source_id':f'S{len(sources)+1:02d}','page_id':url_to_page[b['url']],'bundle_id':b['bundle_id'],'url':b['url'],'observation_date':b['observation_date'],'source_incomplete':b['source_incomplete'],'selection_reason':reason,'evidence':b['evidence'],'prior_judgment_hint':raw[b['bundle_id']]})
        manifest.append({'facility_id':fid,'source_count':len(sources),'observed_page_count':len(pages),'capture_status':o['capture_status'],'manual_lead_count':len(o['result'].get('manual_leads',[]))})
        if sources:
            result.append({'facility':f,'capture_status':o['capture_status'],'official_status':o['result'].get('official_status'),'manual_lead_count':len(o['result'].get('manual_leads',[])),'page_index':pages,'sources':sources})
    return result,manifest,dict(reason_counts)

def packets(facilities,limit=160000,max_sources=24):
    result=[];current=[]
    def emit(items):
        if items:result.append({'schema_version':'1.8-audit','packet_digest':digest(items),'facilities':items})
    for f in facilities:
        trial=current+[f]
        if current and (len(json.dumps(trial,ensure_ascii=False,separators=(',',':')).encode())>limit or sum(len(x['sources']) for x in trial)>max_sources):emit(current);current=[f]
        else:current=trial
    emit(current);return result

def anchor_names(f):
    n=compact(f['name']);out={n};parts=norm(f['name']).split()
    if len(parts)>1 and re.search(r'法人|大学|組合|機構',parts[0]):out.add(compact(parts[-1]))
    for pre in ('独立行政法人国立病院機構','独立行政法人地域医療機能推進機構'):
        if n.startswith(pre):out.add(n[len(pre):])
    return {x for x in out if len(x)>=4}

def contextual_path(f,source,page_ids):
    pages={p['page_id']:p for p in f['page_index']};urls={p['url']:p for p in pages.values()}
    p=pages[source['page_id']];start=p;master=f['facility']['website'];chain=[];visited=set();h=host(master);root_path=urlsplit(master).path.rstrip('/')
    if not h or f.get('official_status')!='verified_name_match':return False
    while p and p['page_id'] not in visited:
        visited.add(p['page_id']);chain.append(p)
        path=urlsplit(p['url']).path
        if host(p['url'])!=h or p.get('root_provenance')!='master' or (root_path and path!=root_path and not path.startswith(root_path+'/')):return False
        parent=p.get('from_url')
        if not parent:break
        p=urls.get(parent)
        if p is None:return False
    if not chain or chain[-1].get('from_url'):return False
    root=chain[-1];root_url=root['url'];master_root=master.rstrip('/')
    # Allow http/https and www canonicalization, but not unrelated roots or loops.
    if host(root_url)!=h or urlsplit(root_url).path.rstrip('/')!=urlsplit(master_root).path.rstrip('/') or urlsplit(root_url).query!=urlsplit(master_root).query:return False
    root_id=root['identity'].get('whole_page',{});start_id=start['identity'].get('whole_page',{})
    return bool(root['page_id'] in page_ids and start['page_id'] in page_ids and root_id.get('name') and (root_id.get('address') or root_id.get('phone')) and start_id.get('name'))

def stale_asof(text,observed):
    # Explicit past reference date only, not a generic publication date or start date.
    for m in re.finditer(r'(20\d{2}|令和\s*\d+)年\s*(?:(\d{1,2})月\s*(?:(\d{1,2})日)?)?\s*(?:現在|時点)',norm(text)):
        year=2018+int(re.search(r'\d+',m[1])[0]) if m[1].startswith('令和') else int(m[1])
        try:
            d=date.fromisoformat(observed)
            if m[3] and date(year,int(m[2]),int(m[3]))<d:return True
            if m[2] and not m[3] and (year,int(m[2]))<(d.year,d.month):return True
            if not m[2] and year<d.year:return True
        except ValueError:continue
    return False

def verify_facility(f,answer):
    sources={s['source_id']:s for s in f['sources']};pages={p['page_id']:p for p in f['page_index']}
    evidence={f'{sid}:{e["id"]}':(s,e['text']) for sid,s in sources.items() for e in s['evidence']}
    if len(evidence)!=sum(len(s['evidence']) for s in sources.values()):raise ValueError('duplicate evidence')
    if answer.get('facility_id')!=f['facility']['facility_id']:raise ValueError('facility mismatch')
    reviewed=answer.get('reviewed_source_ids',[])
    if not isinstance(reviewed,list) or len(set(reviewed))!=len(reviewed) or not set(reviewed)<=set(sources):raise ValueError('source coverage')
    complete=set(reviewed)==set(sources);results=[]
    def get(j,k,required=False):
        rs=j.get(k,[])
        if not isinstance(rs,list) or len(set(rs))!=len(rs) or not set(rs)<=set(evidence) or required and not rs:raise ValueError(k)
        if any(r.split(':',1)[0] not in reviewed for r in rs):raise ValueError('unreviewed reference')
        return rs
    for j in answer.get('jobs',[]):
        issues=[];status=j.get('status');scope=j.get('scope')
        try:
            if status not in STATUSES or scope not in SCOPES:raise ValueError('invalid enum')
            role=get(j,'role_refs',True);st=get(j,'status_refs',status!='unknown');sc=get(j,'scope_refs',scope in {'explicit_target','contextual_target','explicit_option','other_facility'});fields=get(j,'field_refs');conflicts=get(j,'conflict_refs');identity=j.get('identity_page_ids',[])
            if not isinstance(identity,list) or len(set(identity))!=len(identity) or not set(identity)<=set(pages):raise ValueError('identity_page_ids')
            def text(rs):return '\n'.join(evidence[r][1] for r in rs)
            def page_set(rs):return {evidence[r][0]['page_id'] for r in rs}
            # Citation text is checked for literal fields only. No positive keyword gate.
            fields_out={}
            for k,rs in [('specialty',fields+role),('employment',fields+role),('workplace',sc)]:
                val=j.get(k,'')
                if not isinstance(val,str) or val and not any(val in evidence[r][1] for r in rs):issues.append('unsupported_'+k);val=''
                fields_out[k]=val
            if status in OPEN:
                if not page_set(role)&page_set(st):issues.append('role_status_different_pages')
                if conflicts:issues.append('conflicting_evidence')
                if CLOSE.search(norm(text(st))):issues.append('possible_closure_in_status_evidence')
                if any(stale_asof(evidence[r][1],evidence[r][0]['observation_date']) for r in st):issues.append('possible_historical_status')
                if NON_EMPLOY.search(norm(text(role+st+sc))):issues.append('possible_nonemployment')
                if re.search(r'(?:研修医|専攻医|歯科医師|医師事務|医師補助)',text(role)) and not ROLE.search(re.sub(r'研修医師?|専攻医|歯科医師|医師事務|医師補助','',text(role))):issues.append('possible_excluded_role')
                if scope in {'explicit_target','explicit_option'}:
                    work=fields_out['workplace'];targets=anchor_names(f['facility']);match=bool(work and (compact(work) in targets or scope=='explicit_option' and any(n in compact(work) for n in targets)))
                    if not match:issues.append('explicit_name_unverified')
                    if not page_set(role)&page_set(st)&page_set(sc):issues.append('scope_different_page')
                    if scope=='explicit_target' and MULTI.search(norm(text(sc))):issues.append('possible_multi_site_scope')
                elif scope=='contextual_target':
                    # No invented named workplace. Context is a weaker candidate tier.
                    if fields_out['workplace']:issues.append('contextual_with_explicit_workplace')
                    if MULTI.search(norm(text(sc+role+st))):issues.append('possible_multi_site_scope')
                    common=page_set(role)&page_set(st)&page_set(sc)
                    if not any(contextual_path(f,s,set(identity)) for s in sources.values() if s['page_id'] in common):issues.append('identity_chain_unverified')
                # Empty or uncertain scope is never a target candidate.
            # Missing/unsupported non-scope fields do not erase a valid vacancy candidate.
            blockers=[i for i in issues if i not in {'unsupported_specialty','unsupported_employment'}]
            tier='review' if blockers or not complete else scope if status in OPEN else 'not_open'
            if tier in {'other_facility','unknown'}:tier='review' if tier=='unknown' else tier
            results.append({'status':status,'scope_claim':scope,'tier':tier,'issues':issues,**fields_out,'role_refs':role,'status_refs':st,'scope_refs':sc,'field_refs':fields,'identity_page_ids':identity,'conflict_refs':conflicts,'evidence':{r:evidence[r][1] for r in set(role+st+sc+fields+conflicts)},'verified_vacancy':False})
        except (ValueError,KeyError,TypeError,AttributeError):results.append({'tier':'review','issues':['invalid_job_evidence'],'verified_vacancy':False})
    return {'facility_id':answer['facility_id'],'complete':complete,'jobs':results,'selected_sources':len(sources),'reviewed_sources':len(reviewed),'source_scope_complete':False,'verified_vacancy':False}

def verify_packet(packet,answer):
    if packet['schema_version']!='1.8-audit' or packet['packet_digest']!=digest(packet['facilities']) or answer['packet_digest']!=packet['packet_digest']:raise ValueError('digest mismatch')
    byid={f['facility']['facility_id']:f for f in packet['facilities']};out={}
    for a in answer['results']:
        fid=a['facility_id']
        if fid not in byid or fid in out:raise ValueError('unknown or duplicate facility')
        out[fid]=verify_facility(byid[fid],a)
    for fid in set(byid)-set(out):out[fid]={'facility_id':fid,'complete':False,'jobs':[],'selected_sources':len(byid[fid]['sources']),'reviewed_sources':0,'source_scope_complete':False,'verified_vacancy':False}
    return list(out.values())

if __name__=='__main__':
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='cmd',required=True)
    p=sub.add_parser('prepare');p.add_argument('--capture',required=True);p.add_argument('--answers',required=True);p.add_argument('--out',required=True)
    p=sub.add_parser('verify');p.add_argument('--packet',required=True);p.add_argument('--answers',required=True);p.add_argument('--out',required=True)
    a=ap.parse_args()
    if a.cmd=='prepare':
        fs,manifest,reasons=prepare(a.capture,a.answers);out=Path(a.out);out.mkdir(parents=True,exist_ok=True);idx=[]
        for i,p in enumerate(packets(fs),1):
            name=f'audit_{i:02d}.json';save(out/name,p);idx.append({'file':name,'packet_digest':p['packet_digest'],'facilities':len(p['facilities']),'sources':sum(len(f['sources']) for f in p['facilities']),'compact_bytes':len(json.dumps(p,ensure_ascii=False,separators=(',',':')).encode())})
        save(out/'index.json',idx);save(out/'audit_manifest.json',manifest);print(json.dumps({'facilities':len(fs),'sources':sum(len(f['sources']) for f in fs),'reasons':reasons,'packets':idx},ensure_ascii=False))
    else:save(a.out,verify_packet(json.loads(Path(a.packet).read_text(encoding='utf-8-sig')),json.loads(Path(a.answers).read_text(encoding='utf-8-sig'))))
