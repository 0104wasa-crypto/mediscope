import unittest,json
from triage_v393 import review_tier,only_other

def row(*quotes,p=1):return {'priority':str(p),'proofs':json.dumps([{'quote':q} for q in quotes])}
class Test(unittest.TestCase):
    def test_explicit_other(self):self.assertEqual(review_tier(row('看護職員募集','受付事務採用')),'other_role_secondary')
    def test_generic_retained(self):self.assertEqual(review_tier(row('看護職員募集','採用情報')),'general_review')
    def test_mixed_retained(self):self.assertEqual(review_tier(row('医師・看護師募集')),'general_review')
    def test_blank_retained(self):self.assertEqual(review_tier(row('看護師募集','')),'general_review')
    def test_high_retained(self):self.assertEqual(review_tier(row('看護師募集',p=2)),'doctor_priority')
    def test_not_recruiting(self):self.assertFalse(only_other('看護師紹介'))
    def test_dental_only(self):self.assertTrue(only_other('歯科医師募集'));self.assertFalse(only_other('歯科医師・医師募集'))
    def test_recovery_proof(self):self.assertEqual(review_tier({'priority':'1','proofs':json.dumps([{'evidence_quote':'受付事務・ナース募集'}])}),'other_role_secondary')
    def test_no_proofs(self):self.assertEqual(review_tier(row()),'general_review')
if __name__=='__main__':unittest.main()
