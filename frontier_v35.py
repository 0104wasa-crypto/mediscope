"""Bounded second-stage physician frontier, no new URLs and no extra request cap.
Reference labels must never enter this module. Navigation is not job proof.
"""
import re
from urllib.parse import urlsplit, unquote
from python_core_v33 import compact, role, employment, TRAIN, OTHER
from pdf_review_v34 import host, pdf_url, select_links
from pdf_link_refinement_v341 import refine

MAX_EXTRA_HTML=6
JOB=re.compile(r'採用|求人|募集|recruit|career|requirements|kyujin|saiyo|job',re.I)
EXCLUDE=re.compile(r'医師事務|医局秘書|医療事務|事務員|運転手|救急救命士|インタビュー|医師紹介|医師一覧|診療案内|応募フォーム|(?:^|/)(?:apply|entry|form|login|interview|profile|news)(?:/|\.|$)',re.I)
def key(u):
 p=urlsplit(u);return (host(u),re.sub(r'%[0-9a-fA-F]{2}',lambda m:m.group().upper(),p.path.rstrip('/') or '/'),p.query)
def same_host(u,root):
 try:
  p=urlsplit(u);return bool(host(u) and host(u)==host(root) and not p.query and not p.fragment and len(u)<=1800 and not re.search(r'\.(?:pdf|docx?|xlsx?|zip|png|jpe?g|mp4)$',unquote(p.path),re.I))
 except ValueError:return False
def safe_source(p,root):
 return p.get('root_provenance')=='master' and host(p.get('url',''))==host(root) and p.get('scope_outside_master_path') is False and p.get('structure_integrity') is True and p.get('truncated') is False and p.get('fallback_mode')=='none' and bool(p.get('checked_at'))
def explicit(e):
 l=compact(e.get('link_label'));path=unquote(urlsplit(e['url']).path)
 return bool(role(l) and not (OTHER.search(l) or TRAIN.search(l) or EXCLUDE.search(l+' '+path)) and (JOB.search(l) or (employment(l) and JOB.search(path))) and e.get('score',0)>=85)
def plan(pages,root,result,denied,requests,max_requests=20):
 if result.get('official_status')!='verified_name_match' or result.get('status') in ('blocked','error','needs_official_url') or result.get('reason') in ('terms_not_checked','multiple_terms_manual_review','homepage_facility_attribution_uncertain','upstream_application_error') or not host(root) or host(root) in denied:return {'html':[],'pdf_reserve':0,'remaining':0}
 trusted=[p for p in pages if safe_source(p,root)]
 if not any(p.get('identity',{}).get('whole_page',{}).get('name') and (p['identity']['whole_page'].get('phone') or p['identity']['whole_page'].get('address')) for p in trusted):return {'html':[],'pdf_reserve':0,'remaining':0}
 # Never reattempt captured, redirected, or failed URLs. Only unvisited page-limit leads.
 seen={key(u) for p in pages for u in (p.get('url'),p.get('requested_url')) if u}
 seen|={key(x['url']) for x in result.get('manual_leads',[]) if x.get('url') and x.get('reason')!='page_limit_manual_only'}
 copies=[dict(p,pdf_links=refine(p,root)) for p in pages]
 reserve=len(select_links(copies,root,result,denied))
 remaining=max(0,max_requests-requests)
 found={}
 # Restrict second stage to verified in-scope source pages, actual links, master host only.
 for p in trusted:
  for e in p.get('observed_links',[]):
   u=e.get('url','')
   if e.get('from_url')!=p['url'] or not same_host(u,root) or not explicit(e) or key(u) in seen:continue
   # Same-host path scope: preserve the existing facility path boundary.
   prefix=urlsplit(root).path.rstrip('/');path=urlsplit(u).path.rstrip('/')
   if prefix and '.' not in prefix.rsplit('/',1)[-1] and not (path==prefix or path.startswith(prefix+'/')):continue
   k=key(u);r=dict(e,source_checked_at=p['checked_at'],review_only=True)
   if k not in found or (-r['score'],r['url'],r['from_url'])<(-found[k]['score'],found[k]['url'],found[k]['from_url']):found[k]=r
 return {'html':sorted(found.values(),key=lambda e:(-e['score'],e['url'],e['from_url']))[:min(MAX_EXTRA_HTML,max(0,remaining-reserve))], 'pdf_reserve':min(reserve,remaining),'remaining':remaining}

def extend(f,pages,root,result,fetcher,parser,clinic,live,*,clock):
 """Call only under existing root host lock after checked master process.
 Reuse same fetcher and deadline; never retry denied hosts or failed requests.
 """
 attempts=[];tried=set()
 # Only URLs explicitly recorded as unvisited at the first-stage page limit.
 unvisited={key(e['url']) for e in result.get('manual_leads',[]) if e.get('url') and e.get('reason')=='page_limit_manual_only'}
 # Refine actual recorded PDF edges before original PDF acquisition.
 for p in pages:p['pdf_links']=refine(p,root)
 while len(attempts)<MAX_EXTRA_HTML and clock()<fetcher.deadline and fetcher.requests<live.MAX_REQUESTS:
  q=plan(pages,root,result,fetcher.denied,fetcher.requests,live.MAX_REQUESTS)
  edges=[e for e in q['html'] if key(e['url']) not in tried and key(e['url']) in unvisited]
  if not edges:break
  e=edges[0];u=e['url'];tried.add(key(u));attempts.append(dict(e,status='attempted'))
  try:
   final,doc=fetcher.page(u)
   if clinic.RESTRICTIONS.search(doc.all_text):fetcher.stop_host(final,'possible_usage_restriction')
   if host(final)!=host(root):raise live.Deferred('outside_root')
   parser(final,doc,f['name'],e,live.now())
   for p in pages:p['pdf_links']=refine(p,root)
   attempts[-1]['status']='parsed_review_only'
  except PermissionError as err:
   attempts[-1].update(status='blocked',reason=str(err)[:200]);result.update(status='blocked',reason=str(err)[:200]);break
  except (live.Deferred,OSError,ValueError,UnicodeError) as err:
   attempts[-1].update(status='unknown',reason=str(err)[:200]);break
 result['requests']=fetcher.requests
 return attempts
