"""Focused organization preflight on already known V3.3 development facilities.
No reference labels, broad recapture, AI, application actions, or publication.
"""
import argparse,collections,json,os,time
from pathlib import Path
import pilot_v25 as v25
import pilot_v27 as v27
from pilot_v33 import load_rows,guarded_api
from pilot_v15 import blind_meta
from pilot_v29_external import IntegrityFetcher
from structured_evidence_v13 import phones,address_key
from organization_leads_v35 import legal_match
from organization_preflight_v36 import preflight

def targets():
    rows=load_rows();registry=json.loads(Path('validation/organization_registry_review_v35.json').read_text(encoding='utf-8'))
    selected=[(r,g) for r in rows for g in registry if legal_match(r['name'],g['legal_name_aliases'])]
    if not 1<=len(selected)<=4 or len({r['facility_id'] for r,g in selected})!=len(selected):raise ValueError('organization development target count')
    return sorted(selected,key=lambda x:x[0]['facility_id'])
def main():
    p=argparse.ArgumentParser();p.add_argument('--prepare-only',action='store_true');a=p.parse_args();selected=targets()
    if a.prepare_only:print(json.dumps({'organization_targets':len(selected),'live_requests':0,'published':False}));return
    if os.environ.get('V36_FREE_CONFIRMED')!='yes':p.error('confirm free allowance')
    v27.install();v25.discover.UA='MediscopePilot/1.6';api=guarded_api(v25.discover.api)
    denied=v25.clinic.denied_hosts(api);locks=v25.HostLocks();deadline=time.monotonic()+8*60;out=Path('v36_organization_report');out.mkdir(exist_ok=False);results=[]
    for row,g in selected:
        fid=row['facility_id'];reason=None
        if fid in v25.SKIP or v25.live.host(row['website']) in denied:reason='prior_denied_no_retry'
        elif time.monotonic()>=deadline:reason='time_budget'
        if reason is None:
            f=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
            if len(f)!=1 or blind_meta(f[0])!=blind_meta(row) or not f[0]['website_url_valid']:reason='master_changed'
        if reason is not None:r=dict(facility_id=fid,status='not_retried',reason=reason,requests=0,stages=[],specialty_reviews=[],verified_vacancy=False,auto_publish=False)
        else:r=preflight(api,f[0],g,denied,deadline,locks,fetcher=IntegrityFetcher,clinic=v25.clinic,live=v25.live,phone_parser=phones,address_key=address_key)
        results.append(r)
        (out/'organization_routes.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={'selected':len(selected),'observed':len(results),'statuses':dict(collections.Counter(r['status'] for r in results)),'requests':sum(r['requests'] for r in results),'facility_cards':sum(any(s['stage']=='facility_card' for s in r['stages']) for r in results),'scoped_job_lists':sum(any(s['stage']=='target_job_list' for s in r['stages']) for r in results),'specialty_reviews':sum(len(r['specialty_reviews']) for r in results),'published':False,'ai_calls':0}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
