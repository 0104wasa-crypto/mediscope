import copy,json,unittest,zipfile,os
from pathlib import Path
import muse_audit_v183 as m
ROOT=Path(os.environ.get('MEDISCOPE_TEST_DATA',str(Path(__file__).resolve().parent.parent)))
class ReplayTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
    required=('Mediscope_v182_Muse_audit.zip','Mediscope v182 監査結果ZIP.zip','v182-discovery-report.zip')
    if any(not (ROOT/name).is_file() for name in required):
        if os.environ.get('MEDISCOPE_TEST_DATA'):raise FileNotFoundError('explicit replay fixture directory incomplete')
        raise unittest.SkipTest('historical capture archives not shipped in repository; replayed locally')
    with zipfile.ZipFile(ROOT/'Mediscope_v182_Muse_audit.zip') as z,zipfile.ZipFile(ROOT/'Mediscope v182 監査結果ZIP.zip') as a,zipfile.ZipFile(ROOT/'v182-discovery-report.zip') as c:
        obs={o['facility']['facility_id']:o for o in map(json.loads,c.read('observations.jsonl').splitlines())};cls.cases={}
        for n in ('01','02','04'):
            p=json.loads(z.read(f'audit_{n}.json'));r=json.loads(a.read(f'audit_results_{n}.json'))
            for f,x in zip(p['facilities'],r['results']):cls.cases[f['facility']['facility_id']]=(f,x,obs[f['facility']['facility_id']])
 def case(self,kind):return copy.deepcopy(self.cases[kind])
 def result(self,f,a,o):return m.improve183(f,a,o)['jobs'][0]
 def test_aoi(self):self.assertEqual(self.result(*self.case('hospital:1411422852100'))['tier'],'contextual_target')
 def test_option(self):self.assertEqual(self.result(*self.case('clinic:1421423289800'))['tier'],'explicit_option')
 def test_wrong_address(self):
    f,a,o=self.case('clinic:1421423289800'); f['facility']['address']+='9';o['facility']['address']=f['facility']['address'];self.assertEqual(self.result(f,a,o)['tier'],'review')
 def test_missing_group_edge(self):
    f,a,o=self.case('clinic:1421423289800');o['pages'][0]['observed_links']=[];self.assertEqual(self.result(f,a,o)['tier'],'review')
 def test_wrong_employment(self):
    f,a,o=self.case('clinic:1421423289800');a['jobs'][0]['employment']='非常勤';self.assertEqual(self.result(f,a,o)['tier'],'review')
 def test_closure(self):
    f,a,o=self.case('hospital:1411422852100');f['sources'][0]['evidence'][0]['text']='閉院中';self.assertEqual(self.result(f,a,o)['tier'],'not_open')
 def test_unreviewed(self):
    f,a,o=self.case('hospital:1411422852100');a['reviewed_source_ids'].pop();self.assertNotEqual(self.result(f,a,o)['tier'],'contextual_target')
 def test_application_only_other_role(self):
    f,a,o=self.case('hospital:1411422852100');a['jobs'][0]['scope_refs']=['S02:E0031'];self.assertEqual(self.result(f,a,o)['tier'],'not_open')
 def test_no_identity(self):self.assertEqual(self.result(*self.case('clinic:1322139200039'))['tier'],'review')
 def test_group_unknown(self):self.assertEqual(self.result(*self.case('clinic:1421427336500'))['tier'],'review')
 def test_conflict(self):
    f,a,o=self.case('hospital:1411422852100');a['jobs'][0]['conflict_refs']=['S02:E0021'];self.assertEqual(self.result(f,a,o)['tier'],'not_open')
 def test_no_explicit_acceptance(self):
    f,a,o=self.case('hospital:1411422852100');s=f['sources'][1];s['evidence'][20]['text']=s['evidence'][20]['text'].replace('ご応募も可能です','お問い合わせください');self.assertEqual(self.result(f,a,o)['tier'],'not_open')
 def test_mixed_dates(self):
    f,a,o=self.case('clinic:1421423289800');next(s for s in f['sources'] if s['source_id']=='S06')['observation_date']='2026-12-08';self.assertEqual(self.result(f,a,o)['tier'],'review')
