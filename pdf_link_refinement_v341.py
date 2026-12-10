"""Reclassify explicit specialty/employment document labels, not vacancies.
Only fresh actual anchors; all V3.4 selection, identity, terms, robots and
shared request budgets must still be applied. No URLs constructed here.
"""
import re
from python_core_v33 import SP,compact
from pdf_review_v34 import pdf_url,host,BAD,PHYS,RECRUIT
# Exact label only: no inference from a URL, clinic name, or loose substrings.
LABEL=re.compile(r'^('+SP+r')(?:医師|専門医|医)?(非常勤|常勤)(?:【急募】|\[急募\]|\(急募\))?(?:\(PDF\)|PDF)?$',re.I)
HEADING=re.compile(r'採用(?:案内|情報|一覧)?|求人(?:情報|一覧)?|募集(?:案内|情報|一覧|要項)?')
def refine(page,root):
 edges=page.get('pdf_links',[])
 if not (page.get('fallback_mode')=='none' and page.get('structure_integrity') is True and page.get('truncated') is False and page.get('scope_outside_master_path') is False and page.get('root_provenance')=='master' and host(page.get('url',''))==host(root) and page.get('checked_at')):return edges
 # A recruitment heading plus another explicit physician PDF link on the
 # same page establishes navigation context, never proof of individual job.
 if not any(u.get('kind')=='heading' and HEADING.search(compact(u.get('text'))) for u in page.get('units',[])):return edges
 if not any(e.get('pdf_triage')=='eligible' and e.get('from_url')==page['url'] and pdf_url(e.get('url',''),root) and PHYS.search(e.get('link_label','')) and not BAD.search(e.get('link_label','')) for e in edges):return edges
 out=[]
 for e in edges:
  t=compact(e.get('link_label'));m=LABEL.fullmatch(t)
  if e.get('pdf_triage')=='manual_review' and e.get('from_url')==page['url'] and m and not BAD.search(t) and pdf_url(e.get('url',''),root):
   out.append(dict(e,pdf_triage='eligible',priority=90,v341_triage='explicit_specialty_employment_document_navigation_only'))
  else:out.append(e)
 return out
