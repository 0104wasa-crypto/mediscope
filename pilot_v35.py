"""Same 40 known facilities; Python-only development replay, no publication."""
import argparse,collections,json,os,shutil
from pathlib import Path
from pilot_v33 import load_rows,capture_all,prediction
import pilot_v25 as v25
import pilot_v27 as v27
import capture_v35
from review_v34 import review
from organization_leads_v35 import leads
def main():
 p=argparse.ArgumentParser();p.add_argument('--prepare-only',action='store_true');p.add_argument('--minutes',type=int,default=35);a=p.parse_args();rows=load_rows()
 if a.prepare_only:print(json.dumps({'development_facilities':len(rows),'live_requests':0,'published':False}));return
 if os.environ.get('V35_FREE_CONFIRMED')!='yes' or not 5<=a.minutes<=35:p.error('confirm remaining free allowance')
 v27.install();capture_v35.ALLOW_GENERIC=True;v25.discover.UA='MediscopePilot/1.6'
 out=Path('v35_capture_report');obs=capture_all(v25.discover.api,rows,out,a.minutes,capture=capture_v35.capture)
 reg=json.loads(Path('validation/organization_registry_review_v35.json').read_text(encoding='utf-8'))
 org=leads(rows,reg);(out/'organization_review_leads.json').write_text(json.dumps(org,ensure_ascii=False,indent=2),encoding='utf-8')
 sp=out/'summary.json';s=json.loads(sp.read_text());s.update(experiment='3.5-frontier-development',independent_accuracy_verified=False,pdf_link_observations=sum(len(p.get('pdf_links',[])) for o in obs for p in o['pages']),pdf_documents=sum(len(o.get('pdf_documents',[])) for o in obs),pdf_attempts=dict(collections.Counter(a['status'] for o in obs for a in o.get('pdf_attempts',[]))),frontier_attempts=dict(collections.Counter(a['status'] for o in obs for a in o.get('frontier_attempts',[]))),organization_manual_leads=len(org))
 sp.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');shutil.make_archive('v35-capture','zip',root_dir=out)
 prediction(obs,Path('v35_base_prediction'),Path('v35-capture.zip'))
 review(obs,Path('v35_additional_review'),Path('v35-capture.zip'))
if __name__=='__main__':main()
