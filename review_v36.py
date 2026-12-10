"""Replay the existing captured PDF lines only; no network or reference labels."""
import argparse,collections,hashlib,json
from pathlib import Path
from python_core_v33 import load_capture
from pdf_evidence_v36 import review_pdf

def main():
 p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--out',required=True);a=p.parse_args()
 obs=load_capture(a.capture);out=Path(a.out);out.mkdir(exist_ok=False)
 rows=[r for o in obs for d in o.get('pdf_documents',[]) for r in review_pdf(o,d)]
 if len({r['candidate_id'] for r in rows})!=len(rows):raise ValueError('duplicate candidate')
 assert all(r['verified_vacancy'] is False and r['auto_publish'] is False for r in rows)
 (out/'pdf_evidence_reviews.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
 summary={'input_sha256':hashlib.sha256(Path(a.capture).read_bytes()).hexdigest(),'pdf_documents':sum(len(o.get('pdf_documents',[])) for o in obs),'pdf_evidence_rows':len(rows),'scope_counts':dict(collections.Counter(r['scope'] for r in rows)),'status_counts':dict(collections.Counter(r['status'] for r in rows)),'published':False,'live_requests':0,'ai_calls':0}
 (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
