import unittest,copy
from table_application_v37 import candidates,role_pair
F={'facility_id':'hospital:x','name':'架空病院','website':'https://example.org/'}
def make_row(i,k,v):return {'kind':'table_row','text':k+' | '+v,'cells':[dict(text=k,rowspan=1,colspan=1,link_only=False),dict(text=v,rowspan=1,colspan=1,link_only=False)],'heading_path':[],'table_id':'T1','row_index':i,'structure_integrity':True}
def fixture(t='内科医師（常勤） ※グループでの応募も可能'):
    u=[make_row(1,'募集職種',t),make_row(2,'応募方法','電話または応募フォームにて面談申し込み下さい')]
    return dict(url='https://example.org/recruit/doctor',checked_at='2026-12-10',units=u,unit_count=len(u),structure_integrity=True,truncated=False,fallback_mode='none',scope_outside_master_path=False,identity={'body':{'name':True,'phone':True}})
class Test(unittest.TestCase):
    def test_note(self):self.assertEqual(role_pair('内科医師（常勤） ※グループでの応募も可能'),('内科','常勤'))
    def test_qualification(self):self.assertEqual(role_pair('麻酔科医師（常勤） 【応募資格】指導医かつ心臓血管外科の手術対応の可能な方'),('麻酔科','常勤'))
    def test_plain(self):self.assertEqual(role_pair('内科医師（非常勤）'),('内科','非常勤'))
    def test_alternatives(self):self.assertIsNone(role_pair('内科医師（常勤） 【応募資格】非常勤医師'))
    def test_other_role(self):self.assertIsNone(role_pair('内科医師（常勤） 【応募資格】看護師'))
    def test_unknown_note(self):self.assertIsNone(role_pair('内科医師（常勤） その他外科医師'))
    def test_location_note(self):self.assertIsNone(role_pair('内科医師（常勤） 【応募資格】他院で勤務'))
    def test_review_only(self):r=candidates(F,fixture())[0];self.assertEqual(r['status'],'requirements_only');self.assertFalse(r['verified_vacancy']);self.assertFalse(r['auto_publish']);self.assertFalse(r['actual_workplace_verified'])
    def test_closed(self):p=fixture();p['units'][1]['text']+=' 募集終了';self.assertFalse(candidates(F,p))
    def test_gap(self):p=fixture();p['units'][1]['row_index']=3;self.assertFalse(candidates(F,p))
    def test_cross_table(self):p=fixture();p['units'][1]['table_id']='T2';self.assertFalse(candidates(F,p))
    def test_cross_heading(self):p=fixture();p['units'][1]['heading_path']=[dict(id='other',text='別')];self.assertFalse(candidates(F,p))
    def test_no_invite(self):p=fixture();p['units'][1]=make_row(2,'応募方法','選考随時');self.assertFalse(candidates(F,p))
    def test_identity(self):p=fixture();p['identity']={};self.assertFalse(candidates(F,p))
    def test_external(self):p=fixture();p['scope_outside_master_path']=True;self.assertFalse(candidates(F,p))
    def test_workplace_ambiguous(self):p=fixture();p['units'].append(make_row(3,'勤務地','別施設'));p['unit_count']+=1;self.assertFalse(candidates(F,p))
    def test_incomplete(self):p=fixture();p['truncated']=True;self.assertFalse(candidates(F,p))
    def test_duplicate_role(self):p=fixture();p['units'].append(make_row(3,'募集職種','外科医師（常勤）'));p['unit_count']+=1;self.assertFalse(candidates(F,p))
if __name__=='__main__':unittest.main()
