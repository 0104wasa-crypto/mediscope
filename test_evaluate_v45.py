import unittest
from evaluate_v45 import evaluate
def fixture():
    f=[dict(facility_id=str(i),name='test',address='test',website=f'https://site{i}.example.org/',prefecture='東京都',facility_type='clinic') for i in range(3)]
    r=[dict(facility_id=str(i),reference_status=s,scope_notes='checked',reviewed_at='2026-12-12') for i,s in enumerate(('page_found','page_found','unknown'))]
    pages=[dict(facility_id=str(i),reference_url=f'https://site{i}.example.org/doctor',page_type='doctor_page',evidence_quote='医師募集',workplace_evidence='facility',reviewed_at='2026-12-12') for i in (0,1)]
    def candidate(i,path,tier='general_review',scope='facility_site_review'):
        return dict(facility_id=str(i),review_url=f'https://site{i}.example.org/{path}',review_tier=tier,scope=scope,captured_document='True',verified_vacancy='False',auto_publish='False')
    p=[candidate(0,'doctor','doctor_body'),candidate(0,'recruit'),candidate(1,'doctor','manual_external','external_manual'),candidate(2,'recruit')]
    return f,f,p,r,pages
class Test(unittest.TestCase):
    def test_recall_and_unknown(self):
        s,f,q,m=evaluate(*fixture(),expected=3)
        a=s['metrics']['autonomous_all_review'];self.assertEqual(a['facility_recall'],.5);self.assertEqual(a['reference_unknown_facilities'],1)
        self.assertEqual(a['confirmed_relevant'],1);self.assertEqual(a['unadjudicated'],2);self.assertIsNone(a['candidate_precision_complete'])
        self.assertEqual(s['metrics']['including_external_manual']['facility_recall'],1)
        self.assertEqual(len(m),1);self.assertEqual(m[0]['miss_reason'],'external_manual_only')
    def test_precision_after_adjudication(self):
        f,pf,p,r,pg=fixture()
        q=[dict(facility_id=str(i),review_url=f'https://site{i}.example.org/recruit',candidate_status='irrelevant',notes='other role only',reviewed_at='2026-12-12') for i in (0,2)]
        s,*_=evaluate(f,pf,p,r,pg,q,expected=3);self.assertAlmostEqual(s['metrics']['autonomous_all_review']['candidate_precision_complete'],1/3,places=5)
    def test_missing_reference_rejected(self):
        f,pf,p,r,pg=fixture()
        with self.assertRaises(ValueError):evaluate(f,pf,p,r[:-1],pg,expected=3)
    def test_missing_proof_rejected(self):
        f,pf,p,r,pg=fixture();pg[0]['workplace_evidence']=''
        with self.assertRaises(ValueError):evaluate(f,pf,p,r,pg,expected=3)
    def test_query_not_merged(self):
        f,pf,p,r,pg=fixture();p[0]['review_url']+='?id=2'
        s,*_=evaluate(f,pf,p,r,pg,expected=3);self.assertEqual(s['metrics']['autonomous_all_review']['facility_recall'],0)
if __name__=='__main__':unittest.main()
