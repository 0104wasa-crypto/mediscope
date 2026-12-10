import unittest,copy
from unittest.mock import patch
from test_table_application_v37 import fixture
from search_review_v37 import *
F={'facility_id':'hospital:x','name':'架空病院','website':'https://example.org/','prefecture':'東京都','address':'東京都架空区1-2-3','facility_type':'hospital'}
def ob():
    p=fixture();p['root_provenance']='master'
    return {'facility':F,'pages':[p],'capture_status':'observed','result':{'reason':'observed_scope_only'}}
class Search(unittest.TestCase):
    def test_application_tier(self):
        o=ob();rows,partial,fs=build([o]);self.assertEqual(len(rows),1);self.assertEqual(rows[0]['review_tier'],TIERS[1]);self.assertFalse(rows[0]['verified_vacancy']);self.assertFalse(rows[0]['actual_workplace_verified']);self.assertFalse(rows[0]['auto_publish']);self.assertGreaterEqual(rows[0]['proof_count'],1)
    def test_two_urls_remain_distinct(self):
        o=ob();p=copy.deepcopy(o['pages'][0]);p['url']+='2';o['pages'].append(p)
        rows,_,_=build([o]);self.assertEqual(len(rows),2)
    def test_no_absence_claim(self):
        o=ob();o['pages']=[];o['capture_status']='not_retried';r,_,f=build([o]);self.assertFalse(r);self.assertFalse(f[0]['absence_proven'])
    def test_missing_identity(self):
        o=ob();o['pages'][0]['identity']={};r,_,_=build([o]);self.assertTrue(all(x['review_tier']==TIERS[3] for x in r))
    def test_closed(self):
        o=ob();p=o['pages'][0];p['units'][1]['text']+=' 募集終了';r,_,_=build([o]);self.assertTrue(all(x['review_tier']==TIERS[3] for x in r))
    def test_duplicate_facility_rejected(self):
        o=ob();self.assertRaises(ValueError,build,[o,o])
    def test_bad_proof(self):
        o=ob();p=o['pages'][0];r=table(F,p)[0];r['evidence'][0]['text']='改変';self.assertRaises(ValueError,html_validate,r,p,F)
    def test_wrong_metadata(self):
        o=ob();p=o['pages'][0];r=table(F,p)[0];r['facility_id']='other';self.assertRaises(ValueError,html_validate,r,p,F)
    def test_publish_rejected(self):
        o=ob();p=o['pages'][0];r=table(F,p)[0];r['auto_publish']=True;self.assertRaises(ValueError,html_validate,r,p,F)
    def test_conflicting_record(self):
        o=ob();p=o['pages'][0];r=table(F,p)[0];r['status']='conflicting_or_dated_review'
        with patch('search_review_v37.predict',return_value=([],[r])):
            rows,_,_=build([o]);self.assertEqual(rows[0]['review_tier'],TIERS[3])
    def test_wrong_pdf_literal(self):
        f=F;d={'url':'https://example.org/a.pdf','checked_at':'now','pdf_sha256':'x','pages':[{'page':1,'lines':['原文']}]};r=dict(f,**{k:d[k] for k in ('url','checked_at','pdf_sha256')},employment='常勤',page=1,evidence=[{'line_index':0,'quote':'偽'}],auto_publish=False,verified_vacancy=False);self.assertRaises(ValueError,pdf_validate,r,d,f)
    def test_csv_formula_escape(self):self.assertEqual(safe_cell('=1+1'),"'=1+1")
if __name__=='__main__':unittest.main()
