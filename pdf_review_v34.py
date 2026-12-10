"""Bounded official PDF review. A PDF is evidence for review, never verified vacancy.
No URL guessing, browser, OCR, PDF scripts or embedded-link traversal.
The caller must supply the same policy-checked HTML fetcher, inside its host lock.
"""
import re, hashlib, subprocess, tempfile, pathlib, unicodedata, os
from urllib.parse import urlsplit, unquote
from python_core_v33 import compact, role, PAIR, EMP_PREFIX, SP, employment, ACTIVE, OTHER, TRAIN, BACKGROUND, blocked_text, specialties, literal_specialty
MAX_BYTES=4*1024*1024
MAX_PAGES=8
MAX_TEXT=120000
MAX_PDFS=6
RECRUIT=re.compile(r'募集|採用|求人|募集要項|recruit|career',re.I)
PHYS=re.compile(r'医師|医員|常勤医|非常勤医|doctor|physician',re.I)
BAD=re.compile(r'研修医|専攻医|歯科医師|看護師|医療事務|薬剤師|インタビュー|応募フォーム|申込書|履歴書|見学|同意書|個人情報')
FORM=re.compile(r'/(?:apply|entry|form|login|contact)(?:/|\.|$)',re.I)
TERMS_BAD=re.compile(r'自動.{0,12}(?:取得|収集|アクセス).{0,12}(?:禁止|不可)|(?:スクレイピング|クローリング|クローラ|crawler|scraping).{0,20}(?:禁止|不可|prohibit)',re.I)
class PDFDeferred(Exception):pass

def host(url):
 try:
  p=urlsplit(url)
  if p.scheme not in ('http','https') or p.username or p.password or p.port not in (None,80,443):return ''
  return (p.hostname or '').lower().removeprefix('www.')
 except (TypeError,ValueError):return ''
def pdf_url(url,root):
 try:
  p=urlsplit(url)
  return bool(host(url) and host(url)==host(root) and p.scheme=='https' and p.port in (None,443) and not p.query and not p.fragment and len(url)<=1800 and unquote(p.path).lower().endswith('.pdf') and not FORM.search(unquote(p.path)))
 except (TypeError,ValueError):return False

def collect_links(page,base,root,clean,*,job_page=False):
 """Only actual anchors. Weak document labels require a physician-job context;
 generic recruitment list with a role label such as '常勤医師' is accepted.
 Retain reasons for ineligible PDF links without fetching them.
 """
 rows={}
 for href,label in page.links:
  url=clean(base,href);label=compact(label)[:200]
  try:is_pdf=unquote(urlsplit(url).path).lower().endswith('.pdf')
  except (TypeError,ValueError):continue
  if not is_pdf:continue
  strong=bool(PHYS.search(label) and (RECRUIT.search(label) or re.search(r'常勤|非常勤',label)))
  # Label may be e.g. '消化器内科 常勤' under a verified recruiting page.
  specialty=literal_specialty(re.sub(r'(?:非常勤|常勤|募集|採用|求人|募集要項|\(PDF\))','',label))
  relevant=strong or bool(job_page and (PHYS.search(label) or (specialty and (employment(label) or RECRUIT.search(label))) or re.fullmatch(r'(?:募集要項|医師募集要項|求人票)(?:\(PDF\))?',label)))
  reason='eligible' if relevant and not BAD.search(label) and pdf_url(url,root) and host(base)==host(root) else 'manual_review'
  e={'url':url,'from_url':base,'link_label':label,'pdf_triage':reason,'priority':100 if strong else 80 if relevant else 0}
  k=(url,base,label);rows[k]=e
 return sorted(rows.values(),key=lambda e:(-e['priority'],e['url'],e['from_url'],e['link_label']))[:200]

def select_links(pages,root,result,denied):
 if result.get('status') in ('blocked','error','needs_official_url') or result.get('official_status')!='verified_name_match' or result.get('reason') in ('terms_not_checked','multiple_terms_manual_review','homepage_facility_attribution_uncertain','upstream_application_error'):return []
 if not host(root) or host(root) in denied:return []
 selected={}
 for p in pages:
  if p.get('root_provenance')!='master' or host(p.get('url',''))!=host(root) or p.get('fallback_mode')!='none' or p.get('truncated') is not False or not p.get('structure_integrity') or p.get('scope_outside_master_path') is not False or not p.get('checked_at'):continue
  # Facility master verification is navigation authority only. Require contact evidence
  # on at least one freshly observed same-host page, not merely a matching URL.
  if not any(q.get('root_provenance')=='master' and host(q.get('url',''))==host(root) and q.get('fallback_mode')=='none' and q.get('scope_outside_master_path') is False and q.get('truncated') is False and q.get('checked_at') and q.get('identity',{}).get('whole_page',{}).get('name') and (q.get('identity',{}).get('whole_page',{}).get('phone') or q.get('identity',{}).get('whole_page',{}).get('address')) for q in pages):continue
  for e in p.get('pdf_links',[]):
   if e.get('from_url')!=p['url'] or e.get('pdf_triage')!='eligible' or not pdf_url(e.get('url',''),root) or host(e['url']) in denied:continue
   k=e['url'];v=dict(e,source_checked_at=p['checked_at'])
   if k not in selected or e['priority']>selected[k]['priority']:selected[k]=v
 return sorted(selected.values(),key=lambda e:(-e['priority'],e['url']))[:MAX_PDFS]

def fetch_pdf(fetcher,edge,root,*,clock,normalize,now):
 """Use existing robots, request cap, deny and host restriction. No redirects.
 `raw_pdf` is deliberately separate from normal HTML raw/page methods.
 The adapter must enforce robots, the same budget and deny rules as Fetcher.raw.
 """
 url=edge['url']
 if not pdf_url(url,root) or host(url) in fetcher.denied or clock()>=fetcher.deadline:raise PDFDeferred('policy_or_budget')
 status,headers,body=fetcher.raw_pdf(url)
 if status!=200:raise PDFDeferred('http_'+str(status)+'_no_redirect')
 if headers.get_content_type()!='application/pdf' or not body.startswith(b'%PDF-'):raise PDFDeferred('not_pdf')
 if len(body)>MAX_BYTES:raise PDFDeferred('pdf_size_limit')
 return body,now().isoformat()

def parse_pdf(body,*,runner=subprocess.run):
 """Poppler, not OCR. Bound file size, page count, output, runtime.
 Layout text is not proof of a PDF table's semantics. No joined columns/pages.
 """
 if len(body)>MAX_BYTES or not body.startswith(b'%PDF-'):raise PDFDeferred('invalid_pdf')
 try:
  with tempfile.TemporaryDirectory() as tmp:
   src=pathlib.Path(tmp)/'input.pdf';out=pathlib.Path(tmp)/'output.txt';src.write_bytes(body)
   limits=['prlimit','--as=536870912','--cpu=10','--fsize=2097152','--nofile=64','--']
   env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','HOME':tmp}
   info=runner(limits+['pdfinfo',str(src)],capture_output=True,timeout=8,check=False,cwd=tmp,env=env)
   if info.returncode:raise PDFDeferred('pdfinfo_failed')
   text=info.stdout.decode('utf-8','replace');m=re.search(r'^Pages:\s*(\d+)\s*$',text,re.M)
   if not m or not 1<=int(m.group(1))<=MAX_PAGES:raise PDFDeferred('pdf_page_limit_or_unknown')
   if re.search(r'^Encrypted:\s*yes',text,re.M|re.I):raise PDFDeferred('encrypted_pdf')
   r=runner(limits+['pdftotext','-layout','-enc','UTF-8','-f','1','-l',str(int(m.group(1))),str(src),str(out)],capture_output=True,timeout=12,check=False,cwd=tmp,env=env)
   if r.returncode or not out.exists():raise PDFDeferred('pdf_text_failed')
   if out.stat().st_size>MAX_TEXT:raise PDFDeferred('pdf_text_limit')
   s=out.read_text(encoding='utf-8',errors='strict');pages=s.split('\f');pages=pages[:-1] if pages and not pages[-1].strip() else pages
   if len(pages)!=int(m.group(1)) or not any(p.strip() for p in pages):raise PDFDeferred('no_text_or_page_drift')
   if '\ufffd' in s:raise PDFDeferred('text_encoding_review')
   if TERMS_BAD.search(compact(s)):raise PDFDeferred('pdf_usage_restriction_review')
   return [{'page':i+1,'lines':p.splitlines()} for i,p in enumerate(pages)]
 except (OSError,UnicodeError,subprocess.TimeoutExpired) as e:raise PDFDeferred('pdf_parser_unavailable_or_timeout') from e

TITLE_PAIR=re.compile(r"("+SP+r")(非常勤|常勤)医師(?:募集|採用)?$")
ROLE_TITLE=re.compile(r"^("+SP+r")医師(?:募集|募集要項)?$")
EMP_FIELD=re.compile(r"^(?:雇用形態|勤務形態|職員区分|勤務区分)[:：]?(非常勤|常勤)(?:職員|医師)?$")

def review_document(f,edge,checked,body,pages):
 digest=hashlib.sha256(body).hexdigest();c=[];whole='\n'.join(t for p in pages for t in p['lines']);conflict=any(blocked_text(compact(t)) for p in pages for t in p['lines'])
 for p in pages:
  for i,line in enumerate(p['lines']):
   t=compact(line)
   # Wide whitespace is a likely column boundary. Never join across columns.
   if re.search(r'\S[ \t]{3,}\S',line.strip()) or not t or len(t)>350 or OTHER.search(t) or TRAIN.search(t) or BACKGROUND.search(t) or not role(t):continue
   pairs={(m.group(1),m.group(2)) for m in PAIR.finditer(t)}|{(m.group(2),m.group(1)) for m in EMP_PREFIX.finditer(t)}
   tm=TITLE_PAIR.fullmatch(t)
   if tm:pairs.add((tm.group(1),tm.group(2)))
   if len(pairs)>1 or len(employment(t))>1:continue
   if not pairs and not (ACTIVE.search(t) or RECRUIT.search(t)):continue
   sp,em=next(iter(pairs)) if pairs else (specialties(t)[0] if len(specialties(t))==1 else '',next(iter(employment(t))) if len(employment(t))==1 and not specialties(t) else '')
   # Even an explicit open phrase is review-only, because extraction does not
   # establish layout order, job-level workplace, date, or conflicting options.
   status='pdf_conflict_or_dated_review' if conflict else 'pdf_active_wording_review' if ACTIVE.search(t) else 'pdf_requirements_review'
   key=[f['facility_id'],edge['url'],digest,p['page'],i,sp,em]
   c.append({'candidate_id':hashlib.sha256(repr(key).encode()).hexdigest()[:24],'facility_id':f['facility_id'],'name':f['name'],'url':edge['url'],'checked_at':checked,'specialty':sp,'employment':em,'status':status,'scope':'workplace_review','source_link':edge,'pdf_sha256':digest,'page':p['page'],'line_index':i,'quote':line,'verified_vacancy':False,'auto_publish':False})
  # A single-page explicit title + unique labeled employment field is a
  # review candidate only. Reject multiple role titles, employment classes,
  # training/other-role documents and dated/closure conflicts.
  if len(pages)==1 and not conflict and not OTHER.search(compact(whole)) and not TRAIN.search(compact(whole)):
   titles=[(i,m) for i,line in enumerate(p['lines']) if (m:=ROLE_TITLE.fullmatch(compact(line))) and not re.search(r'\S[ \t]{3,}\S',line.strip())]
   fields=[(i,m) for i,line in enumerate(p['lines']) if (m:=EMP_FIELD.fullmatch(compact(line)))]
   if len(titles)==1 and len(fields)==1 and len(employment(whole))==1 and re.search(r'募集|採用|求人',compact(whole)):
    (ri,rm),(ei,em)=titles[0],fields[0];sp=rm.group(1);emp=em.group(1)
    if not any(x['specialty']==sp and x['employment']==emp for x in c):
     key=[f['facility_id'],edge['url'],digest,p['page'],ri,ei,sp,emp]
     c.append({'candidate_id':hashlib.sha256(repr(key).encode()).hexdigest()[:24],'facility_id':f['facility_id'],'name':f['name'],'url':edge['url'],'checked_at':checked,'specialty':sp,'employment':emp,'status':'pdf_requirements_review','scope':'workplace_review','source_link':edge,'pdf_sha256':digest,'page':p['page'],'line_index':ri,'quote':p['lines'][ri],'condition_evidence':[{'line_index':ri,'quote':p['lines'][ri]},{'line_index':ei,'quote':p['lines'][ei]}],'verified_vacancy':False,'auto_publish':False})
 return {'facility_id':f['facility_id'],'url':edge['url'],'checked_at':checked,'source_link':edge,'pdf_sha256':digest,'pages':pages,'candidates':c,'layout_verified':False,'absence_proven':False,'auto_publish':False}
