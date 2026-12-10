"""Validate additional HTML and PDF review records separately. No promotion."""
import collections,hashlib,json
from pathlib import Path
from core_bridge_v34 import candidates as bridge
from pdf_review_v34 import pdf_url,select_links

def validate_document(o,d):
 f=o['facility'];e=d['source_link'];url=d['url'];p=next((p for p in o['pages'] if p['url']==e['from_url'] and p['checked_at']==e['source_checked_at']),None)
 if not p or not pdf_url(url,f['website']) or d['facility_id']!=f['facility_id'] or e['url']!=url or {k:v for k,v in e.items() if k!='source_checked_at'} not in p.get('pdf_links',[]):raise ValueError('unbound PDF source')
 if d['layout_verified'] is not False or d['auto_publish'] is not False or d['absence_proven'] is not False:raise ValueError('unexpected promotion')
 pp={p['page']:p['lines'] for p in d['pages']}
 if len(pp)!=len(d['pages']) or set(pp)!=set(range(1,len(pp)+1)):raise ValueError('PDF page coverage')
 if len(d['pdf_sha256'])!=64 or any(c not in '0123456789abcdef' for c in d['pdf_sha256']):raise ValueError('invalid PDF digest')
 for r in d['candidates']:
  if r['facility_id']!=f['facility_id'] or r['url']!=url or r['checked_at']!=d['checked_at'] or r['pdf_sha256']!=d['pdf_sha256'] or r['source_link']!=e or r['auto_publish'] is not False or r['verified_vacancy'] is not False or r['scope']!='workplace_review':raise ValueError('PDF candidate drift')
  lines=pp[r['page']];i=r['line_index']
  if type(i) is not int or not 0<=i<len(lines) or r['quote']!=lines[i]:raise ValueError('PDF quote drift')
  for x in r.get('condition_evidence',[]):
   i=x['line_index']
   if type(i) is not int or not 0<=i<len(lines) or x['quote']!=lines[i]:raise ValueError('PDF condition quote drift')

def review(obs,out,capture):
 out.mkdir(exist_ok=False);html=[];pdf=[];docs=[]
 for o in obs:
  for p in o['pages']:
   for r in bridge(o['facility'],p):
    if r['auto_publish'] is not False or r['verified_vacancy'] is not False:raise ValueError('promotion forbidden')
    for e in r['evidence']:
     u=p['units'][e['unit_index']]
     if e['text']!=u['text'] or e['heading_path']!=u.get('heading_path',[]):raise ValueError('HTML quote drift')
    html.append(r)
  for d in o.get('pdf_documents',[]):validate_document(o,d);docs.append(d);pdf.extend(d['candidates'])
 for n,r in [('html_bridge_reviews',html),('pdf_document_reviews',docs),('pdf_candidate_reviews',pdf)]:
  (out/(n+'.json')).write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
 s={'html_bridge_candidates':len(html),'pdf_documents':len(docs),'pdf_candidates':len(pdf),'pdf_pairs':sum(bool(r['specialty'] and r['employment']) for r in pdf),'pdf_candidate_statuses':dict(collections.Counter(r['status'] for r in pdf)),'capture_sha256':hashlib.sha256(capture.read_bytes()).hexdigest(),'published':False,'independent_accuracy_verified':False,'ai_calls':0,'muse_calls':0}
 (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False));return s
