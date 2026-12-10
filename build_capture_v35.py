"""Generate bounded V3.5 continuation from the already pinned V3.4 builder."""
from pathlib import Path
from build_capture_v34 import build
def generate(source):
 s=build(source)
 def change(a,b):
  nonlocal s
  if s.count(a)!=1:raise ValueError('integration drift')
  s=s.replace(a,b)
 change('from capture_pdf_v34 import fetcher_class,capture_pdfs','from capture_pdf_v34 import fetcher_class,capture_pdfs\nfrom frontier_v35 import extend')
 change('pdf_documents=[];pdf_attempts=[]','pdf_documents=[];pdf_attempts=[];frontier_attempts=[]')
 change('docs,attempts=capture_pdfs(f,pages,root,result,fetchers[0],live,v25.discover)','frontier_attempts.extend(extend(f,pages,root,result,fetchers[0],parser,clinic,live,clock=time.monotonic))\n                docs,attempts=capture_pdfs(f,pages,root,result,fetchers[0],live,v25.discover)')
 change('"pdf_attempts":pdf_attempts}', '"pdf_attempts":pdf_attempts,"frontier_attempts":frontier_attempts}')
 compile(s,'capture_v35.py','exec')
 return s
if __name__=='__main__':
 p=Path('capture_v35.py')
 if p.exists():raise SystemExit('do not overwrite generated module')
 p.write_text(generate(Path('pilot_v32.py').read_text(encoding='utf-8')),encoding='utf-8')
