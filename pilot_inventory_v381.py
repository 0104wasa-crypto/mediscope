"""V3.8.1 development selection: prioritize high-link hospital sites.
Keep V3.8 checkpoint and policy untouched; never retry a stopped facility.
Selection uses only prior observed navigation, not independent answer labels.
"""
import argparse,json,os,time,hashlib,zipfile
from pathlib import Path
from site_inventory_v38 import Inventory,canonical,classify
from pilot_inventory_v38 import ExistingTransport,crawl_slice,freeze_prior_stops
from pilot_v15 import blind_meta
from pilot_v33 import load_rows,guarded_api
import pilot_v25 as v25

def prior(path):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest()!='d3e53200c1805588c37ae9256157541e336faa6b574fb2d971d392b779e435fc':raise ValueError('prior capture hash mismatch')
    with zipfile.ZipFile(path) as z:return [json.loads(l) for l in z.read('observations.jsonl').splitlines()]

def rank(inv,rows,observations):
    by={o['facility']['facility_id']:o for o in observations}
    if set(by)!={r['facility_id'] for r in rows} or len(by)!=len(observations):raise ValueError('cohort drift')
    scored=[]
    for r in rows:
        fid=r['facility_id']
        if by[fid]['facility']!=blind_meta(r):raise ValueError('master drift')
        # HTTPS hospitals are a development stress test, not a representative sample.
        if r['facility_type']!='hospital' or not inv.root(fid).startswith('https://') or inv.next(fid) is None:continue
        root=inv.root(fid);links=set()
        for p in by[fid]['pages']:
            for e in p.get('observed_links',[]):
                u=canonical(p['url'],e.get('url',''))
                if u and classify(root,u,e.get('link_label',''),'html')=='pending' and u!=root:links.add(u)
        n=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(fid,)).fetchone()[0]
        # If a facility has begun a slice and still has pending work, resume first.
        scored.append((int(n==0),-len(links),fid,r,len(links)))
    return [(r,n) for _,__,___,r,n in sorted(scored,key=lambda x:x[:3])]

def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--prior-capture',required=True);p.add_argument('--prepare-only',action='store_true');p.add_argument('--limit',type=int,default=4);p.add_argument('--minutes',type=int,default=15);a=p.parse_args()
    rows=load_rows();inv=Inventory(a.state)
    for r in rows:inv.add_facility(r)
    freeze_prior_stops(inv,rows,a.prior_capture)
    selected=rank(inv,rows,prior(a.prior_capture))[:a.limit]
    plan=[{'facility_id':r['facility_id'],'name':r['name'],'prior_same_origin_link_count':n} for r,n in selected]
    if a.prepare_only:
        print(json.dumps(dict(inv.summary(),planned=plan),ensure_ascii=False));inv.close();return
    if os.getenv('V381_FREE_CONFIRMED')!='yes' or not 1<=a.limit<=4 or not 5<=a.minutes<=15:p.error('confirm remaining free allowance')
    api=guarded_api(v25.discover.api);denied=v25.clinic.denied_hosts(api);locks=v25.HostLocks();deadline=time.monotonic()+(a.minutes-2)*60
    v25.discover.UA='MediscopePilot/1.6';previous=inv.summary();sessions=[]
    for r,n in selected:
        if time.monotonic()>=deadline or not inv.storage_available():break
        fid=r['facility_id']
        if fid in v25.SKIP or v25.live.host(r['website']) in denied:
            inv.stop(fid,'prior_denied_no_retry');continue
        f=api('facilities',{'select':'facility_id,facility_type,name,address,website,website_url_valid,phone,prefecture','facility_id':'eq.'+fid})
        if len(f)!=1 or blind_meta(f[0])!=blind_meta(r) or not f[0]['website_url_valid']:
            inv.stop(fid,'master_changed');continue
        before=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(fid,)).fetchone()[0]
        with locks.get(r['website']):
            t=ExistingTransport(api,denied,inv.root(fid),deadline,f[0]);crawl_slice(inv,r,t,max_documents=12)
        after=inv.db.execute('SELECT count(*) FROM snapshot WHERE fid=?',(fid,)).fetchone()[0]
        sessions.append(dict(facility_id=fid,previous_snapshots=before,new_snapshots=after-before,requests=t.fetcher.requests,stop_reason=inv.db.execute('SELECT stop_reason FROM facility WHERE id=?',(fid,)).fetchone()[0]))
    print(json.dumps(dict(inv.summary(),previous=previous,planned=plan,sessions=sessions),ensure_ascii=False));inv.close()
if __name__=='__main__':main()
