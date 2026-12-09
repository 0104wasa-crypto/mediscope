"""V2.7 diagnostic replay, same V2.5 safety. Development only."""
import argparse,json,os,shutil
from pathlib import Path
from collections import Counter
import pilot_v25 as v25
from discovery_v27 import rerank,capture_reason

def install():
    original=v25.links_for
    def links(page,base,master,external=False,approvals=(),fid=''):
        legacy=original(page,base,master,external,approvals,fid)
        return rerank(page,base,master,legacy,clean=v25.clinic.clean_link,valid=v25.clinic.valid_link,
            approved=v25.live.approved,is_form=v25.is_form,host=v25.live.host)
    v25.links_for=links

def main():
    p=argparse.ArgumentParser();p.add_argument('--prepare-only',action='store_true');p.add_argument('--minutes',type=int,default=15);a=p.parse_args()
    rows=v25.load_rows()
    target='hospital:1311135201780'; rows=[r for r in rows if r['facility_id']==target]
    if len(rows)!=1: raise ValueError('frozen development target missing')
    if a.prepare_only: print(json.dumps({'development_facilities':len(rows),'live_requests':0,'published':False}));return
    if os.environ.get('V27_FREE_CONFIRMED')!='yes' or not 5<=a.minutes<=15:p.error('confirm free allowance; minutes must be 5..15')
    install(); v25.discover.UA='MediscopePilot/1.6'; out=Path('v27_capture_report')
    v25.run(v25.discover.api,rows,out,a.minutes)
    summary_path=out/'summary.json'; summary=json.loads(summary_path.read_text(encoding='utf-8')); summary.update(experiment='2.7-development-capture',independent_accuracy_verified=False); summary_path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    obs=[json.loads(line) for line in (out/'observations.jsonl').read_text(encoding='utf-8').splitlines()]
    (out/'v27_capture_diagnostics.json').write_text(json.dumps({'cohort':'development_only','counts':dict(Counter(capture_reason(o) for o in obs)),'facilities':[{'facility_id':o['facility']['facility_id'],'capture_reason':capture_reason(o),'pages':len(o.get('pages',[]))} for o in obs],'published':False},ensure_ascii=False,indent=2),encoding='utf-8')
    shutil.make_archive('v27-capture','zip',root_dir=out)

if __name__=='__main__':main()
