import unittest,json,tempfile
from pathlib import Path
from frontier_review_v44 import contextual,eligible,paths,source_doctor
from frontier_followup_v44 import fresh_edges
ROOT='https://fixture.example/'
DOCTOR=ROOT+'recruitment_information_doctor/'
class Test(unittest.TestCase):
    def test_blank_specialty_in_doctor_context(self):
        self.assertTrue(contextual(ROOT+'recruitment_nephrology/','',DOCTOR,True))
        self.assertFalse(contextual(ROOT+'recruitment_nephrology/','',DOCTOR,False))
    def test_detail_with_welfare(self):
        self.assertTrue(contextual(ROOT+'recruitment/doctor2.html','福利厚生・求人要項を見る',DOCTOR,True))
    def test_other_roles_and_forms(self):
        for u,l in [(ROOT+'recruit/nurse/','看護師募集要項'),(ROOT+'script/mailform/recruit/','募集要項'),(ROOT+'recruit/apply/','応募する'),(ROOT+'docs/a.pdf','応募用紙')]:
            self.assertFalse(contextual(u,l,DOCTOR,True))
    def test_general_context_not_enough(self):
        self.assertFalse(contextual(ROOT+'about/','詳細',DOCTOR,True))
        self.assertFalse(contextual(ROOT+'archives/4926','sitemap loc',DOCTOR,True))
    def test_archived_body_required(self):
        row={'priority':'3','review_url':DOCTOR,'proofs':json.dumps([{'priority':3,'source_url':DOCTOR,'source_kind':'archived_body'}])}
        self.assertTrue(source_doctor(row));row['role_review']='other_role_body_secondary';self.assertFalse(source_doctor(row))
        row['role_review']='unchanged';row['proofs']=json.dumps([{'priority':2,'source_kind':'archived_anchor','source_url':ROOT}]);self.assertFalse(source_doctor(row))
    def test_path_must_be_observed(self):
        r={'facility':{'website':ROOT},'pages':[{'url':ROOT,'stage':'root','observed_links':[{'url':DOCTOR,'from_url':ROOT,'link_label':'医師採用'}]},{'url':DOCTOR,'stage':'discovery','observed_links':[]},{'url':ROOT+'unlinked/','stage':'discovery','observed_links':[]}]}
        self.assertEqual(paths(r),{ROOT:[ROOT],DOCTOR:[ROOT,DOCTOR]})
    def test_fresh_link_only(self):
        h='<a href="/recruitment/doctor2.html">求人要項</a><a href="/script/mailform/recruit/">応募</a>'
        self.assertEqual(list(fresh_edges(DOCTOR,h)),[(ROOT+'recruitment/doctor2.html','求人要項')])
    def test_base_tag(self):
        self.assertFalse(list(fresh_edges(ROOT,'<base href="https://other.example/"><a href="recruit/">採用</a>')))
    def test_query_secret(self):
        self.assertFalse(eligible(ROOT+'recruit/?token=abc','求人要項'))
if __name__=='__main__':unittest.main()
