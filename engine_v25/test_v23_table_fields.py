import unittest,copy
from v23_table_fields import table_group

def fixture():
    rows=[]
    for i,(label,value) in enumerate([('職種','医師'),('雇用形態','常勤・非常勤'),('勤務地','渋谷・横浜')],1):
        rows.append({'id':f'E{i:04d}','text':label+' | '+value,'unit_kind':'table_row','source_index':i-1,'structure':{'page_url':'https://example.org/recruit','checked_at':'2026-12-09T00:00:00Z','table_id':'T0001','heading_path':[{'id':'H0001'}],'structure_integrity':True,'row_index':i,'cells':[{'text':x,'rowspan':1,'colspan':1} for x in [label,value]]}})
    f={'sources':[{'source_id':'S01','fallback_mode':'none','source_order_verified':True,'evidence':rows}]};j={'role_refs':['S01:E0001'],'field_refs':['S01:E0002'],'scope_refs':['S01:E0003']}
    return f,j,rows
class Tests(unittest.TestCase):
    def test_group(self):
        f,j,r=fixture();x=table_group(f,j);self.assertEqual(x['row_count'],3);self.assertFalse(x['pairing_or_assignment_verified']);self.assertFalse(x['auto_publish'])
    def test_cross_table(self):
        f,j,r=fixture();r[2]['structure']['table_id']='T0002';self.assertIsNone(table_group(f,j))
    def test_cross_date(self):
        f,j,r=fixture();r[2]['structure']['checked_at']='2026-12-08T00:00:00Z';self.assertIsNone(table_group(f,j))
    def test_cross_page(self):
        f,j,r=fixture();r[2]['structure']['page_url']='https://example.org/b';self.assertIsNone(table_group(f,j))
    def test_fallback(self):
        f,j,r=fixture();f['sources'][0]['fallback_mode']='legacy_body_review_only';self.assertIsNone(table_group(f,j))
    def test_wrong_role(self):
        f,j,r=fixture();r[0]['structure']['cells'][1]['text']='看護師';self.assertIsNone(table_group(f,j))
    def test_invalid_structure(self):
        f,j,r=fixture();r[1]['structure']['structure_integrity']=False;self.assertIsNone(table_group(f,j))
    def test_rowspan(self):
        f,j,r=fixture();r[1]['structure']['cells'][0]['rowspan']=2;self.assertIsNone(table_group(f,j))
    def test_duplicate_role(self):
        f,j,r=fixture();x=copy.deepcopy(r[0]);x['id']='E0004';x['source_index']=3;x['structure']['row_index']=4;r.append(x);self.assertIsNone(table_group(f,j))
    def test_heading_change(self):
        f,j,r=fixture();r[2]['structure']['heading_path']=[{'id':'H0002'}];self.assertIsNone(table_group(f,j))
    def test_missing_row(self):
        f,j,r=fixture();r[2]['structure']['row_index']=4;self.assertIsNone(table_group(f,j))
if __name__=='__main__':unittest.main()
