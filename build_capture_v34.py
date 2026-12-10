"""Generate a V3.4 development capture module from the pinned V3.2 source.
Never change the existing production or prior frozen files. Fail on source drift.
Run from the Mediscope repository root after copying this patch bundle's .py files.
"""
import argparse, hashlib, pathlib

PINNED_SOURCE_BLOB="83f725c268b027aa60ebb91f3a98006bf9ebcb8d"

def build(source):
 # Check the exact Git blob, not just the anchor strings.
 b=source.encode("utf-8")
 if hashlib.sha1(("blob %d\0"%len(b)).encode()+b).hexdigest()!=PINNED_SOURCE_BLOB:
  raise ValueError("V3.2 source blob changed; re-review integration")
 start=source.index('import argparse')
 end=source.index('# Existing four review targets')
 s='"""V3.4 bounded PDF + HTML development capture. No auto publication."""\n'+source[start:end]
 def change(a,b):
  nonlocal s
  if s.count(a)!=1:raise ValueError('source drift: '+a[:100])
  s=s.replace(a,b)
 change('from navigation_v32 import observed_links,traversal,select_route,can_navigate,candidates','from navigation_v32 import observed_links,traversal,select_route,can_navigate,candidates\nfrom navigation_guard_v34 import rerank\nfrom pdf_review_v34 import collect_links\nfrom capture_pdf_v34 import fetcher_class,capture_pdfs')
 change('return observed_links(page,base,root,legacy,external)','return rerank(observed_links(page,base,root,legacy,external))')
 change('f=rows[0];pages=[];roots=[];seen_urls=set()','f=rows[0];pages=[];roots=[];seen_urls=set();pdf_documents=[];pdf_attempts=[]')
 change('ranked=links_for(page,url,f["website"],root,ext,fid)','ranked=links_for(page,url,f["website"],root,ext,fid)\n            explicit_physician_heading=any(u.get("kind")=="heading" and re.search(r"医師|医員",u.get("text","")) and re.search(r"募集|採用|求人",u.get("text","")) and not re.search(r"研修医|専攻医|歯科医師",u.get("text","")) for u in page.structure.units)\n            pdf_links=collect_links(page,url,root,clinic.clean_link,job_page=explicit_physician_heading)')
 change('observed_links=ranked,identity_context=', 'observed_links=ranked,pdf_links=pdf_links,identity_context=')
 change('with locks.get(root):\n            result=clinic.process','with locks.get(root):\n            fetchers=[]\n            adapter=fetcher_class(IntegrityFetcher,live,v25.discover,fetchers)\n            result=clinic.process')
 change('fetcher=IntegrityFetcher,facility_types=', 'fetcher=adapter,facility_types=')
 change('page_limit=8 if ext else 12,lead_limit=200)\n        if ext:', 'page_limit=8 if ext else 12,lead_limit=200)\n            # Do not allow PDFs on external routes in this first development pilot.\n            if not ext and len(fetchers)==1:\n                docs,attempts=capture_pdfs(f,pages,root,result,fetchers[0],live,v25.discover)\n                pdf_documents.extend(docs);pdf_attempts.extend(attempts)\n                result["requests"]=fetchers[0].requests\n        if ext:')
 change('"route_triage":triage}', '"route_triage":triage,"pdf_documents":pdf_documents,"pdf_attempts":pdf_attempts}')
 compile(s,'capture_v34.py','exec');return s
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--repo',default='.');a=p.parse_args();d=pathlib.Path(a.repo);source=d/'pilot_v32.py';out=d/'capture_v34.py'
 if out.exists():raise SystemExit('capture_v34.py already exists; do not overwrite')
 s=build(source.read_text(encoding='utf-8'));out.write_text(s,encoding='utf-8');print('source SHA256',hashlib.sha256(source.read_bytes()).hexdigest());print('generated SHA256',hashlib.sha256(out.read_bytes()).hexdigest())
