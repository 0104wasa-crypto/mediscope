"""Reparse exact saved PDF bytes linked from a saved recruitment HTML snapshot.
Use the existing V3.4–3.6 proof and parser; no network or publication.
Keep PDFs without eligible source evidence as review issues, not vacancies.
"""
import argparse,collections,hashlib,json,sqlite3
from pathlib import Path
from site_inventory_v38 import canonical
from inventory_review_v381 import raw_body,page_record,decode_snapshot,replay
from pilot_v23 import StructuredPageV23
from pilot_v15 import blind_meta
from pdf_review_v34 import collect_links,select_links,parse_pdf,review_document,PDFDeferred
from pdf_link_refinement_v341 import refine
from pdf_evidence_v36 import review_pdf
from search_review_v37 import pdf_validate
from inventory_priority_v382 import JOB_PATH,path

def latest(db,fid,url,at=None):
    q="SELECT * FROM snapshot WHERE fid=? AND url=?"
    a=[fid,url]
    if at is not None:q+=" AND checked_at<=?";a.append(at)
    return db.execute(q+" ORDER BY checked_at DESC LIMIT 1",a).fetchone()

def source_page(f,root,s):
    body=raw_body(s)
    p,_,_=page_record(f,root,s,body)
    doc=StructuredPageV23(decode_snapshot(body))
    p['pdf_links']=collect_links(doc,p['url'],root,canonical,job_page=bool(JOB_PATH.search(path(p['url'])) and p['recruitment_context']))
    p['pdf_links']=refine(p,root)
    return p

def replay_pdfs(db):
    rows=[];docs=[];issues=[];seen=set()
    for fr in db.execute('SELECT * FROM facility ORDER BY id'):
        f=blind_meta(json.loads(fr['metadata']));fid=f['facility_id'];root=fr['master']
        if fr['stop_reason']:continue
        for r in db.execute("SELECT s.* FROM snapshot s JOIN (SELECT url,max(checked_at) at FROM snapshot WHERE fid=? GROUP BY url) m ON s.url=m.url AND s.checked_at=m.at WHERE s.fid=? AND s.content_type='application/pdf' ORDER BY s.url",(fid,fid)):
            url=r['url'];b=raw_body(r)
            try:
                home=latest(db,fid,root,r['checked_at'])
                if home is None or home['content_type'] not in ('text/html','application/xhtml+xml'):raise ValueError('missing_root_identity_snapshot')
                hp=source_page(f,root,home)
                sources=db.execute("SELECT DISTINCT source,observed_at FROM edge WHERE fid=? AND url=? AND kind='pdf' AND observed_at<=? ORDER BY observed_at DESC,source",(fid,url,r['checked_at'])).fetchall()
                eligible=[]
                for e in sources[:100]:
                    s=db.execute("SELECT * FROM snapshot WHERE fid=? AND url=? AND checked_at=?",(fid,e['source'],e['observed_at'])).fetchone()
                    if s is None or s['content_type'] not in ('text/html','application/xhtml+xml'):continue
                    p=source_page(f,root,s)
                    p['pdf_links']=[x for x in p['pdf_links'] if x['url']==url]
                    # The previous root snapshot establishes identity only for navigation.
                    gate=dict(official_status='verified_name_match',status='recruitment_found')
                    root_proof=dict(hp,pdf_links=[])
                    edges=select_links([p,root_proof],root,gate,set())
                    if edges:eligible.append((p,s,edges[0]))
                if not eligible:raise ValueError('no_eligible_saved_source_anchor')
                p,s,e=eligible[0]
                # The source and PDF are both bound to actual archived bytes.
                d=review_document(f,e,r['checked_at'],b,parse_pdf(b))
                proof=dict(source_snapshot_sha256=s['sha256'],snapshot_sha256=r['sha256'])
                docs.append(dict(d,**proof))
                for x in review_pdf({'facility':f,'pages':[p]},d):
                    pdf_validate(x,d,f)
                    key=(fid,url,x['specialty'],x['employment'])
                    if key in seen:continue
                    seen.add(key);rows.append(dict(x,**proof))
            except (ValueError,PDFDeferred,UnicodeError,RecursionError) as e:
                issues.append(dict(facility_id=fid,url=url,reason=str(e)[:160],snapshot_sha256=r['sha256']))
    return dict(pdf_condition_reviews=rows,pdf_documents=docs,pdf_issues=issues)

def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    out=Path(a.out);out.mkdir(exist_ok=False)
    with sqlite3.connect(Path(a.state).resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('database integrity')
        data=replay(db);data.update(replay_pdfs(db))
    for k,v in data.items():(out/(k+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
    r=data['search_review'];p=data['pdf_condition_reviews'];m=data['snapshot_manifest']
    s=dict(snapshots=len(m),snapshot_states=dict(collections.Counter(x['review_status'] for x in m)),html_condition_review_rows=len(r),pdf_condition_review_rows=len(p),condition_review_facilities=len({x['facility_id'] for x in r+p}),pdf_documents=len(data['pdf_documents']),pdf_issues=len(data['pdf_issues']),structured_job_objects=len(data['structured_review']),html_issues=len(data['issues']),state_sha256=hashlib.sha256(Path(a.state).read_bytes()).hexdigest(),published=False,live_requests=0,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
