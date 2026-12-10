"""V3.9.1: bounded identity recovery and review-only recruitment leads.
Never recheck policy-denied, robots-failed or changed master routes.
No guessed URLs, external traversal, reference labels or publication.
"""
import argparse,collections,csv,hashlib,json,os,re,time,unicodedata
from pathlib import Path
from urllib.parse import urlsplit,unquote
from discovery_review_v39 import classify_link,classify_text,safe_url,norm,write_csv,third_party
import clinic_discovery as clinic
import hospital_live_review as live
import discover
from pilot_v29_external import IntegrityFetcher
from pilot_v15 import blind_meta
from pilot_v33 import guarded_api
from pilot_v182 import scope_path,SKIP
from structured_evidence_v13 import phones,address_key
from clinic_rollout import HostLocks

INPUT_SHA='6a82f3ca4a62909cadbc729133633157625b5e1560f4b91b1bf610f296920832'
IDENTITY_REASONS={'homepage_facility_attribution_uncertain','preflight:facility_identity_review'}
VARIANTS=str.maketrans({'﨑':'崎','髙':'高','濵':'浜','濱':'浜','邊':'辺','邉':'辺','德':'徳','惠':'恵','神':'神','福':'福','塚':'塚','館':'館'})
CORP=re.compile(r'^(?:医療法人(?:社団|財団)?|社会医療法人(?:社団|財団)?|特定医療法人(?:社団|財団)?|一般財団法人|公益財団法人|財団法人|社会福祉法人)')
IDENTITY_LINK=re.compile(r'^(?:当院について|病院概要|病院案内|施設概要|施設案内|医院案内|医院概要|クリニック案内|クリニック紹介|アクセス|交通アクセス|所在地|交通案内|病院紹介|当院紹介|医療機関概要)(?:[・/ ](?:アクセス|病院概要|交通案内))?$')
TERMS=re.compile(r'利用規約|サイトのご利用|サイト利用|サイトポリシー|著作権について|利用条件|terms of (?:use|service)|site policy',re.I)
RESTRICT=re.compile(r'(?:automated (?:access|requests|collection)|scraping|crawling).{0,100}(?:prohibited|not allowed|not permitted|forbidden)|(?:prohibit|must not).{0,100}(?:scraping|crawling|automated access)',re.I)
INTERACTION=re.compile(r'(?:^|/)(?:apply|entry|form|login|contact|inquiry|register|reserve|reservation|submit|confirm|send|input|search)(?:/|[._-]|$)',re.I)

def category(reason):
    r=reason.removeprefix('prior_unavailable_review:')
    if r in IDENTITY_REASONS:return 'identity_review'
    if 'denied' in r or r in ('robots_disallow','possible_usage_restriction') or re.search(r'HTTP (?:401|403|429)',r):return 'policy_no_retry'
    if 'robots' in r:return 'robots_no_retry'
    if 'redirect' in r or '404' in r:return 'master_url_manual'
    return 'other_manual'
def keyname(s):
    return re.sub(r'[\s・〈〉《》「」()（）]', '', norm(s).translate(VARIANTS))
def name_aliases(name):
    # Only an explicitly separated legal-entity prefix may be removed.
    full=keyname(name);parts=norm(name).split();out={full}
    if len(parts)>=2 and CORP.match(parts[0]) and len(keyname(parts[-1]))>=4:out.add(keyname(parts[-1]))
    return {x for x in out if len(x)>=4}
def identity_evidence(f,text):
    t=keyname(text);pn=re.sub(r'\D','',norm(f.get('phone','')))
    addr=address_key(f.get('address',''));ad=address_key(text)
    phone=bool(len(pn) in (10,11) and pn in phones(text))
    address=bool(len(addr)>=10 and re.search(r'\d',addr) and re.search(re.escape(addr)+r'(?![\d-])',ad))
    name=any(x in t for x in name_aliases(f['name']))
    # Two independent contact fields suffice for navigation-only evidence,
    # not a confirmed assignment. Never accept a name or short suffix alone.
    return dict(name=name,phone=phone,address=address,supported=bool(name and (phone or address) or phone and address))
def scope(u,root):
    if not safe_url(u) or not safe_url(root):return False
    p=urlsplit(u);r=urlsplit(root)
    if live.host(u)!=live.host(root) or (r.scheme=='https' and p.scheme!='https') or p.query or p.fragment:return False
    if (p.port or (443 if p.scheme=='https' else 80))!=(443 if p.scheme=='https' else 80):return False
    return scope_path(u,root) and not INTERACTION.search(unquote(p.path)) and not re.search(r'\.(?:pdf|zip|xml|docx?|xlsx?|js|png|jpe?g|gif)$',p.path,re.I)
def prepare(path):
    b=Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest()!=INPUT_SHA:raise ValueError('input cohort hash mismatch')
    with Path(path).open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    if len(rows)!=140 or len({r['facility_id'] for r in rows})!=140:raise ValueError('cohort size/identity')
    unresolved=[]
    for r in rows:
        if r['priority']!='0' or not r['capture_stop_reason']:continue
        c=category(r['capture_stop_reason'])
        unresolved.append(dict(blind_meta(r),capture_stop_reason=r['capture_stop_reason'],recovery_category=c,automated_identity_recheck=c=='identity_review',manual_search_text=' '.join((r['name'],r['address'],'公式 医師 採用')),recruitment_status='要確認',absence_proven=False,verified_vacancy=False,auto_publish=False))
    return unresolved

def recover(f,fetcher,*,max_identity=2,max_recruit=5,now=live.now):
    root=f['website'];result=dict(blind_meta(f),identity_supported=False,identity_proofs=[],pages=[],review_leads=[],reason='',requests=0,verified_vacancy=False,auto_publish=False)
    terms_checked=set();seen=set();leads={}
    def links(u,p):
        return [(clinic.clean_link(u,h),norm(l)) for h,l in p.links]
    def get(u,*,policy=False):
        if not scope(u,root):raise live.Deferred('outside_facility_scope')
        final,p=fetcher.page(u)
        if not scope(final,root):raise live.Deferred('redirect_scope_review')
        if clinic.RESTRICTIONS.search(p.all_text) or discover.DENY.search(p.all_text) or RESTRICT.search(p.all_text):fetcher.stop_host(final,'possible_usage_restriction')
        if not policy:
            es=links(final,p)
            terms={v for v,l in es if TERMS.search(l) and v!=final}
            if len(terms|terms_checked)>2:raise live.Deferred('terms_scope_review')
            for v in sorted(terms-terms_checked):
                dest,doc=get(v,policy=True)
                more={x for x,l in links(dest,doc) if TERMS.search(l) and x not in (dest,v,final)}
                if more-(terms|terms_checked):raise live.Deferred('terms_nested_review')
                terms_checked.add(v)
        seen.update((u,final));return final,p
    def record(u,p,stage):
        at=now().isoformat()
        e=identity_evidence(f,p.all_text)
        result['identity_proofs'].append(dict(url=u,stage=stage,**e))
        if stage in ('root','identity') and e['supported']:result['identity_supported']=True
        es=links(u,p);result['pages'].append(dict(url=u,checked_at=at,stage=stage,identity=e,links=[dict(url=v,label=l) for v,l in es if safe_url(v)][:10000]))
        def add(v,lv,why,quote):
            if not lv:return
            if not safe_url(v) or third_party(v):return
            k=(v,u,why,norm(quote)[:300])
            leads[k]=dict(facility_id=f['facility_id'],name=f['name'],website=root,review_url=v,evidence_url=u,evidence_quote=k[-1],evidence_kind=why,observed_at=at,raw_priority=lv)
        for v,l in es:
            if safe_url(v):
                lv,why=classify_link(v,l,u);add(v,lv,why,l)
        for x in p.structure.units:
            h=' '.join(y.get('text','') for y in x.get('heading_path',[]));lv,why=classify_text(u,x['text'],x.get('kind','text'),h)
            if stage=='root' and lv==3:lv=2;why='physician_recruitment_home_text'
            add(u,lv,why,x['text'])
        return es
    try:
        u,p=get(root);es=record(u,p,'root')
        if not result['identity_supported']:
            # Follow only explicit same-facility identity/about/access links.
            for v,l in sorted(set(es)):
                if result['identity_supported'] or max_identity<=0:break
                if v in seen or not scope(v,root) or not IDENTITY_LINK.fullmatch(l):continue
                max_identity-=1
                try:
                    dest,doc=get(v);record(dest,doc,'identity')
                except live.Deferred as e:
                    if 'terms' in str(e) or 'robots' in str(e) or 'budget' in str(e):raise
        if result['identity_supported']:
            # Expand only the recruitment links already present in captured pages.
            while max_recruit>0:
                q=[(r['raw_priority'],r['review_url']) for r in leads.values() if r['review_url'] not in seen and scope(r['review_url'],root)]
                if not q:break
                _,v=sorted(q,key=lambda x:(-x[0],x[1]))[0];max_recruit-=1;seen.add(v)
                try:
                    dest,doc=get(v);record(dest,doc,'recruitment')
                except live.Deferred as e:
                    if 'terms' in str(e) or 'robots' in str(e) or 'budget' in str(e):raise
        result['reason']='identity_supported_review' if result['identity_supported'] else 'identity_unresolved_links_review'
    except (PermissionError,live.Deferred,ValueError,OSError,UnicodeError) as e:
        result['reason']=str(e)[:200];result['policy_or_error_stop']=True
    finally:
        result['requests']=fetcher.requests
    # Earlier observed leads survive but never promote if identity/policy unresolved.
    for r in leads.values():
        level=r['raw_priority'] if result['identity_supported'] and not result.get('policy_or_error_stop') else 1
        result['review_leads'].append(dict(r,priority=level,classification={1:'要確認（中）',2:'要確認（高）',3:'医師採用関連原文あり'}[level],identity_supported=result['identity_supported'],capture_stop_reason=result['reason'],recruitment_status='要確認',verified_vacancy=False,auto_publish=False))
    result['review_leads'].sort(key=lambda x:(-x['priority'],x['review_url'],x['evidence_url'],x['evidence_quote']))
    return result

def fetcher_for(api,denied,root,deadline):
    class Guarded(IntegrityFetcher):
        def raw(self,u):
            if not safe_url(u) or live.host(u)!=live.host(root) or urlsplit(u).query or urlsplit(u).fragment:raise live.Deferred('origin_or_url_review')
            p=urlsplit(u)
            if p.port not in (None,443 if p.scheme=='https' else 80):raise live.Deferred('port_review')
            if p.scheme=='http' and (urlsplit(root).scheme=='https' or getattr(self,'https_seen',False)):raise live.Deferred('https_downgrade_review')
            if p.scheme=='https':self.https_seen=True
            # Robots requests are the sole exception to facility path restrictions.
            if p.path!='/robots.txt' and not scope(u,root):raise live.Deferred('outside_facility_scope')
            return super().raw(u)
    return Guarded(api,denied,root,deadline)

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--out',required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    rows=prepare(a.input)
    write_csv(out/'unresolved_routing.csv',rows,list(rows[0]))
    counts=dict(collections.Counter(r['recovery_category'] for r in rows))
    selected=[r for r in rows if r['automated_identity_recheck']]
    if len(rows)!=38 or len(selected)!=12:raise ValueError('unexpected development scope')
    results=[]
    if not a.prepare_only:
        if os.getenv('V391_FREE_CONFIRMED')!='yes':p.error('confirm free allowance')
        api=guarded_api(discover.api);denied=clinic.denied_hosts(api);locks=HostLocks();deadline=time.monotonic()+17*60;discover.UA='MediscopePilot/1.6'
        for r in selected:
            fid=r['facility_id'];reason=''
            if fid in SKIP or live.host(r['website']) in denied:reason='prior_denied_no_retry'
            elif time.monotonic()>=deadline-25:reason='time_budget'
            else:
                fs=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
                if len(fs)!=1 or blind_meta(fs[0])!=blind_meta(r) or not fs[0]['website_url_valid']:reason='master_changed'
            if reason:res=dict(blind_meta(r),reason=reason,requests=0,identity_supported=False,review_leads=[],verified_vacancy=False,auto_publish=False)
            else:
                with locks.get(r['website']):res=recover(fs[0],fetcher_for(api,denied,r['website'],deadline))
            results.append(res)
            (out/'recovery_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    rs=[x for r in results for x in r['review_leads']]
    fields=list(rs[0]) if rs else ['facility_id','review_url','priority','recruitment_status']
    write_csv(out/'recovery_muse_urls.csv',rs,fields)
    summary=dict(unresolved_facilities=len(rows),reason_counts=counts,selected_identity=len(selected),attempted=len(results),new_candidate_facilities=len({r['facility_id'] for r in rs}),new_high_facilities=len({r['facility_id'] for r in rs if r['priority']>=2}),identity_supported=sum(r['identity_supported'] for r in results),candidate_evidence_rows=len(rs),requests=sum(r['requests'] for r in results),published=False,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
