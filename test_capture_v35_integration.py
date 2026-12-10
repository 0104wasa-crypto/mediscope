"""Offline integration using the actual generated capture and original fetcher.
All HTTP and database calls are mocked. No real sites or DB writes.
"""
import unittest,datetime
from unittest.mock import patch
from email.message import Message
from urllib.parse import urlsplit
import capture_v35 as cap
from test_pdf_review_v34 import pdf
from pilot_v15 import blind_meta
from clinic_rollout import HostLocks
from review_v34 import validate_document
from hospital_live_review import MAX_REQUESTS
F={'facility_id':'hospital:synthetic','facility_type':'hospital','name':'架空総合病院','website':'https://sample.or.jp/','website_url_valid':True,'address':'東京都架空市架空1-2-3','phone':'03-1234-5678','prefecture':'東京都'}
HOME='<html><body><h1>架空総合病院</h1><p>東京都架空市架空1-2-3 電話 03-1234-5678</p><a href="/recruit/">医師募集</a></body></html>'
RECRUIT='<html><body><h1>架空総合病院 医師募集</h1><p>東京都架空市架空1-2-3 電話 03-1234-5678</p><p>医師を募集しています。</p><a href="/jobs/a.pdf">内科医師（常勤）</a></body></html>'
class Integration(unittest.TestCase):
 def run_case(self,robots='User-agent: *\nAllow: /\n',pdf_status=200):
  import time
  calls=[];writes=[];denied=set()
  def api(path,params=None,body=None):
   if body is not None:
    writes.append((path,body));return []
   if path=='facilities':return [F]
   raise AssertionError(path)
  def raw(url):
   calls.append(url);h=Message();p=urlsplit(url).path
   if p=='/robots.txt':h['Content-Type']='text/plain';return 200,h,robots.encode()
   if p=='/':h['Content-Type']='text/html; charset=utf-8';return 200,h,HOME.encode()
   if p=='/recruit/':h['Content-Type']='text/html; charset=utf-8';return 200,h,RECRUIT.encode()
   if p=='/jobs/a.pdf':h['Content-Type']='application/pdf';return pdf_status,h,pdf([['内科医師（常勤）を募集しています。']]) if pdf_status==200 else b''
   raise AssertionError(url)
  with patch.object(cap.v25.discover,'raw_get',raw):
   obs=cap.capture(api,blind_meta(F),denied,time.monotonic()+90,HostLocks())
  self.assertLessEqual(len(calls),MAX_REQUESTS)
  return obs,calls,writes,denied
 def test_capture_and_bind(self):
  o,c,w,d=self.run_case();self.assertEqual(o['facility'],blind_meta(F));self.assertEqual(len(o['pdf_documents']),1)
  self.assertEqual(c.count(F['website']+'jobs/a.pdf'),1);self.assertFalse(w)
  doc=o['pdf_documents'][0];validate_document(o,doc);self.assertTrue(any(r['specialty']=='内科' and r['employment']=='常勤' for r in doc['candidates']))
 def test_robots_deny_pdf(self):
  o,c,w,d=self.run_case('User-agent: *\nDisallow: /jobs/\n')
  self.assertFalse(o['pdf_documents']);self.assertNotIn(F['website']+'jobs/a.pdf',c);self.assertIn('sample.or.jp',d)
 def test_http_denial(self):
  o,c,w,d=self.run_case(pdf_status=403);self.assertFalse(o['pdf_documents']);self.assertIn('sample.or.jp',d);self.assertEqual(c.count(F['website']+'jobs/a.pdf'),1)


class DenseFrontier(unittest.TestCase):
 def test_dense_recruitment(self):
  import time
  calls=[];denied=set()
  def api(path,params=None,body=None):
   if path=='facilities':return [F]
   raise AssertionError(path)
  def raw(url):
   calls.append(url);h=Message();p=urlsplit(url).path
   if p=='/robots.txt':h['Content-Type']='text/plain';return 200,h,b'User-agent: *\nAllow: /\n'
   h['Content-Type']='text/html; charset=utf-8'
   if p=='/':return 200,h,HOME.encode()
   if p=='/recruit/':
    links=''.join(f'<a href="/recruit/doctor/{i:02d}.html">内科医師（常勤）</a>' for i in range(16))
    return 200,h,('<html><body><h1>架空総合病院 医師募集</h1><p>東京都架空市架空1-2-3 電話 03-1234-5678</p>'+links+'</body></html>').encode()
   if p.startswith('/recruit/doctor/'):return 200,h,b'<html><body><p>job detail</p></body></html>'
   raise AssertionError(url)
  with patch.object(cap.v25.discover,'raw_get',raw):
   obs=cap.capture(api,blind_meta(F),denied,time.monotonic()+90,HostLocks())
  self.assertEqual(len([x for x in obs['pages'] if '/recruit/doctor/' in x['url']]),16)
  self.assertEqual(len(obs['frontier_attempts']),6)
  self.assertLessEqual(len(calls),MAX_REQUESTS)
  self.assertEqual(len(calls),len(set(calls)))
  self.assertFalse(denied)
if __name__=='__main__':unittest.main()
