import unittest,copy
from muse_audit_v18 import verify_facility,verify_packet,digest

def fixture():
    f={'facility':{'facility_id':'hospital:1','name':'さくら病院','website':'https://example.com/'},'official_status':'verified_name_match','page_index':[{'page_id':'P01','url':'https://example.com/','from_url':None,'root_provenance':'master','identity':{'whole_page':{'name':True,'address':True}}},{'page_id':'P02','url':'https://example.com/recruit/','from_url':'https://example.com/','root_provenance':'master','identity':{'whole_page':{'name':True}}}], 'sources':[{'source_id':'S01','page_id':'P02','observation_date':'2026-12-09','evidence':[{'id':'E0001','text':'当院では、一般内科の医師の募集を行っております。'},{'id':'E0002','text':'常勤'},{'id':'E0003','text':'勤務地 | さくら病院'},{'id':'E0004','text':'医師募集は終了しました。'}]}]}
    j={'status':'open_wording','scope':'contextual_target','role_refs':['S01:E0001'],'status_refs':['S01:E0001'],'scope_refs':['S01:E0001'],'field_refs':['S01:E0001','S01:E0002'],'conflict_refs':[],'identity_page_ids':['P01','P02'],'specialty':'一般内科','employment':'常勤','workplace':''}
    a={'facility_id':'hospital:1','reviewed_source_ids':['S01'],'jobs':[j]}
    return f,a,j
class Audit(unittest.TestCase):
    def tier(self,f,a):return verify_facility(f,a)['jobs'][0]['tier']
    def test_contextual(self):
        f,a,j=fixture();self.assertEqual(self.tier(f,a),'contextual_target')
    def test_same_host_insufficient(self):
        f,a,j=fixture();f['page_index'][0]['identity']['whole_page']['address']=False;self.assertEqual(self.tier(f,a),'review')
    def test_broken_link(self):
        f,a,j=fixture();f['page_index'][1]['from_url']='https://example.com/notcaptured';self.assertEqual(self.tier(f,a),'review')
    def test_other_site(self):
        f,a,j=fixture();f['page_index'][1]['url']='https://other.com/recruit';self.assertEqual(self.tier(f,a),'review')
    def test_explicit(self):
        f,a,j=fixture();j.update(scope='explicit_target',scope_refs=['S01:E0003'],workplace='さくら病院');self.assertEqual(self.tier(f,a),'explicit_target')
        j['workplace']='さくら病院別館';self.assertEqual(self.tier(f,a),'review')
    def test_conflict(self):
        f,a,j=fixture();j['conflict_refs']=['S01:E0004'];self.assertEqual(self.tier(f,a),'review')
    def test_literal_field(self):
        f,a,j=fixture();j['employment']='非常勤';r=verify_facility(f,a)['jobs'][0];self.assertEqual(r['tier'],'contextual_target');self.assertEqual(r['employment'],'');self.assertIn('unsupported_employment',r['issues'])
    def test_bad_ref(self):
        f,a,j=fixture();j['status_refs']=['S01:E9999'];self.assertEqual(self.tier(f,a),'review')
    def test_missing_review(self):
        f,a,j=fixture();f['sources'].append(dict(f['sources'][0],source_id='S02'));self.assertEqual(self.tier(f,a),'review')
    def test_nonemployment(self):
        f,a,j=fixture();f['sources'][0]['evidence'][0]['text']='医師のFCネットワーク加盟募集';self.assertEqual(self.tier(f,a),'review')
    def test_historical(self):
        f,a,j=fixture();f['sources'][0]['evidence'][0]['text']='2026年6月現在、医師募集中';self.assertEqual(self.tier(f,a),'review')
    def test_wrong_packet(self):
        f,a,j=fixture();p={'schema_version':'1.8-audit','facilities':[f],'packet_digest':digest([f])};self.assertRaises(ValueError,verify_packet,p,{'packet_digest':'wrong','results':[a]})
if __name__=='__main__':unittest.main()
