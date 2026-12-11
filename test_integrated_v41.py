import csv,json,tempfile,time,unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
import integrated_capture_v41 as c
import batch_discovery_v41 as b

F={'facility_id':'hospital:fixture','name':'架空総合病院','address':'東京都架空区架空1-2-3','phone':'03-1234-5678','website':'http://fixture.example/','prefecture':'東京都','facility_type':'hospital'}
ROOT=F['website'];TLS='https://fixture.example/'
def html(s):return '<html><body><h1>架空総合病院</h1><p>東京都架空区架空1-2-3 電話03-1234-5678</p>'+s+'</body></html>'
def response(t,ct='text/html',status=200,location=None):
 h=Message();h['Content-Type']=ct+'; charset=utf-8'
 if location:h['Location']=location
 return status,h,t.encode() if isinstance(t,str) else t
def robots(s='User-agent: *\nAllow: /\n'):return response(s,'text/plain')
class TransportTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.state=Path(self.tmp.name);self.calls=[];self.writes=[];self.denied=set()
 def tearDown(self):self.tmp.cleanup()
 def api(self,path,params=None,body=None):
  self.assertEqual(path,c.live.DENIED);self.writes.append(body);return []
 def run_capture(self,docs,f=None):
  f=f or F
  def raw(u):
   self.calls.append(u)
   return docs.get(u,response('',status=404))
  with patch.object(c.discover,'raw_get',raw):
   t=c.Transport(self.api,self.denied,f['website'],time.monotonic()+100)
   r=c.capture(f,t,self.state/'raw')
  b.verify_record(r,b.blind_meta(f),self.state);return r
 def test_full_anchor_and_pdf(self):
  docs={ROOT+'robots.txt':robots(),ROOT:response(html('<a href="/recruit/">採用情報</a><a href="https://group.example/recruit/doctor/">法人医師採用</a><a href="/doctor-profile/">医師紹介</a>')),ROOT+'recruit/':response(html('<h2>医師採用情報</h2><a href="/job.pdf">内科医師常勤募集要項</a>')),ROOT+'job.pdf':response(b'%PDF-fixture','application/pdf')}
  with patch.object(c,'parse_pdf',return_value=[{'page':1,'lines':['内科 常勤医師 募集要項','勤務地：架空総合病院']}]):
   r=self.run_capture(docs)
  self.assertEqual(len(r['pdf_documents']),1);self.assertTrue(r['pdf_documents'][0]['candidates'])
  self.assertNotIn('https://group.example/recruit/doctor/',self.calls)
  self.assertLess(self.calls.index(ROOT+'recruit/'),self.calls.index(ROOT+'job.pdf'))
  self.assertTrue(any(x['url']=='https://group.example/recruit/doctor/' for p in r['pages'] for x in p['observed_links']))
  self.assertTrue(all(x['sha256'] for x in r['snapshots']))
 def test_robots_redirect_does_not_upgrade_document(self):
  r=self.run_capture({ROOT+'robots.txt':response('',status=301,location=TLS+'robots.txt'),TLS+'robots.txt':robots(),ROOT:response(html('<h2>医師募集終了</h2>'))})
  self.assertIn(ROOT,self.calls);self.assertEqual(r['identity_strength'],'name_contact')
 def test_real_https_downgrade_stops(self):
  r=self.run_capture({ROOT+'robots.txt':robots(),ROOT:response('',status=301,location=TLS),TLS+'robots.txt':robots(),TLS:response('',status=301,location=ROOT)})
  self.assertEqual(self.calls.count(ROOT),1);self.assertIn('downgrade',r['result']['reason'])
 def test_robots_disallow(self):
  r=self.run_capture({ROOT+'robots.txt':robots('User-agent: *\nDisallow: /\n')})
  self.assertNotIn(ROOT,self.calls);self.assertFalse(r['pages']);self.assertTrue(self.writes)
 def test_robots_html(self):
  r=self.run_capture({ROOT+'robots.txt':response('<html>not robots</html>')})
  self.assertNotIn(ROOT,self.calls);self.assertIn('robots',r['result']['reason'])
 def test_denied_no_requests(self):
  self.denied.add(c.live.host(ROOT));r=self.run_capture({})
  self.assertEqual(self.calls,[]);self.assertFalse(r['pages'])
 def test_restrict_terms(self):
  r=self.run_capture({ROOT+'robots.txt':robots(),ROOT:response(html('<a href="/terms/">利用規約</a><a href="/recruit/">採用情報</a>')),ROOT+'terms/':response(html('スクレイピングは禁止'))})
  self.assertNotIn(ROOT+'recruit/',self.calls);self.assertFalse(r['pages']);self.assertTrue(self.writes)
 def test_sitemap_and_pdf_path(self):
  sitemap='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+ROOT+'recruit/doctor/</loc></url></urlset>'
  docs={ROOT+'robots.txt':robots('User-agent: *\nAllow: /\nSitemap: '+ROOT+'sitemap.xml\n'),ROOT:response(html('案内')),ROOT+'sitemap.xml':response(sitemap,'application/xml'),ROOT+'recruit/doctor/':response(html('<h2>医師募集</h2>'))}
  r=self.run_capture(docs)
  self.assertIn(ROOT+'recruit/doctor/',self.calls);self.assertTrue(any(p['source_kind']=='sitemap' for p in r['pages']))
 def test_unresolved_keeps_anchor_without_following(self):
  r=self.run_capture({ROOT+'robots.txt':robots(),ROOT:response('<html><body><a href="/recruit/doctor/">医師募集</a></body></html>')})
  self.assertEqual(r['identity_strength'],'unresolved');self.assertNotIn(ROOT+'recruit/doctor/',self.calls);self.assertTrue(r['pages'][0]['observed_links'])
 def test_scope(self):
  self.assertFalse(c.scope(ROOT+'branch/index.html',ROOT+'elsewhere/recruit/'))
  self.assertFalse(c.scope(ROOT+'branch/',ROOT+'branch/%2F../elsewhere'))
  self.assertTrue(c.scope(ROOT+'branch/index.html',TLS+'branch/recruit/doctor.pdf','pdf'))
  self.assertFalse(c.scope(ROOT,ROOT+'apply/'));self.assertFalse(c.scope(ROOT,ROOT+'recruit/?authuser=0'))
  self.assertFalse(c.public_lead(ROOT+'recruit/?%70hpsessid=secret'));self.assertTrue(c.public_lead(ROOT+'recruit/?authuser=0'))
class BatchTest(unittest.TestCase):
 def test_cohorts(self):
  dev,fresh=b.load_cohorts();self.assertEqual((len(dev),len(fresh)),(40,160))
 def test_registry_not_candidate(self):
  f=b.blind_meta(dict(F,name='医療法人徳洲会架空徳洲会病院'));o=b.blank(f,'prior_policy_or_robots_stop_no_retry')
  with tempfile.TemporaryDirectory() as t:
   s=b.export([o],Path(t)/'result',{f['facility_id']})
   self.assertEqual(s['total']['primary_facilities'],0);self.assertEqual(s['total']['dispatch_facilities'],1)
   self.assertEqual(s['organization_groups'],1);self.assertFalse(s['published'])
 def test_unconfirmed_scope_downgraded(self):
  f=b.blind_meta(F);o=b.blank(f,'facility_identity_review',attempted=True)
  o['pages']=[dict(url=ROOT,checked_at='2026-12-11T00:00:00+00:00',units=[],observed_links=[dict(url=ROOT+'recruit/doctor/',from_url=ROOT,link_label='医師募集')])]
  with tempfile.TemporaryDirectory() as t:
   s=b.export([o],Path(t)/'result',{f['facility_id']},registry=[])
   self.assertEqual(s['total']['queues'],{'general_review':1})
 def test_archive_no_secret_and_no_guessed_manual(self):
  f=b.blind_meta(F);o=b.blank(f,'review')
  o['pages']=[dict(url=ROOT,checked_at='2026-12-11T00:00:00+00:00',units=[],observed_links=[dict(url=ROOT+'recruit/?PHPSESSID=x',from_url=ROOT,link_label='採用情報')])]
  o['result']['manual_leads']=[dict(url=ROOT+'recruit/doctor/',from_url=ROOT+'missing/',link_label='医師募集')]
  self.assertFalse(b.enrich(o)['pages'][0]['observed_links'])
 def test_checkpoint_resume_no_revisit(self):
  f=b.blind_meta(F);prior={}
  with tempfile.TemporaryDirectory() as t:
   state=Path(t)/'checkpoint'
   with patch.object(b.clinic,'denied_hosts',return_value={c.live.host(ROOT)}),patch.object(b.discover,'api',side_effect=AssertionError('unexpected db call')):
    a=b.batch([f],prior,state,minutes=1);z=b.batch([f],prior,state,minutes=1,resume=True)
   self.assertEqual(a,z);self.assertEqual(a[0]['result']['requests'],0)
   p=b.record_path(state,f['facility_id']);p.write_text('{}')
   with self.assertRaises(ValueError):b.validate_checkpoint(state,[f])
if __name__=='__main__':unittest.main()
