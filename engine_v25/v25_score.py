"""Score frozen predictions against a separately acquired facility reference.
Unknown reference status excluded from precision; coverage reported separately.
"""
import argparse,csv,hashlib,json,math
from pathlib import Path
from v25_pipeline import load_capture,unique,check,writecsv
POS='target_open_wording';NEG='no_target_open_wording_in_checked_scope';UNK='unknown'
TIERS=('legacy_supported','legacy_or_detail_review','corroborated_review_inclusive','raw_target_open','review_inclusive')
def wilson(k,n):
    if not n:return None
    z=1.959963984540054;p=k/n;d=1+z*z/n;c=(p+z*z/(2*n))/d;r=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [max(0,c-r),min(1,c+r)]
def measure(rows,key):
    pos=sum(r['reference_status']==POS for r in rows);neg=sum(r['reference_status']==NEG for r in rows);selected=[r for r in rows if r[key]=='True'];tp=sum(r['reference_status']==POS for r in selected);fp=sum(r['reference_status']==NEG for r in selected);unknown=len(selected)-tp-fp
    return {'selected':len(selected),'tp':tp,'fp':fp,'fn':pos-tp,'tn':neg-fp,'unknown_selected':unknown,'recall':tp/pos if pos else None,'recall_wilson95':wilson(tp,pos),'precision_known':tp/(tp+fp) if tp+fp else None,'precision_wilson95':wilson(tp,tp+fp),'precision_lower_if_all_unknown_false':tp/len(selected) if selected else None}
def score(capture,predictions,reference,out):
    obs,_=load_capture(capture);p=Path(predictions);s=json.loads((p.parent/'prediction_summary.json').read_text());check(s['predictions_sha256']==hashlib.sha256(p.read_bytes()).hexdigest(),'predictions changed after freeze')
    pred=unique(csv.DictReader(p.open(encoding='utf-8-sig')),lambda r:r['facility_id']);ref=unique(csv.DictReader(Path(reference).open(encoding='utf-8-sig')),lambda r:r['facility_id']);check(set(pred)==set(ref)==set(obs),'reference/prediction coverage');rows=[]
    for fid,r in pred.items():
        f=obs[fid]['facility'];a=ref[fid];check(all(a[k]==f[k] for k in ('name','address','website','facility_type','prefecture')),'reference master drift');check(a['reference_status'] in (POS,NEG,UNK),'invalid reference status');check(a.get('reviewed_at'),'missing reference date');check(all(r[k] in ('True','False') for k in TIERS),'invalid prediction');rows.append({**r,'reference_status':a['reference_status'],'reference_reviewed_at':a['reviewed_at']})
    out=Path(out);out.mkdir(parents=True,exist_ok=True);writecsv(out/'facility_comparison.csv',rows)
    result={'reference_counts':{v:sum(r['reference_status']==v for r in rows) for v in (POS,NEG,UNK)},'metrics':{k:measure(rows,k) for k in TIERS},'capture_coverage':sum(int(r['source_count'])>0 for r in rows),'predictions_sha256':s['predictions_sha256'],'reference_sha256':hashlib.sha256(Path(reference).read_bytes()).hexdigest(),'limitations':['enriched holdout, not representative of all facilities','Wilson intervals descriptive; small stratified non-population sample','reference wording not verified live vacancies','job-level matching requires separate independent one-to-one audit']}
    (out/'score.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--predictions',required=True);p.add_argument('--reference',required=True);p.add_argument('--out',required=True);a=p.parse_args();print(json.dumps(score(a.capture,a.predictions,a.reference,a.out),ensure_ascii=False,indent=2))
