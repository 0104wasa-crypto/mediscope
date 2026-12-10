import unittest,types,datetime
from identity_recovery_v391 import *
F=dict(facility_id='hospital:test',name='医療法人社団架空会 山崎病院',website='http://www.example.org/',address='東京都架空区竹丘3丁目4番25号',phone='03-1234-5678',prefecture='東京都',facility_type='hospital')
ROOT=F['website'];AT=lambda:datetime.datetime(2026,12,11,tzinfo=datetime.timezone.utc)
def page(t='',links=(),units=()):
    return types.SimpleNamespace(all_text=t,links=list(links),structure=types.SimpleNamespace(units=[dict(kind='heading',text=x,heading_path=[]) for x in units]))
class Fake:
    def __init__(self,docs):self.docs=docs;self.requests=0;self.calls=[]
    def page(self,u):
        self.requests+=1;self.calls.append(u)
        r=self.docs[u]
        if isinstance(r,Exception):raise r
        return r if isinstance(r,tuple) else (u,r)
    def stop_host(self,u,reason):raise PermissionError(reason)
class Test(unittest.TestCase):
    def test_variant(self):self.assertTrue(identity_evidence(F,'山﨑病院 東京都架空区竹丘3-4-25')['supported'])
    def test_phone_address(self):
        f=dict(F,name='医療法人社団架空会山崎病院');self.assertTrue(identity_evidence(f,'山﨑病院 東京都架空区竹丘3-4-25 電話03-1234-5678')['supported'])
    def test_no_name_only(self):self.assertFalse(identity_evidence(F,'山﨑病院')['supported'])
    def test_no_wrong_street(self):self.assertFalse(identity_evidence(F,'山﨑病院 東京都架空区竹丘3-4-250')['supported'])
    def test_no_partial_contact(self):self.assertFalse(identity_evidence(F,'別病院 電話03-1234-5678')['supported'])
    def test_cats(self):
        self.assertEqual(category('prior_unavailable_review:denied_host_no_retry'),'policy_no_retry')
        self.assertEqual(category('prior_unavailable_review:robots_unexpected_html'),'robots_no_retry')
        self.assertEqual(category('preflight:facility_identity_review'),'identity_review')
        self.assertEqual(category('external_redirect_or_pdf'),'master_url_manual')
    def test_scope(self):
        self.assertTrue(scope('https://example.org/recruit/',ROOT))
        self.assertFalse(scope('http://example.org/recruit/','https://www.example.org/'))
        self.assertFalse(scope('https://other.example.org/recruit/',ROOT))
        self.assertFalse(scope(ROOT+'recruit/?q=1',ROOT))
        self.assertFalse(scope(ROOT+'apply/',ROOT))
    def test_shared_path(self):
        self.assertTrue(scope('https://example.org/a/recruit/','https://example.org/a/'))
        self.assertFalse(scope('https://example.org/b/recruit/','https://example.org/a/'))
    def test_identity_failure_keeps_lead_no_follow(self):
        q=Fake({ROOT:page('名称不明',[(ROOT+'recruit/doctor/','医師募集')])})
        r=recover(F,q,now=AT)
        self.assertFalse(r['identity_supported']);self.assertEqual(q.calls,[ROOT])
        self.assertEqual(r['review_leads'][0]['priority'],1)
        self.assertFalse(r['review_leads'][0]['verified_vacancy'])
    def test_recover_from_about(self):
        q=Fake({ROOT:page('山﨑病院',[(ROOT+'about/','病院概要'),(ROOT+'recruit/','採用案内')]),ROOT+'about/':page('山﨑病院 東京都架空区竹丘3-4-25'),ROOT+'recruit/':page('山﨑病院',units=['医師募集'])})
        r=recover(F,q,now=AT);self.assertTrue(r['identity_supported']);self.assertEqual(q.calls,[ROOT,ROOT+'about/',ROOT+'recruit/'])
        self.assertTrue(any(x['priority']==3 for x in r['review_leads']))
    def test_no_external_fetch(self):
        q=Fake({ROOT:page('山﨑病院 03-1234-5678',[('https://group.example.org/recruit/doctor/','医師募集')])})
        r=recover(F,q,now=AT);self.assertEqual(q.calls,[ROOT]);self.assertEqual(r['review_leads'][0]['priority'],2)
    def test_stop_after_policy(self):
        q=Fake({ROOT:page('山﨑病院 03-1234-5678',[(ROOT+'recruit/','採用案内'),(ROOT+'terms/','利用規約')]),ROOT+'terms/':page('スクレイピングは禁止')})
        r=recover(F,q,now=AT);self.assertEqual(q.calls,[ROOT,ROOT+'terms/']);self.assertFalse(r['review_leads']);self.assertTrue(r['policy_or_error_stop'])
    def test_robots_failure(self):
        q=Fake({ROOT:live.Deferred('robots_unexpected_html')});r=recover(F,q,now=AT);self.assertFalse(r['review_leads']);self.assertEqual(r['reason'],'robots_unexpected_html')
    def test_no_conditions_required(self):
        q=Fake({ROOT:page('山﨑病院 03-1234-5678',[(ROOT+'recruit/','採用案内')]),ROOT+'recruit/':page('採用',units=['医師募集終了'])})
        r=recover(F,q,now=AT);self.assertTrue(any(x['priority']==3 for x in r['review_leads']));self.assertTrue(all(x['recruitment_status']=='要確認' and not x['auto_publish'] for x in r['review_leads']))
if __name__=='__main__':unittest.main()
