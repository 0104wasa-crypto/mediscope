"""Retry only the V3.9.1 internal transport-state failures, with current policy.
Robots redirect state is independent of document redirect state.
No guessed URLs, cross-host expansion, denied/robots-failed retries, or publication.
"""
import argparse,collections,csv,hashlib,json,os,time
from pathlib import Path
from urllib.parse import urlsplit
import identity_recovery_v391 as old
from discovery_review_v39 import safe_url,write_csv,url_key,third_party
from pilot_v15 import blind_meta

PRIOR_SHA='adbb9548b9740c98f51006639929cc90c8baa289ac6c17939ccef0d79a9d96d9'
URLS_SHA='5abbb349f44bbfe992c03675ce799ec9b95a6374f89d9592281c79af3a545172'

def fetcher_for(api,denied,root,deadline):
    class Guarded(old.IntegrityFetcher):
        document_https=False
        checking_robots=False
        robots_https=False
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw);self.trace=[]
        def allowed(self,u):
            # Fresh state for each individual robots check/redirect chain.
            self.checking_robots=True;self.robots_https=False
            try:return super().allowed(u)
            finally:self.checking_robots=False
        def raw(self,u):
            p=urlsplit(u)
            if not safe_url(u) or old.live.host(u)!=old.live.host(root) or p.query or p.fragment:raise old.live.Deferred('origin_or_url_review')
            if p.port not in (None,443 if p.scheme=='https' else 80):raise old.live.Deferred('port_review')
            if p.scheme=='http' and (urlsplit(root).scheme=='https' or self.document_https or (self.checking_robots and self.robots_https)):raise old.live.Deferred('https_downgrade_review')
            if self.checking_robots:
                if p.path!='/robots.txt' and not old.scope(u,root):raise old.live.Deferred('outside_facility_scope')
                if p.scheme=='https':self.robots_https=True
            else:
                if not old.scope(u,root):raise old.live.Deferred('outside_facility_scope')
                if p.scheme=='https':self.document_https=True
            # Inherited transport still checks host, current deny registry,
            # request/time budgets, public IP, rate and HTTP denials.
            status,h,b=super().raw(u)
            self.trace.append(dict(kind='robots' if self.checking_robots else 'document',url=u,status=status))
            return status,h,b
    return Guarded(api,denied,root,deadline)

def verified(path,sha):
    b=Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest()!=sha:raise ValueError('input hash drift')
    return b

def prepare(input_path,prior_path):
    plan=old.prepare(input_path)
    prior=json.loads(verified(prior_path,PRIOR_SHA))
    target={r['facility_id']:r for r in plan if r['automated_identity_recheck']}
    if len(prior)!=len(target) or {r['facility_id'] for r in prior}!=set(target):raise ValueError('prior cohort drift')
    for r in prior:
        if blind_meta(r)!=blind_meta(target[r['facility_id']]) or r['verified_vacancy'] is not False or r['auto_publish'] is not False:raise ValueError('prior metadata drift')
    selected=[target[r['facility_id']] for r in prior if r['reason']=='https_downgrade_review' and r['requests']==2 and not r['pages'] and not r['review_leads'] and r['website'].startswith('http://')]
    if len(selected)!=6:raise ValueError('unexpected transport-only scope')
    return selected,prior

def merge(input_path,urls_path,prior,new,out):
    verified(input_path,old.INPUT_SHA);verified(urls_path,URLS_SHA)
    def read(p):
        with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    facilities=read(input_path);urls=read(urls_path)
    if len(facilities)!=140 or len(urls)!=337:raise ValueError('baseline size drift')
    by={r['facility_id']:r for r in facilities};extra=collections.defaultdict(list)
    for r in prior+new:
        fid=r['facility_id']
        if fid not in by or blind_meta(r)!=blind_meta(by[fid]):raise ValueError('recovery facility drift')
        for e in r['review_leads']:
            if e['facility_id']!=fid or e['auto_publish'] is not False or e['verified_vacancy'] is not False or e['recruitment_status']!='要確認' or not safe_url(e['review_url']) or not safe_url(e['evidence_url']) or third_party(e['review_url']):raise ValueError('invalid recovery lead')
            extra[fid].append(e)
    recovered=[]
    for fid,es in extra.items():
        f=by[fid];groups=collections.defaultdict(list)
        for e in es:groups[url_key(e['review_url'])].append(e)
        rr=[]
        for es in groups.values():
            e=max(es,key=lambda x:(x['priority'],x['observed_at']))
            rr.append(dict(blind_meta(f),review_url=e['review_url'],classification=e['classification'],priority=e['priority'],source_acquisition='原文確認状況は根拠参照',source_scope='施設帰属要確認',evidence_url=e['evidence_url'],evidence_quote=e['evidence_quote'],evidence_kind=e['evidence_kind'],specialty_hint='',employment_hint='',observed_at=e['observed_at'],latest_discovery_at=max(x['observed_at'] for x in es),capture_stop_reason=e['capture_stop_reason'],recruitment_status='要確認',verified_vacancy=False,auto_publish=False,proofs=es))
        rr.sort(key=lambda x:(-x['priority'],x['review_url']))
        if int(f['priority'])!=0:raise ValueError('expected previously unresolved facility')
        f.update(classification=rr[0]['classification'],priority=str(rr[0]['priority']),candidate_urls=str(len(rr)),physician_related_urls=str(sum(e['priority']>=2 for e in rr)),recruitment_entry_url=rr[0]['review_url'],review_urls=' | '.join(e['review_url'] for e in rr[:5]),capture_stop_reason=rr[0]['capture_stop_reason'])
        recovered.extend(rr)
    for r in new:
        if r['facility_id'] not in extra:by[r['facility_id']]['capture_stop_reason']=r['reason']
    facilities.sort(key=lambda x:(-int(x['priority']),x['facility_id']))
    allurls=urls+recovered;allurls.sort(key=lambda x:(-int(x['priority']),x['facility_id'],x['review_url']))
    for name,rs in [('all_facilities',facilities),('muse_facilities',[f for f in facilities if int(f['priority'])>0]),('muse_high',[f for f in facilities if int(f['priority'])>=2]),('muse_unresolved',[f for f in facilities if int(f['priority'])==0 and f['capture_stop_reason']])]:
        write_csv(out/(name+'.csv'),rs,list(facilities[0]))
    write_csv(out/'muse_urls.csv',allurls,list(urls[0]))
    summary=dict(facilities=len(facilities),candidate_facilities=sum(int(f['priority'])>0 for f in facilities),high_facilities=sum(int(f['priority'])>=2 for f in facilities),unresolved_facilities=sum(int(f['priority'])==0 and bool(f['capture_stop_reason']) for f in facilities),url_candidates=len(allurls),v391_recovered=len({r['facility_id'] for r in prior if r['review_leads']}),v392_recovered=len({r['facility_id'] for r in new if r['review_leads']}),identity_supported=sum(r['identity_supported'] for r in new),requests=sum(r['requests'] for r in new),published=False,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    return summary

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--urls',required=True);p.add_argument('--prior',required=True);p.add_argument('--out',required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    selected,prior=prepare(a.input,a.prior)
    write_csv(out/'transport_recheck_plan.csv',selected,list(selected[0]))
    results=[]
    if not a.prepare_only:
        if os.getenv('V392_FREE_CONFIRMED')!='yes':p.error('confirm free allowance')
        api=old.guarded_api(old.discover.api);denied=old.clinic.denied_hosts(api);locks=old.HostLocks();deadline=time.monotonic()+8*60;old.discover.UA='MediscopePilot/1.6'
        for r in selected:
            fid=r['facility_id'];reason=''
            if fid in old.SKIP or old.live.host(r['website']) in denied:reason='prior_denied_no_retry'
            elif time.monotonic()>=deadline-25:reason='time_budget'
            else:
                fs=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
                if len(fs)!=1 or blind_meta(fs[0])!=blind_meta(r) or not fs[0]['website_url_valid']:reason='master_changed'
            if reason:res=dict(blind_meta(r),reason=reason,requests=0,identity_supported=False,review_leads=[],verified_vacancy=False,auto_publish=False)
            else:
                with locks.get(r['website']):
                    t=fetcher_for(api,denied,r['website'],deadline)
                    res=old.recover(fs[0],t);res['transport_trace']=t.trace
            results.append(res)
            (out/'transport_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(merge(a.input,a.urls,prior,results,out),ensure_ascii=False))
if __name__=='__main__':main()
