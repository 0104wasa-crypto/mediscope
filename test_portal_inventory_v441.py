import unittest
from portal_inventory_v441 import ROOTS,tasks,candidate,literal_members
from frontier_review_v44 import contextual,eligible,source_doctor
class PortalTests(unittest.TestCase):
    def roster(self):
        return [dict(organization_id=g,portal_url=u,facility_id=g+':1',member_name='架空総合病院',authorized_for_fetch='False',verified_vacancy='False') for g,u in ROOTS.items()]
    def test_exact_roots(self):
        p=tasks(self.roster(),{});self.assertEqual(len(p),6);self.assertTrue(all(x['authorized_for_fetch'] is False for x in p))
        self.assertFalse(any('tokushukai' in x['root'] for x in p))
    def test_prior_group_stop(self):
        p=tasks(self.roster(),{'tmg:1':{'result':{'reason':'robots_check:robots_unavailable'}}})
        self.assertEqual(p[0]['status'],'prior_group_policy_stop_no_retry')
    def test_literal_member(self):
        self.assertEqual(len(literal_members('架空総合病院 医師募集',self.roster()[:1])),1)
        self.assertFalse(literal_members('近隣病院 医師募集',self.roster()[:1]))
    def test_nonphysician_links(self):
        r='https://example.org/recruit/doctor/'
        for p,l in [('welfare/','医療マネジメント職の募集要項'),('nurse/','看護職員募集要項'),('privacy-policy/','個人情報保護方針'),('apply.pdf','受験申込書')]:
            self.assertFalse(eligible(r+p,l));self.assertFalse(candidate(r,r+p,l,True))
    def test_opaque_detail_not_promoted(self):
        self.assertFalse(contextual('https://example.org/recruitment-1307/','募集要項','https://example.org/recruit/doctor/',True))
    def test_explicit_doctor_detail(self):
        self.assertTrue(contextual('https://example.org/recruit/doctor2.html','福利厚生・求人要項','https://example.org/recruit/doctor.html',True))
if __name__=='__main__':unittest.main()
