import unittest,copy
from frontier_v35 import plan,explicit,key
ROOT='https://example.or.jp/'
BASE={'official_status':'verified_name_match','status':'recruitment_found','manual_leads':[]}
def fixture():
 p={'url':ROOT,'requested_url':ROOT,'root_provenance':'master','scope_outside_master_path':False,'structure_integrity':True,'truncated':False,'fallback_mode':'none','checked_at':'2026-12-10','identity':{'whole_page':{'name':True,'phone':True}},'units':[],'pdf_links':[]}
 p['observed_links']=[{'url':ROOT+f'recruit/doctor/{i}.html','from_url':ROOT,'link_label':'内科医師(常勤)','score':110} for i in range(10)]
 return p
class Frontier(unittest.TestCase):
 def test_bounded(self):self.assertEqual(len(plan([fixture()],ROOT,BASE,set(),14)['html']),6)
 def test_budget(self):self.assertEqual(len(plan([fixture()],ROOT,BASE,set(),19)['html']),1)
 def test_no_budget(self):self.assertFalse(plan([fixture()],ROOT,BASE,set(),20)['html'])
 def test_denied(self):self.assertFalse(plan([fixture()],ROOT,BASE,{'example.or.jp'},0)['html'])
 def test_terms(self):self.assertFalse(plan([fixture()],ROOT,dict(BASE,reason='terms_not_checked'),set(),0)['html'])
 def test_bad_identity(self):p=fixture();p['identity']={};self.assertFalse(plan([p],ROOT,BASE,set(),0)['html'])
 def test_external_source(self):p=fixture();p['root_provenance']='reviewed_external_link';self.assertFalse(plan([p],ROOT,BASE,set(),0)['html'])
 def test_failed(self):p=fixture();url=p['observed_links'][0]['url'];self.assertNotIn(url,[x['url'] for x in plan([p],ROOT,dict(BASE,manual_leads=[{'url':url,'reason':'HTTP 404'}]),set(),0)['html']])
 def test_page_limit(self):p=fixture();url=p['observed_links'][0]['url'];self.assertIn(url,[x['url'] for x in plan([p],ROOT,dict(BASE,manual_leads=[{'url':url,'reason':'page_limit_manual_only'}]),set(),0)['html']])
 def test_other_role(self):e=fixture()['observed_links'][0];e['link_label']='医師事務作業補助者募集';self.assertFalse(explicit(e))
 def test_profile(self):e=fixture()['observed_links'][0];e['link_label']='内科医師インタビュー';self.assertFalse(explicit(e))
 def test_external_url(self):p=fixture();p['observed_links'][0]['url']='https://elsewhere.or.jp/recruit/doctor/0.html';self.assertNotIn(p['observed_links'][0]['url'],[x['url'] for x in plan([p],ROOT,BASE,set(),0)['html']])
 def test_percent(self):self.assertEqual(key(ROOT+'%e5%8c%bb/'),key(ROOT+'%E5%8C%BB'))
 def test_pdf_reserve(self):
  p=fixture();p['pdf_links']=[{'url':ROOT+f'{i}.pdf','from_url':ROOT,'link_label':'医師募集','pdf_triage':'eligible','priority':100} for i in range(4)]
  q=plan([p],ROOT,BASE,set(),14);self.assertEqual(q['pdf_reserve'],4);self.assertEqual(len(q['html']),2)
if __name__=='__main__':unittest.main()

class Extension(unittest.TestCase):
 def run_case(self,deny=False):
  import types,re
  from frontier_v35 import extend
  class Deferred(Exception):pass
  class Fetch:
   deadline=99;requests=14
   def __init__(self):self.denied=set();self.calls=[]
   def page(self,url):
    self.calls.append(url);self.requests+=1
    if deny:self.denied.add('example.or.jp');raise PermissionError('HTTP 403')
    return url,types.SimpleNamespace(all_text='医師募集')
   def stop_host(self,url,reason):raise PermissionError(reason)
  f=Fetch();p=fixture();pages=[p];r=copy.deepcopy(BASE)
  r['manual_leads']=[dict(e,reason='page_limit_manual_only') for e in p['observed_links']]
  live=types.SimpleNamespace(MAX_REQUESTS=20,Deferred=Deferred,now=lambda:0);clinic=types.SimpleNamespace(RESTRICTIONS=re.compile('禁止'))
  def parser(final,doc,name,edge,checked):pages.append(dict(p,url=final,requested_url=edge['url'],observed_links=[],pdf_links=[]))
  a=extend({'name':'架空病院'},pages,ROOT,r,f,parser,clinic,live,clock=lambda:0)
  return a,f,pages,r
 def test_extension_same_request_cap(self):
  a,f,p,r=self.run_case();self.assertEqual(len(a),6);self.assertEqual(f.requests,20);self.assertEqual(len(set(f.calls)),6);self.assertTrue(all(x['status']=='parsed_review_only' for x in a))
 def test_extension_stop_denied(self):
  a,f,p,r=self.run_case(True);self.assertEqual(len(a),1);self.assertEqual(r['status'],'blocked');self.assertIn('example.or.jp',f.denied)
