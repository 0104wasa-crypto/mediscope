"""Frozen V3.3 evaluation. Reference files are never used in prediction."""
import argparse,collections,csv,hashlib,json,zipfile,re,io
from pathlib import Path
from python_core_v33 import compact,url_key,employment
POS='target_open_wording';NEG='no_target_open_wording_in_checked_scope';UNK='unknown'
TIERS=('active_body_identity','active_scope_supported','active_wording','review_inclusive')
def rows(b):return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'),newline='')))
def spkey(s):return re.sub(r'(?:医師|専門医|医)$','',compact(s))
def evaluate(pred,refzip,out):
 p=Path(pred);f=json.loads((p/'facilities.json').read_text());c=json.loads((p/'candidates.json').read_text());ids={r['facility_id'] for r in f};assert len(ids)==len(f)
 with zipfile.ZipFile(refzip) as z:
  m=json.loads(z.read('manifest.json'));raw={n:z.read(n) for n in ('independent_review.csv','independent_jobs.csv')};assert all(hashlib.sha256(v).hexdigest()==m['source_sha256'][k] for k,v in raw.items());refrows=rows(raw['independent_review.csv']);ref={r['facility_id']:r for r in refrows};jobs=rows(raw['independent_jobs.csv'])
 assert len(refrows)==len(ref) and ids<=ref.keys() and all(all(r[k]==ref[r['facility_id']][k] for k in ('name','address','website','prefecture','facility_type')) for r in f)
 assert all(r['reference_status'] in (POS,NEG,UNK) for r in refrows)
 assert all(r['facility_id'] in ref and r['reference_job_id'] for r in jobs) and len({(r['facility_id'],r['reference_job_id']) for r in jobs})==len(jobs)
 assert all(r['recruitment_status'] in ('open_wording','conditional_open','requirements_only','closed','expired','historical','same_job_conflict','unknown') and r['workplace_scope'] in ('target','explicit_option','other_facility','unknown') for r in jobs)
 counts=collections.Counter(ref[i]['reference_status'] for i in ids);metrics={};positive_captured=sum(r['source_count']>0 and ref[r['facility_id']]['reference_status']==POS for r in f)
 for k in TIERS:
  sel=[r for r in f if r[k]];n=collections.Counter(ref[r['facility_id']]['reference_status'] for r in sel);tp=n[POS];fp=n[NEG];un=n[UNK]
  metrics[k]={'selected':len(sel),'tp':tp,'fp':fp,'unknown_selected':un,'positive_denominator':counts[POS],'recall':tp/counts[POS] if counts[POS] else None,'known_label_precision':tp/(tp+fp) if tp+fp else None,'lower_precision_if_unknown_false':tp/len(sel) if sel else None,'recall_among_captured_positive':tp/positive_captured if positive_captured else None}
 jpos=[r for r in jobs if r['facility_id'] in ids and r['recruitment_status'] in ('open_wording','conditional_open') and r['workplace_scope'] in ('target','explicit_option')];jp=[r for r in jpos if r['specialty'] and len(employment(r['employment']))==1]
 candidates=[r for r in c if r['specialty'] and r['employment']];pairmetrics={};matches=[]
 # Exact facility + normalized URL + literal specialty + employment. Match one-to-one.
 # Unmatched candidates require separate adjudication, not automatically false jobs.
 for tier in ('active_scope_supported','active_wording','all_review'):
  pool=[r for r in candidates if tier=='all_review' or (r['status']=='active_wording' and (tier=='active_wording' or r['scope']!='workplace_review'))];used=set();audit=[]
  for j in jp:
   hits=[r for r in pool if r['candidate_id'] not in used and r['facility_id']==j['facility_id'] and url_key(r['url'])==url_key(j['evidence_url']) and spkey(r['specialty'])==spkey(j['specialty']) and r['employment'] in employment(j['employment'])]
   if hits:
    r=hits[0];used.add(r['candidate_id']);audit.append({'reference_job_id':j['reference_job_id'],'facility_id':j['facility_id'],'specialty':j['specialty'],'employment':j['employment'],'url':j['evidence_url'],'candidate_id':r['candidate_id']})
  matches.extend(dict(tier=tier,**x) for x in audit);pairmetrics[tier]={'pair_candidates':len(pool),'exact_url_and_literal_pair_matches':len(audit),'reference_pair_denominator':len(jp),'exact_pair_coverage':len(audit)/len(jp) if jp else None,'unmatched_candidates_unadjudicated':len(pool)-len(used)}
 sp=[r for r in jpos if r['specialty']];specialty_matches=[j for j in sp if any(r['facility_id']==j['facility_id'] and url_key(r['url'])==url_key(j['evidence_url']) and spkey(r['specialty'])==spkey(j['specialty']) and r['status']=='active_wording' for r in c)];
 result={'reference_counts':dict(counts),'reference_positive_jobs':len(jpos),'reference_positive_pairs':len(jp),'positive_captured':positive_captured,'facility_metrics':metrics,'pair_metrics':pairmetrics,'specialty_only_url_match_reference_rows':len(specialty_matches),'specialty_reference_rows':len(sp),'predictions_sha256':{x:hashlib.sha256((p/x).read_bytes()).hexdigest() for x in ('facilities.json','candidates.json')},'reference_sha256':m['source_sha256'],'limitations':['Facility-level candidate discovery agreement does not establish job or workplace accuracy.','Exact URL and literal label match is a conservative coverage proxy; no synonym matching, no adjudication of unmatched candidates.','No automatic publication or confirmed actual vacancies.']}
 o=Path(out);o.mkdir(exist_ok=False);(o/'score.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');(o/'exact_pair_matches.json').write_text(json.dumps(matches,ensure_ascii=False,indent=2),encoding='utf-8');comp=[dict(r,reference_status=ref[r['facility_id']]['reference_status']) for r in f]
 with (o/'facility_comparison.csv').open('w',encoding='utf-8-sig',newline='') as fp:
  w=csv.DictWriter(fp,fieldnames=list(comp[0]));w.writeheader();w.writerows(comp)
 return result
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--prediction',required=True);a.add_argument('--reference',required=True);a.add_argument('--out',required=True);a=a.parse_args();print(json.dumps(evaluate(a.prediction,a.reference,a.out),ensure_ascii=False,indent=2))
