import io, unittest, types, copy, subprocess, datetime, shutil
from email.message import Message
from urllib.parse import urljoin
from pdf_review_v34 import *
from capture_pdf_v34 import fetcher_class,capture_pdfs
from navigation_guard_v34 import rerank
F={'facility_id':'synthetic:1','name':'架空総合病院','website':'https://sample.or.jp/'}
ROOT=F['website']; BASE=ROOT+'recruit/'
EDGE={'url':ROOT+'docs/a.pdf','from_url':BASE,'link_label':'内科医師（常勤）','pdf_triage':'eligible','priority':100,'source_checked_at':'2026-12-10T02:00:00Z'}
RESULT={'status':'recruitment_found','official_status':'verified_name_match'}
def source():return {'url':BASE,'root_provenance':'master','fallback_mode':'none','structure_integrity':True,'scope_outside_master_path':False,'truncated':False,'checked_at':EDGE['source_checked_at'],'identity':{'whole_page':{'name':True,'phone':True}},'pdf_links':[{k:v for k,v in EDGE.items() if k!='source_checked_at'}]}
def pdf(lines):
 from reportlab.pdfgen import canvas
 from reportlab.pdfbase import pdfmetrics
 from reportlab.pdfbase.cidfonts import UnicodeCIDFont
 pdfmetrics.registerFont(UnicodeCIDFont('HeiseiMin-W3'));b=io.BytesIO();c=canvas.Canvas(b)
 for p in lines:
  c.setFont('HeiseiMin-W3',12)
  for i,t in enumerate(p):c.drawString(60,780-i*25,t)
  c.showPage()
 c.save();return b.getvalue()
def headers(content='application/pdf'):
 h=Message();h['Content-Type']=content;return h
class Policy(unittest.TestCase):
 def test_observed_label(self):
  p=types.SimpleNamespace(links=[('/docs/a.pdf','内科医師（常勤）'),('/docs/b.pdf','看護師募集'),('https://other.org/c.pdf','医師募集'),('/docs/d.pdf?x=1','医師募集'),('/docs/e.pdf','入院案内'),('/docs/f.pdf','医師募集要項')]);r=collect_links(p,BASE,ROOT,urljoin,job_page=True);self.assertEqual({e['url'] for e in r if e['pdf_triage']=='eligible'},{ROOT+'docs/a.pdf',ROOT+'docs/f.pdf'})
 def test_generic_context(self):
  p=types.SimpleNamespace(links=[('/docs/a.pdf','募集要項')]);self.assertEqual(collect_links(p,BASE,ROOT,urljoin,job_page=False)[0]['pdf_triage'],'manual_review');self.assertEqual(collect_links(p,BASE,ROOT,urljoin,job_page=True)[0]['pdf_triage'],'eligible')
 def test_exact_host(self):self.assertFalse(pdf_url('https://sample.or.jp.evil.org/docs/a.pdf',ROOT))
 def test_http(self):self.assertFalse(pdf_url('http://sample.or.jp/docs/a.pdf',ROOT))
 def test_query(self):self.assertFalse(pdf_url(EDGE['url']+'?x=1',ROOT))
 def test_form(self):self.assertFalse(pdf_url(ROOT+'apply/a.pdf',ROOT))
 def test_selection(self):self.assertEqual(select_links([source()],ROOT,RESULT,set()),[EDGE])
 def test_deny(self):self.assertFalse(select_links([source()],ROOT,RESULT,{'sample.or.jp'}))
 def test_terms(self):self.assertFalse(select_links([source()],ROOT,dict(RESULT,reason='terms_not_checked'),set()))
 def test_no_identity(self):p=source();p['identity']={};self.assertFalse(select_links([p],ROOT,RESULT,set()))
 def test_no_fresh(self):p=source();p['checked_at']='';self.assertFalse(select_links([p],ROOT,RESULT,set()))
 def test_no_chain(self):p=source();p['root_provenance']='reviewed_external_link';self.assertFalse(select_links([p],ROOT,RESULT,set()))
 def test_no_truncated(self):p=source();p['truncated']=True;self.assertFalse(select_links([p],ROOT,RESULT,set()))
 def test_outside_facility_path(self):p=source();p['scope_outside_master_path']=True;self.assertFalse(select_links([p],ROOT,RESULT,set()))
 def test_no_observed_link(self):p=source();p['pdf_links']=[];self.assertFalse(select_links([p],ROOT,RESULT,set()))
 def test_limit(self):p=source();p['pdf_links']=[dict(p['pdf_links'][0],url=ROOT+f'{i}.pdf') for i in range(10)];self.assertEqual(len(select_links([p],ROOT,RESULT,set())),6)
class Parser(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  if not all(shutil.which(x) for x in ('pdfinfo','pdftotext','prlimit')):raise RuntimeError('Poppler and prlimit are mandatory for tests')
 def test_japanese_pdf(self):
  b=pdf([['内科医師（常勤）を募集しています。']]);r=review_document(F,EDGE,'2026-12-10T00:00:00Z',b,parse_pdf(b));self.assertEqual([(x['specialty'],x['employment'],x['status']) for x in r['candidates']],[('内科','常勤','pdf_active_wording_review')]);self.assertFalse(r['layout_verified']);self.assertFalse(r['candidates'][0]['auto_publish'])
 def test_field_pair(self):
  b=pdf([['医師募集要項','消化器内科医師','雇用形態：非常勤']]);r=review_document(F,EDGE,'t',b,parse_pdf(b));self.assertTrue(any(x['specialty']=='消化器内科' and x['employment']=='非常勤' and x['status']=='pdf_requirements_review' for x in r['candidates']))
 def test_cross_page(self):
  b=pdf([['内科医師','募集要項'],['雇用形態：常勤']]);r=review_document(F,EDGE,'t',b,parse_pdf(b));self.assertFalse(any(x['specialty'] and x['employment'] for x in r['candidates']))
 def test_multiple_roles(self):
  b=pdf([['医師募集要項','内科医師','外科医師','雇用形態：常勤']]);r=review_document(F,EDGE,'t',b,parse_pdf(b));self.assertFalse(any(x['specialty'] and x['employment'] for x in r['candidates']))
 def test_closed(self):
  b=pdf([['内科医師（常勤）募集中','募集終了']]);r=review_document(F,EDGE,'t',b,parse_pdf(b));self.assertFalse(any(x['status']=='pdf_active_wording_review' for x in r['candidates']))
 def test_column_boundary(self):
  b=b'%PDF-test';r=review_document(F,EDGE,'t',b,[{'page':1,'lines':['内科医師      （常勤）募集中']}]);self.assertFalse(r['candidates'])
 def test_dentist(self):
  b=pdf([['歯科医師（常勤）を募集しています。']]);r=review_document(F,EDGE,'t',b,parse_pdf(b));self.assertFalse(r['candidates'])
 def test_blank(self):
  with self.assertRaises(PDFDeferred):parse_pdf(pdf([[]]))
 def test_pages(self):
  with self.assertRaisesRegex(PDFDeferred,'page_limit'):parse_pdf(pdf([['内科医師']]*9))
 def test_corrupt(self):
  with self.assertRaises(PDFDeferred):parse_pdf(b'%PDF-malformed')
 def test_invalid_magic(self):
  with self.assertRaises(PDFDeferred):parse_pdf(b'<html>not pdf</html>')
 def test_size(self):
  with self.assertRaises(PDFDeferred):parse_pdf(b'%PDF-'+b'0'*MAX_BYTES)
 def test_timeout(self):
  def timeout(*a,**k):raise subprocess.TimeoutExpired('pdfinfo',8)
  with self.assertRaisesRegex(PDFDeferred,'timeout'):parse_pdf(b'%PDF-test',runner=timeout)
 def test_usage(self):
  b=pdf([['スクレイピングは禁止です。','内科医師（常勤）募集中']]);
  with self.assertRaisesRegex(PDFDeferred,'usage_restriction'):parse_pdf(b)
class Deferred(Exception):pass
class FakeBase:
 def __init__(self,api,denied,root,deadline):self.denied=denied;self.root=root;self.deadline=deadline;self.requests=0;self.allowed_calls=[];self.stop_calls=[]
 def allowed(self,u):self.allowed_calls.append(u)
 def stop_host(self,u,reason):self.denied.add(host(u));self.stop_calls.append(reason);raise PermissionError(reason)
class Network(unittest.TestCase):
 def setUp(self):
  self.calls=[];self.response=(200,headers(),b'%PDF-fixture');self.live=types.SimpleNamespace(Deferred=Deferred,host=host,MAX_REQUESTS=20,now=lambda:datetime.datetime(2026,12,10,tzinfo=datetime.timezone.utc));self.discover=types.SimpleNamespace(raw_get=self.raw,normalize_url=lambda x:x);self.ins=[];self.clock=lambda:0;self.cls=fetcher_class(FakeBase,self.live,self.discover,self.ins,clock=self.clock);self.f=self.cls(None,set(),ROOT,99)
 def raw(self,u):self.calls.append(u);return self.response
 def test_budget_shared(self):self.f.requests=20;self.assertRaises(Deferred,self.f.raw_pdf,EDGE['url']);self.assertFalse(self.calls)
 def test_deny_shared(self):self.f.denied.add(host(ROOT));self.assertRaises(PermissionError,self.f.raw_pdf,EDGE['url']);self.assertFalse(self.calls)
 def test_same_root(self):self.assertRaises(Deferred,self.f.raw_pdf,'https://elsewhere.org/a.pdf');self.assertFalse(self.calls)
 def test_robots_first(self):
  self.f.allowed=lambda u:(_ for _ in ()).throw(PermissionError('robots_disallow'));self.assertRaises(PermissionError,fetch_pdf,self.f,EDGE,ROOT,clock=self.clock,normalize=lambda x:x,now=self.live.now);self.assertFalse(self.calls)
 def test_robots_consumes_budget(self):
  self.f.requests=19;self.f.allowed=lambda u:setattr(self.f,'requests',20);self.assertRaises(Deferred,self.f.raw_pdf,EDGE['url']);self.assertFalse(self.calls)
 def test_no_redirect(self):self.response=(302,headers(),b'');self.assertRaisesRegex(PDFDeferred,'no_redirect',fetch_pdf,self.f,EDGE,ROOT,clock=self.clock,normalize=lambda x:x,now=self.live.now);self.assertEqual(self.calls,[EDGE['url']])
 def test_nonpdf(self):self.response=(200,headers('text/html'),b'<html>blocked</html>');self.assertRaisesRegex(PDFDeferred,'not_pdf',fetch_pdf,self.f,EDGE,ROOT,clock=self.clock,normalize=lambda x:x,now=self.live.now)
 def test_block(self):self.response=(403,headers(),b'');self.assertRaises(PermissionError,self.f.raw_pdf,EDGE['url']);self.assertIn(host(ROOT),self.f.denied)
 def test_success(self):
  docs,attempts=capture_pdfs(F,[source()],ROOT,RESULT,self.f,self.live,self.discover,clock=self.clock,parser=lambda b:[{'page':1,'lines':['内科医師（常勤）募集中']}]);self.assertEqual(len(docs),1);self.assertEqual(self.f.allowed_calls,[EDGE['url']]);self.assertEqual(self.f.requests,1);self.assertEqual(attempts[0]['status'],'parsed_review_only')
 def test_no_pdf_if_terms(self):
  docs,attempts=capture_pdfs(F,[source()],ROOT,dict(RESULT,reason='terms_not_checked'),self.f,self.live,self.discover,clock=self.clock);self.assertFalse(docs);self.assertFalse(self.calls)
class Ranking(unittest.TestCase):
 def test_profile_demoted(self):self.assertEqual(rerank([{'url':ROOT+'about/doctor/1','link_label':'医師紹介','score':100}])[0]['score'],1)
 def test_explicit_job(self):self.assertEqual(rerank([{'url':ROOT+'recruit/doctor/1','link_label':'内科医師（常勤）','score':100}])[0]['score'],110)
 def test_job_not_demoted(self):self.assertGreater(rerank([{'url':ROOT+'about/doctor/recruit','link_label':'医師募集','score':100}])[0]['score'],100)
 def test_no_new_urls(self):e={'url':ROOT+'recruit/','link_label':'採用情報','score':85};self.assertEqual(rerank([e])[0]['url'],e['url'])
if __name__=='__main__':unittest.main()
