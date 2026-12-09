import unittest
from types import SimpleNamespace
from urllib.parse import urljoin,urlsplit
from discovery_v27 import kind,rerank,capture_reason

ROOT='https://example.org/hospital/'
GATE='https://example.org/recruit/'
def host(u):return urlsplit(u).hostname
def rank(links,base=GATE,legacy=()):
    return rerank(SimpleNamespace(links=links),base,ROOT,legacy,clean=urljoin,valid=lambda u: urlsplit(u).scheme in ('https','http'),approved=lambda u,r:host(u)==host(r) and not u.endswith('.pdf'),is_form=lambda u,l:'/apply/' in u,host=host)

class TestRank(unittest.TestCase):
    def test_physician_sibling(self):
        result=rank([('/recruit/clerical/','医療事務'),('/recruit/ophthalmologist/','眼科医師')]); self.assertEqual(result[0]['url'],'https://example.org/recruit/ophthalmologist/')
    def test_root_to_corporate(self):
        self.assertEqual(rank([('/recruit/','採用情報')],ROOT)[0]['score'],65)
    def test_training_not_physician(self):
        self.assertEqual(kind(GATE+'resident/','初期研修医',GATE),'other')
    def test_dental_not_physician(self):
        self.assertEqual(kind(GATE+'dentist/','歯科医師募集',GATE),'other')
    def test_other_role_parent(self):
        self.assertEqual(kind(GATE+'doctor/assistant/','医師事務作業補助',GATE),'other')
    def test_profile(self):
        self.assertFalse(rank([('/doctor/','医師紹介')]))
    def test_form(self):
        self.assertFalse(rank([('/recruit/doctor/apply/','医師募集')]))
    def test_external_pdf(self):
        self.assertFalse(rank([('https://other.example/recruit/doctor/','医師募集'),('/recruit/doctor.pdf','医師募集')]))
    def test_external_legacy_manual_preserved(self):
        r=rank([],legacy=[{'url':'https://other.example/recruit/','link_label':'採用情報','score':10,'from_url':GATE}]);self.assertEqual(len(r),1)
    def test_generic_recruit_navigation_not_added(self):self.assertFalse(rank([('/recruit/message/','ご挨拶'),('/recruit/benefits/','福利厚生')]))
    def test_nonjob_legacy_removed(self):self.assertFalse(rank([],legacy=[{'url':GATE+'doctor-profile/','link_label':'医師紹介','score':45,'from_url':GATE}]))
    def test_no_guessed_paths(self):self.assertEqual(rank([]),[])
    def test_no_external_root(self):self.assertFalse(rank([('/recruit/doctor/','医師募集')],base='https://other.example/recruit/'))
    def test_order_existing_other(self):
        old=[{'url':GATE+'nurse/','link_label':'看護師募集','score':99,'from_url':GATE}];r=rank([('/recruit/doctor/','医師募集')],legacy=old);self.assertEqual([x['score'] for x in r],[100,1])
    def test_denied(self):self.assertEqual(capture_reason({'result':{'status':'blocked','reason':'HTTP 403'}}),'policy_blocked')
    def test_empty(self):self.assertEqual(capture_reason({'result':{},'pages':[]}),'no_parsed_source')
    def test_budget(self):self.assertEqual(capture_reason({'result':{'reason':'request_or_time_budget'}}),'budget_limited')
    def test_observed_not_negative(self):self.assertEqual(capture_reason({'pages':[{}],'result':{'status':'not_found'}}),'observed_scope_only')
if __name__=='__main__':unittest.main()
