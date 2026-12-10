"""Adapter for the existing HTML capture. No additional host or request budget.
Use in the same root lock, after clinic.process checked terms and identity.
This module does not invoke live requests itself until explicitly called.
"""
import time
from pdf_review_v34 import pdf_url,collect_links,select_links,fetch_pdf,parse_pdf,review_document,PDFDeferred,host

def fetcher_class(base,live,discover,instances,*,clock=time.monotonic):
 class PDFReviewFetcher(base):
  def __init__(self,*args,**kwargs):
   super().__init__(*args,**kwargs);instances.append(self)
  def raw_pdf(self,url):
   # The original HTML raw() disallows PDF. This narrowly scoped adapter
   # mirrors its safety checks and delegates to the same bounded raw_get.
   if not pdf_url(url,self.root):raise live.Deferred('pdf_outside_root')
   if live.host(url) in self.denied:raise PermissionError('previously_denied_host')
   if clock()>=self.deadline or self.requests>=live.MAX_REQUESTS:raise live.Deferred('request_or_time_budget')
   self.allowed(url)
   # A fresh robots fetch may consume the final request in the shared budget.
   if live.host(url) in self.denied:raise PermissionError('previously_denied_host')
   if clock()>=self.deadline or self.requests>=live.MAX_REQUESTS:raise live.Deferred('request_or_time_budget')
   self.requests+=1
   status,headers,body=discover.raw_get(url)
   if status in (401,403,429):self.stop_host(url,'HTTP '+str(status))
   return status,headers,body
 return PDFReviewFetcher

def capture_pdfs(f,pages,root,result,fetcher,live,discover,*,clock=time.monotonic,parser=parse_pdf):
 documents=[];attempts=[]
 for e in select_links(pages,root,result,fetcher.denied):
  if clock()>=fetcher.deadline or fetcher.requests>=live.MAX_REQUESTS:
   attempts.append(dict(e,status='request_or_time_budget'));continue
  if host(root) in fetcher.denied:
   attempts.append(dict(e,status='previously_denied_host'));continue
  try:
   body,checked=fetch_pdf(fetcher,e,root,clock=clock,normalize=discover.normalize_url,now=live.now)
   parsed=parser(body);documents.append(review_document(f,e,checked,body,parsed));attempts.append(dict(e,status='parsed_review_only'))
  except PermissionError as err:
   attempts.append(dict(e,status='blocked',reason=str(err)[:200]));break
  except (PDFDeferred,live.Deferred,OSError,ValueError,UnicodeError) as err:
   attempts.append(dict(e,status='unknown',reason=str(err)[:200]))
   if isinstance(err,PDFDeferred) and str(err)=='pdf_usage_restriction_review':
    try:fetcher.stop_host(e['url'],'possible_usage_restriction_in_pdf')
    except PermissionError:pass
    break
   if 'budget' in str(err):break
 return documents,attempts
