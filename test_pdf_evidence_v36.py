import unittest,copy
from pdf_evidence_v36 import review_pdf
from pdf_review_v34 import review_document
F={'facility_id':'synthetic','name':'医療法人社団架空会 架空総合病院','website':'https://example.org/','address':'東京都架空市架空1-2-3'}
E={'url':'https://example.org/job.pdf','from_url':'https://example.org/recruit/','link_label':'小児科常勤PDF','pdf_triage':'eligible','priority':90,'source_checked_at':'2026-12-10'}
P={'url':E['from_url'],'checked_at':E['source_checked_at'],'pdf_links':[{k:v for k,v in E.items() if k!='source_checked_at'}]}
def fixture(lines=None):
 if lines is None:lines=['小児科 常勤医師 募集要項（急募）','募集職種：小児科医師','勤務地：架空総合病院','お問い合わせ先：医療法人社団架空会 架空総合病院','住所：東京都架空市架空1-2-3']
 d=review_document(F,E,'2026-12-10',b'%PDF-synthetic',[{'page':1,'lines':lines}]);o={'facility':F,'pages':[P]};return o,d
class Proof(unittest.TestCase):
 def test_target(self):r=review_pdf(*fixture());self.assertEqual(len(r),1);self.assertEqual(r[0]['scope'],'explicit_workplace_contact_review');self.assertEqual(r[0]['status'],'pdf_active_wording_review');self.assertFalse(r[0]['auto_publish'])
 def test_contact_only(self):o,d=fixture();d['pages'][0]['lines'][2]='';r=review_pdf(o,d);self.assertEqual(r[0]['scope'],'contact_identity_review')
 def test_other_workplace(self):o,d=fixture();d['pages'][0]['lines'][2]='勤務地：別の病院';self.assertFalse(review_pdf(o,d))
 def test_multiple_workplaces(self):o,d=fixture();d['pages'][0]['lines'].append('勤務地：別の病院');self.assertFalse(review_pdf(o,d))
 def test_no_address(self):o,d=fixture();d['pages'][0]['lines'][4]='住所：他県1-2-3';self.assertEqual(review_pdf(o,d)[0]['scope'],'workplace_review')
 def test_application_not_active(self):o,d=fixture(['小児科 常勤医師 募集要項','募集職種：小児科医師','勤務地：架空総合病院','お問い合わせ先：架空総合病院','住所：東京都架空市架空1-2-3','応募方法：履歴書をお送りください。']);r=review_pdf(o,d);self.assertEqual(r[0]['status'],'pdf_application_instruction_review')
 def test_closure(self):o,d=fixture();d['pages'][0]['lines'].append('募集終了');self.assertFalse(review_pdf(o,d))
 def test_historical(self):o,d=fixture();d['pages'][0]['lines'].append('2024年4月現在');self.assertFalse(review_pdf(o,d))
 def test_mixed_employment(self):o,d=fixture();d['pages'][0]['lines'].append('非常勤医師');self.assertFalse(review_pdf(o,d))
 def test_mixed_role(self):o,d=fixture();d['pages'][0]['lines'].append('看護師募集');self.assertFalse(review_pdf(o,d))
 def test_contact_branch(self):o,d=fixture();d['pages'][0]['lines'][3]='お問い合わせ先：架空総合病院分院';self.assertEqual(review_pdf(o,d)[0]['scope'],'workplace_review')
 def test_wrong_street_number(self):o,d=fixture();d['pages'][0]['lines'][4]='住所：東京都架空市架空1-2-30';self.assertEqual(review_pdf(o,d)[0]['scope'],'workplace_review')
 def test_bad_edge(self):o,d=fixture();o['pages']=[];self.assertRaises(ValueError,review_pdf,o,d)
 def test_evidence_literal(self):o,d=fixture();r=review_pdf(o,d)[0];self.assertTrue(all(e['quote']==d['pages'][0]['lines'][e['line_index']] for e in r['evidence']))
if __name__=='__main__':unittest.main()
