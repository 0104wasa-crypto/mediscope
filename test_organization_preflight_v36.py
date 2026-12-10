import unittest,re,types,datetime
from urllib.parse import urljoin,urlsplit
from organization_preflight_v36 import *
F={'facility_id':'synthetic','name':'医療法人架空会 架空病院','website':'https://hospital.example/','address':'東京都架空市1-2-3','phone':'03-1234-5678','prefecture':'東京都'}
SOURCE='https://org.example/recruit/';PORTAL='https://doctors.org.example/';DIRECTORY=PORTAL+'workplace/';MEMBER=DIRECTORY+'hospital';LIST=PORTAL+'jobs/'
R={'organization_id':'org:synthetic','legal_name_aliases':['医療法人架空会'],'organization_source':SOURCE,'portal_root':PORTAL,'membership_directory':DIRECTORY,'source_link_label':'医師Doctor','review_date':'2026-12-10'}
def unit(t,kind='text',head='h'):
 return {'kind':kind,'text':t,'heading_path':[{'id':head,'text':'架空病院'}],'structure_integrity':True}
def p(links=(),units=(),body=''):
 return types.SimpleNamespace(links=links,structure=types.SimpleNamespace(units=list(units),truncated=False),fallback_mode='none',structure_integrity=True,all_text=body)
def block():
 return [unit('架空病院（東京都）','heading'),unit('所在地：東京都架空市1-2-3'),unit('電話：03-1234-5678'),unit('募集科目'),unit('内科、外科'),unit('別病院','heading','other'),unit('募集科目',head='other'),unit('小児科',head='other')]
def fixture():
 return {SOURCE:p([(PORTAL,'医師Doctor')]),PORTAL:p([(DIRECTORY,'職場紹介')]),DIRECTORY:p([(MEMBER,'架空病院（東京都）')]),MEMBER:p([(F['website'],'架空病院'),(LIST,'求人を探す')],block()),LIST:p([],block())}
class Deferred(Exception):pass
class Lock:
 def __enter__(self):return self
 def __exit__(self,*a):return False
class Locks:
 def get(self,u):return Lock()
def run(pages=None,denied=None):
 if pages is None:pages=fixture()
 if denied is None:denied=set()
 calls=[]
 class Fetcher:
  def __init__(self,api,denied,root,deadline):self.requests=0;self.root=root;self.denied=denied
  def raw(self,url):calls.append(url);self.requests+=1;return pages[url]
  def page(self,url):return url,self.raw(url)
  def stop_host(self,u,reason):self.denied.add(urlsplit(u).hostname);raise PermissionError(reason)
 clinic=types.SimpleNamespace(RESTRICTIONS=re.compile('自動取得禁止'),clean_link=urljoin)
 live=types.SimpleNamespace(Deferred=Deferred,host=lambda u:urlsplit(u).hostname,now=lambda:datetime.datetime(2026,12,10,tzinfo=datetime.timezone.utc))
 report=preflight(None,F,R,denied,99,Locks(),fetcher=Fetcher,clinic=clinic,live=live,phone_parser=lambda t:{re.sub(r'\D','',s) for s in re.findall(r'\d{2,4}-\d{2,4}-\d{4}',t)},address_key=lambda t:re.sub(r'[-\s]','',t),clock=lambda:0)
 return report,calls
class Routes(unittest.TestCase):
 def test_exact_chain(self):
  r,c=run();self.assertEqual(c,[SOURCE,PORTAL,DIRECTORY,MEMBER,LIST]);self.assertEqual(r['status'],'scoped_job_list_review');self.assertEqual([x['specialty'] for x in r['specialty_reviews']],['内科','外科']);self.assertTrue(all(not x['employment'] for x in r['specialty_reviews']));self.assertFalse(r['auto_publish'])
 def test_no_portal_if_unobserved(self):
  x=fixture();x[SOURCE]=p([('https://unrelated.example/','医師Doctor')]);r,c=run(x);self.assertEqual(c,[SOURCE])
 def test_no_cross_origin_directory(self):
  x=fixture();x[PORTAL]=p([('https://unrelated.example/','職場紹介')]);r,c=run(x);self.assertEqual(c,[SOURCE,PORTAL])
 def test_no_similar_name(self):
  x=fixture();x[DIRECTORY]=p([(MEMBER,'架空病院分院（東京都）')]);r,c=run(x);self.assertNotIn(MEMBER,c)
 def test_no_ambiguous_member(self):
  x=fixture();x[DIRECTORY].links.append((DIRECTORY+'other','架空病院（東京都）'));r,c=run(x);self.assertNotIn(MEMBER,c)
 def test_no_backlink(self):
  x=fixture();x[MEMBER].links=[(LIST,'求人を探す')];r,c=run(x);self.assertNotIn(LIST,c)
 def test_contact_mismatch(self):
  x=fixture();x[MEMBER].structure.units=[unit('架空病院','heading'),unit('電話：03-8888-8888')];r,c=run(x);self.assertNotIn(LIST,c)
 def test_reject_denied_master(self):r,c=run(denied={'hospital.example'});self.assertFalse(c)
 def test_reject_denied_portal(self):r,c=run(denied={'doctors.org.example'});self.assertFalse(c)
 def test_terms_stop(self):
  x=fixture();x[PORTAL].all_text='自動取得禁止';r,c=run(x);self.assertEqual(r['status'],'blocked');self.assertNotIn(DIRECTORY,c)
 def test_external_terms_stop(self):
  x=fixture();x[PORTAL].links.append(('https://unrelated.example/terms','利用規約'));r,c=run(x);self.assertNotIn(DIRECTORY,c)
 def test_no_form(self):
  x=fixture();x[MEMBER].links=[(F['website'],'架空病院'),(PORTAL+'apply/','求人を探す')];r,c=run(x);self.assertNotIn(PORTAL+'apply/',c)
 def test_no_query(self):self.assertFalse(same_origin(PORTAL+'jobs/?x=1',PORTAL))
 def test_no_unknown_employment(self):r,c=run();self.assertTrue(all(x['employment']=='' for x in r['specialty_reviews']))
 def test_ambiguous_heading(self):
  x=fixture();x[LIST].structure.units.append(unit('架空病院','heading','duplicate'));r,c=run(x);self.assertFalse(r['specialty_reviews'])
 def test_no_wrong_scope_contact(self):
  x=fixture();x[LIST].structure.units=[unit('架空病院','heading'),unit('募集科目'),unit('内科'),unit('別病院','heading','other'),unit('電話：03-1234-5678',head='other')];r,c=run(x);self.assertFalse(r['specialty_reviews'])
if __name__=='__main__':unittest.main()
