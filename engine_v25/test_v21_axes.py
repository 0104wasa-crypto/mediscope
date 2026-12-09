import unittest,copy
from v21_axes import classify,options,literal_option
import test_v20_graph
from muse_audit_v18 import verify_facility
from muse_audit_v181 import index

class AxisTests(unittest.TestCase):
    def fixture(self):
        f,o,v=test_v20_graph.GraphTests().fixture();f['sources'][0].update(url=f['page_index'][1]['url'],observation_date='2026-12-09');f['sources'][0]['evidence'].append({'id':'E0002','text':'一般内科 常勤'});f['official_status']='verified_name_match';j=v['jobs'][0];j.update(field_refs=['S01:E0002'],identity_page_ids=['P01','P02'],evidence={},workplace='',specialty='一般内科',employment='常勤')
        a={'facility_id':f['facility']['facility_id'],'reviewed_source_ids':['S01'],'jobs':[dict(status=j['status'],scope=j['scope_claim'],role_refs=j['role_refs'],status_refs=j['status_refs'],scope_refs=j['scope_refs'],field_refs=j['field_refs'],conflict_refs=[],identity_page_ids=j['identity_page_ids'],specialty='一般内科',employment='常勤',workplace='',specialty_options=[{'value':'一般内科','refs':['S01:E0002']}],employment_options=[{'value':'常勤','refs':['S01:E0002']}],option_relation='single')]}
        return f,a,v,o
    def run_fixture(self,f,a,v,o):return classify(f,a,v,o,'test')[0]
    def test_status_survives_scope_failure(self):
        f,a,v,o=self.fixture();r=self.run_fixture(f,a,v,o);self.assertEqual(r['status_grade'],'open_evidence_supported');self.assertEqual(r['scope_grade'],'observed_graph_review');self.assertEqual(r['display'],'open_evidence_scope_review');self.assertFalse(r['verified_vacancy'])
    def test_graph_does_not_promote(self):
        f,a,v,o=self.fixture();old=copy.deepcopy(v);self.run_fixture(f,a,v,o);self.assertEqual(old,v)
    def test_closure_warning(self):
        f,a,v,o=self.fixture();f['sources'][0]['evidence'][0]['text']='医師募集は終了しました。';r=self.run_fixture(f,a,v,o);self.assertEqual(r['status_grade'],'open_claim_review')
    def test_explicit_conflict(self):
        f,a,v,o=self.fixture();v['jobs'][0]['conflict_refs']=['S01:E0001'];r=self.run_fixture(f,a,v,o);self.assertIn('conflicting_evidence',r['status_issues'])
    def test_incomplete(self):
        f,a,v,o=self.fixture();v['complete']=False;r=self.run_fixture(f,a,v,o);self.assertEqual(r['status_grade'],'open_claim_review')
    def test_fallback(self):
        f,a,v,o=self.fixture();f['sources'][0]['fallback_mode']='legacy_body_review_only';r=self.run_fixture(f,a,v,o);self.assertIn('fallback_unordered',r['status_issues'])
    def test_trainee(self):
        f,a,v,o=self.fixture();f['sources'][0]['evidence'][0]['text']='研修医師を募集しています';r=self.run_fixture(f,a,v,o);self.assertIn('physician_role_not_supported',r['status_issues'])
    def test_single_pair_is_candidate_only(self):
        f,a,v,o=self.fixture();r=self.run_fixture(f,a,v,o);self.assertEqual(r['condition_grade'],'same_evidence_single_pair_candidate');self.assertFalse(r['unique_job_verified'])
    def test_no_cartesian_product(self):
        f,a,v,o=self.fixture();f['sources'][0]['evidence'][1]['text']='一般内科、外科、常勤・非常勤';j=a['jobs'][0];j['specialty_options'].append({'value':'外科','refs':['S01:E0002']});j['employment_options'].append({'value':'非常勤','refs':['S01:E0002']});j['option_relation']='explicitly_all_combinations';r=self.run_fixture(f,a,v,o);self.assertEqual(r['condition_grade'],'relation_unverified');self.assertEqual(len(r['specialty_options']),2);self.assertEqual(len(r['employment_options']),2)
    def test_no_false_full_time_substring(self):
        self.assertFalse(literal_option('常勤','非常勤医師','employment'));self.assertTrue(literal_option('常勤','常勤・非常勤医師','employment'))
    def test_unsupported_field(self):
        f,a,v,o=self.fixture();a['jobs'][0]['employment_options'][0]['value']='非常勤';r=self.run_fixture(f,a,v,o);self.assertFalse(r['employment_options']);self.assertIn('unsupported_option',r['option_issues']);self.assertEqual(r['status_grade'],'open_evidence_supported')
    def test_unreviewed_option(self):
        f,a,v,o=self.fixture();a['jobs'][0]['specialty_options'][0]['refs']=['S99:E0002'];r=self.run_fixture(f,a,v,o);self.assertFalse(r['specialty_options'])
    def test_other_facility(self):
        f,a,v,o=self.fixture();v['jobs'][0]['scope_claim']='other_facility';v['jobs'][0]['tier']='other_facility';r=self.run_fixture(f,a,v,o);self.assertEqual(r['display'],'other_facility')
    def test_historical(self):
        f,a,v,o=self.fixture();f['sources'][0]['evidence'][0]['text']='2026年6月現在、医師募集中';r=self.run_fixture(f,a,v,o);self.assertIn('historical_warning',r['status_issues'])
    def test_invalid_evidence(self):
        f,a,v,o=self.fixture();v['jobs'][0]={'tier':'review','issues':['invalid_job_evidence']};r=self.run_fixture(f,a,v,o);self.assertEqual(r['status_grade'],'unknown');self.assertFalse(r['specialty_options'])
if __name__=='__main__':unittest.main()
