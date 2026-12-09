import unittest
from table_conditions_v292 import certificates,observation_certificates
H=[{'id':'H1','text':'採用情報'},{'id':'H2','text':'常勤医師'},{'id':'H3','text':'募集要項'}]
def row(i,a,b):return dict(kind='table_row',text=a+' | '+b,table_id='T1',row_index=i,structure_integrity=True,heading_path=H,cells=[dict(text=x,rowspan=1,colspan=1,link_only=False) for x in (a,b)])
def page():return dict(url='https://example.org/recruit/dr/',checked_at='2026-12-09',fallback_mode='none',structure_integrity=True,truncated=False,unit_count=2,units=[row(1,'雇用形態','常勤（契約職員）'),row(2,'職種','・消化器内科医師(肝胆膵専門医) ・総合診療科医師')])
class TestPairs(unittest.TestCase):
 def test_list(self):
  p=certificates(page()); self.assertEqual(len(p),2);self.assertTrue(all(x['employment_class']=='常勤' and not x['open_status_verified'] and not x['workplace_verified'] for x in p))
 def test_missing_rows(self):
  p=page();p['unit_count']=3;self.assertFalse(certificates(p))
 def test_fallback(self):
  p=page();p['fallback_mode']='fallback';self.assertFalse(certificates(p))
 def test_different_table(self):
  p=page();p['units'][1]['table_id']='T2';self.assertFalse(certificates(p))
 def test_different_heading(self):
  p=page();p['units'][1]['heading_path']=H[:2];self.assertFalse(certificates(p))
 def test_ambiguous_employment(self):
  p=page();p['units'][0]=row(1,'雇用形態','常勤／非常勤');self.assertFalse(certificates(p))
 def test_nonphysician(self):
  p=page();p['units'][1]=row(2,'職種','・消化器内科医師 ・研修医');self.assertFalse(certificates(p))
 def test_overview(self):
  p=page();p['units'][1]=row(2,'診療科目','消化器内科医師');self.assertFalse(certificates(p))
 def test_span(self):
  p=page();p['units'][1]['cells'][1]['rowspan']=2;self.assertFalse(certificates(p))
 def test_duplicate(self):
  p=page();p['units'].append(row(3,'雇用形態','常勤'));p['unit_count']=3;self.assertFalse(certificates(p))
 def test_link_only(self):
  p=page();p['units'][1]['cells'][1]['link_only']=True;self.assertFalse(certificates(p))
 def test_closed(self):
  p=page();p['units'].append(row(3,'備考','募集終了'));p['unit_count']=3;self.assertFalse(certificates(p))
 def test_no_heading(self):
  p=page();p['units'][0]['heading_path']=[];p['units'][1]['heading_path']=[];self.assertFalse(certificates(p))
 def test_conflicting_heading(self):
  p=page();p['units'][0]=row(1,'雇用形態','非常勤');self.assertFalse(certificates(p))
 def test_facility_attachment(self):
  p=observation_certificates([{'facility':{'facility_id':'test','name':'test'},'pages':[page()]}])
  self.assertEqual([r['facility_id'] for r in p],['test','test'])
if __name__=='__main__':unittest.main()
