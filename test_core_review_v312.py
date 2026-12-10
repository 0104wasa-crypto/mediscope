import unittest
from core_review_v312 import parenthetical,heading_pair
class Pairs(unittest.TestCase):
 def test_count(self):self.assertTrue(parenthetical('現在、消化器内科医師（常勤、若干名）の募集をしております。','消化器内科','常勤'))
 def test_numeric(self):self.assertTrue(parenthetical('内科医師（非常勤、2名）を募集します','内科','非常勤'))
 def test_no_count(self):self.assertTrue(parenthetical('内科医師（常勤）を募集します','内科','常勤'))
 def test_both(self):self.assertFalse(parenthetical('内科医師（常勤、非常勤）を募集します','内科','常勤'))
 def test_closed(self):self.assertFalse(parenthetical('内科医師（常勤）募集終了','内科','常勤'))
 def test_training(self):self.assertFalse(parenthetical('内科医師（常勤）を募集します。専攻医のみ','内科','常勤'))
 def test_wrong_role(self):self.assertFalse(parenthetical('内科医師（常勤）を募集します','外科','常勤'))
 def test_nonphysician(self):self.assertFalse(parenthetical('内科看護師（常勤）を募集します','内科','常勤'))
 def test_requirements(self):self.assertFalse(parenthetical('内科医師（常勤、若干名）','内科','常勤'))
 def test_unknown_suffix(self):self.assertFalse(parenthetical('内科医師（常勤、非常勤相談可）を募集します','内科','常勤'))
 def test_other_count(self):self.assertFalse(parenthetical('内科医師（常勤、条件応相談）を募集します','内科','常勤'))
 def test_zero_count(self):self.assertFalse(parenthetical('内科医師（常勤、0名）を募集します','内科','常勤'))
def fixture():
 h=[{'id':'1','text':'【外科センター】常勤医師募集'},{'id':'2','text':'募集対象'},{'id':'3','text':'対象職種'}]
 p={'units':[{'kind':'heading','text':v['text'],'heading_path':h[:i+1]} for i,v in enumerate(h)]+[{'kind':'text','text':v,'heading_path':h} for v in ('外科医','形成外科医')]};return p,{'1':0,'2':1,'3':2}
class Heading(unittest.TestCase):
 def test_explicit(self):p,h=fixture();self.assertEqual(heading_pair(p,3,'外科医',h),('常勤',0,2))
 def test_both_items(self):p,h=fixture();self.assertEqual(heading_pair(p,4,'形成外科医',h),('常勤',0,2))
 def test_no_ancestor(self):p,h=fixture();self.assertIsNone(heading_pair(p,3,'外科医',{'3':2}))
 def test_bare_banner(self):p,h=fixture();p['units'][3]['heading_path'][0]['text']='専門医・常勤医';self.assertIsNone(heading_pair(p,3,'外科医',h))
 def test_training_list(self):p,h=fixture();p['units'][4]['text']='専攻医';self.assertIsNone(heading_pair(p,3,'外科医',h))
 def test_mixed_list(self):p,h=fixture();p['units'][4]['text']='非常勤医師';self.assertIsNone(heading_pair(p,3,'外科医',h))
 def test_duplicate(self):p,h=fixture();p['units'][4]['text']='外科医';self.assertIsNone(heading_pair(p,3,'外科医',h))
 def test_closure(self):p,h=fixture();p['units'][4]['text']='募集終了';self.assertIsNone(heading_pair(p,3,'外科医',h))
 def test_wrong_specialty(self):p,h=fixture();self.assertIsNone(heading_pair(p,3,'内科医',h))
 def test_nonjob_heading(self):p,h=fixture();p['units'][3]['heading_path'][2]['text']='診療科紹介';self.assertIsNone(heading_pair(p,3,'外科医',h))
if __name__=='__main__':unittest.main()
