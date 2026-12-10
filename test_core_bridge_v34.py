import unittest,copy
from core_bridge_v34 import candidates
from test_python_core_v33 import F,page,u,table
class Bridge(unittest.TestCase):
 def parent(self):
  h={'id':'p','text':'循環器内科常勤医師'};j={'id':'j','text':'医師募集（循環器内科）'}
  return page([u(h['text'],'heading',[h]),u(j['text'],'heading',[h,j]),u('医師を募集しています。',hs=[h,j])])
 def app(self):
  us=[table('募集職種','内科医師（常勤）'),table('応募方法','電話にて面談申し込み下さい')];us[1]['row_index']=2;return page(us)
 def test_parent(self):self.assertEqual([(x['specialty'],x['employment'],x['status']) for x in candidates(F,self.parent())],[('循環器内科','常勤','active_wording')])
 def test_mismatch(self):p=self.parent();p['units'][1]['text']='医師募集（消化器内科）';self.assertFalse(candidates(F,p))
 def test_parent_no_active(self):p=self.parent();p['units'][2]['text']='医師の募集要項';self.assertFalse(candidates(F,p))
 def test_parent_closed(self):p=self.parent();p['units'][2]['text']='募集終了';self.assertFalse(candidates(F,p))
 def test_parent_sibling(self):p=self.parent();p['units'][2]['heading_path']=[{'id':'other','text':'医師募集'}];self.assertFalse(candidates(F,p))
 def test_app(self):r=candidates(F,self.app());self.assertEqual(len(r),1);self.assertTrue(r[0]['application_instruction_review']);self.assertEqual(r[0]['status'],'requirements_only')
 def test_app_no_instruction(self):p=self.app();p['units'][1]['cells'][1]['text']='選考随時';self.assertFalse(candidates(F,p))
 def test_app_mixed_table(self):p=self.app();p['units'][1]['table_id']='T2';self.assertFalse(candidates(F,p))
 def test_app_incomplete(self):p=self.app();p['units'][1]['row_index']=3;self.assertFalse(candidates(F,p))
 def test_app_closed(self):p=self.app();p['units'][1]['text']+=' 募集終了';self.assertFalse(candidates(F,p))
 def test_app_scope(self):p=self.app();p['scope_outside_master_path']=True;r=candidates(F,p);self.assertEqual(r[0]['scope'],'workplace_review');self.assertFalse(r[0]['verified_vacancy'])
 def test_fallback(self):p=self.parent();p['fallback_mode']='legacy_body_review_only';self.assertFalse(candidates(F,p))
if __name__=='__main__':unittest.main()
