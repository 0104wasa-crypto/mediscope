import unittest,copy
from types import SimpleNamespace
from navigation_v32 import classify,select_route,can_navigate,rank_link,observed_links,traversal
from pilot_v32 import load_rows
BASE={'status':'recruitment_found','official_status':'verified_name_match'}
def fixture(master='https://sample-med.or.jp/',target='https://recruit.sample-med.or.jp/doctor/'):
    f={'facility_id':'hospital:999','website':master}
    e={'url':target,'from_url':master,'link_label':'医師採用情報','score':100}
    p={'url':master,'root_provenance':'master','checked_at':'2026-12-10T02:00:00Z','fallback_mode':'none','structure_integrity':True,'truncated':False,'identity':{'whole_page':{'name':True,'phone':True}},'observed_links':[e]}
    return f,p,e
class Generic(unittest.TestCase):
    def test_not_registry(self):
        f,p,e=fixture()
        self.assertEqual(classify(f,p,e,BASE,set()),'same_org_recruit_subdomain_candidate')
        edge,mode=select_route(f,[p],BASE,set(),True)
        self.assertEqual(mode,'generic_subdomain_navigation_only')
        self.assertTrue(can_navigate(f,e['url'],edge,[p],BASE,set(),True))
    def test_opt_in(self):
        f,p,e=fixture();self.assertIsNone(select_route(f,[p],BASE,set(),False)[0])
    def test_distinct_domain(self):
        f,p,e=fixture(target='https://recruit.other-med.or.jp/doctor/')
        self.assertEqual(classify(f,p,e,BASE,set()),'distinct_domain_manual_review')
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_spoof_suffix(self):
        f,p,e=fixture(target='https://recruit.sample-med.or.jp.evil.com/')
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_hosted(self):
        f,p,e=fixture('https://wordpress.com/','https://recruit.wordpress.com/')
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_http(self):
        f,p,e=fixture(target='http://recruit.sample-med.or.jp/doctor/')
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_query(self):
        f,p,e=fixture(target='https://recruit.sample-med.or.jp/doctor/?x=1')
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_deny(self):
        f,p,e=fixture()
        for h in ('sample-med.or.jp','recruit.sample-med.or.jp'):
            self.assertIsNone(select_route(f,[p],BASE,{h},True)[0])
    def test_identity(self):
        f,p,e=fixture();p['identity']['whole_page']['phone']=False
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_no_link(self):
        f,p,e=fixture();p['observed_links']=[]
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_terms(self):
        f,p,e=fixture()
        self.assertIsNone(select_route(f,[p],dict(BASE,reason='terms_not_checked'),set(),True)[0])
    def test_truncated(self):
        f,p,e=fixture();p['truncated']=True
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_no_chain(self):
        f,p,e=fixture();p['root_provenance']='reviewed_external_link'
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_recruit_label_required(self):
        f,p,e=fixture();e['link_label']='こちら'
        self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_no_pdf_form(self):
        for path in ('/doctor/file.pdf','/doctor/apply/'):
            f,p,e=fixture(target='https://recruit.sample-med.or.jp'+path)
            self.assertIsNone(select_route(f,[p],BASE,set(),True)[0])
    def test_single_route(self):
        f,p,e=fixture()
        p['observed_links'].append(dict(e,url='https://career.sample-med.or.jp/',score=85))
        self.assertEqual(select_route(f,[p],BASE,set(),True)[0]['url'],e['url'])
class Ranking(unittest.TestCase):
    def test_priority(self):
        def r(label,path):return rank_link({'url':'https://example.org'+path,'link_label':label})[1]
        self.assertGreater(r('消化器内科医師募集','/recruit/doctor'),r('医師インタビュー','/recruit/doctor/interview/'))
        self.assertGreater(r('募集要項','/recruit/'),r('病院概要','/about/'))
        self.assertEqual(r('看護師募集','/recruit/nurse/'),0)
    def test_mixed_gateway(self):
        self.assertGreater(rank_link({'url':'https://example.org/recruit/','link_label':'医師・看護師採用情報'})[1],0)
    def test_raw_link(self):
        base='https://example.org/hospital/'
        page=SimpleNamespace(links=[('/recruit/','採用情報'),('/other/doctor/','医師紹介'),('https://recruit.example.org/doctor/','医師採用情報'),('/recruit/apply/','応募フォーム')])
        edges=observed_links(page,base,base,[])
        self.assertIn('https://recruit.example.org/doctor/',[x['url'] for x in edges])
        queue=traversal(edges,base)
        self.assertEqual([x['url'] for x in queue],['https://example.org/recruit/'])
    def test_external_no_chain(self):
        base='https://recruit.example.org/doctor/'
        page=SimpleNamespace(links=[('/doctor/gastro/','消化器内科'),('https://another.org/doctor/','医師採用情報')])
        edges=observed_links(page,base,base,[],True)
        self.assertEqual([x['url'] for x in edges],['https://recruit.example.org/doctor/gastro/'])
    def test_development_cohort(self):self.assertEqual(len(load_rows()),16)
if __name__=='__main__':unittest.main()
