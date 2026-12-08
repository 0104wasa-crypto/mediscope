import unittest, copy
from muse_scope_v161 import classify,addr

def fixture(lines,name='さくら病院',address='東京都中央区銀座4丁目8-1 ビル3階',url='https://example.org/recruit/doctor'):
    return {'facility_name':name,'facility_address':address,'master_website':'https://example.org/','url':url,'source_order_verified':True,'scope_context':{'root_provenance':'master','identity':{'whole_page':{'name':True,'address':True}}},'evidence':[{'id':f'E{i+1:04d}','text':v,'source_index':i,'unit_kind':'text'} for i,v in enumerate(lines)]}
def job(b,roles,status,work=(),state='open_wording',issues=(),specialty=None,workplace=None,attribution='unknown'):
    ref=lambda ids:[{'index':i,'quote':b['evidence'][i]['text']} for i in ids]
    return {'role_evidence':ref(roles),'status_evidence':ref(status),'workplace_evidence':ref(work),'field_evidence':[],'status':state,'issues':list(issues),'specialty':specialty,'workplace':workplace,'attribution':attribution}
class ScopeTests(unittest.TestCase):
    def test_full_address(self):
        b=fixture(['医師を募集しております','勤務地 | 東京都中央区銀座4-8-1 ビル3F']);j=job(b,[0],[0],[1]);self.assertEqual(classify(b,j)['tier'],'direct_workplace_address')
        for line in ('勤務地 | 東京都中央区銀座4-8-10 ビル3F','勤務地 | 東京都中央区銀座4-8-1 ビル4F','応募先 | 東京都中央区銀座4-8-1 ビル3F'):
            b['evidence'][1]['text']=line;self.assertEqual(classify(b,job(b,[0],[0],[1]))['tier'],'unresolved')
    def test_named_subject(self):
        b=fixture(['さくら病院では','医師、看護師を','募集しております。','ご応募お待ちしております。']);self.assertEqual(classify(b,job(b,[1],[0,1,2,3],[0]))['tier'],'named_recruiter')
        b['evidence'][1]['source_index']=9;self.assertEqual(classify(b,job(b,[1],[0,1,2,3],[0]))['tier'],'unresolved')
    def test_group_option_and_closure(self):
        b=fixture(['医師募集','グループのクリニック（さくらクリニック・はなクリニック）で勤務できる皮膚科専門医を募集をしております。'],name='さくらクリニック');j=job(b,[0,1],[1],[1],state='unknown',issues=['open_wording_not_supported']);self.assertEqual(classify(b,j)['tier'],'explicit_group_option')
        b['evidence'][1]['text']='グループのクリニック（さくらクリニック・はなクリニック）で勤務できる皮膚科専門医の募集は終了しました。';self.assertEqual(classify(b,job(b,[0,1],[1],[1],state='unknown',issues=['open_wording_not_supported']))['tier'],'not_open')
    def test_named_department(self):
        b=fixture(['さくら病院の循環器内科では、診療体制を強化しています。','現在、当科では常勤医師を募集しています。']);self.assertEqual(classify(b,job(b,[1],[1],[0],specialty='循環器内科'))['tier'],'named_department');self.assertEqual(classify(b,job(b,[1],[1],[0],specialty='消化器内科'))['tier'],'unresolved')
    def test_shared_domain_not_enough(self):
        b=fixture(['騎西病院では','当院では常勤医師を募集しています。'],name='さきたまクリニック');b['scope_context']['identity']['whole_page']['address']=False;self.assertEqual(classify(b,job(b,[1],[1]))['tier'],'unresolved')
        self.assertEqual(classify(b,job(b,[1],[1],attribution='other_facility'))['tier'],'other_facility')
    def test_page_not_direct(self):
        b=fixture(['当院では常勤医師を募集しています。']);self.assertEqual(classify(b,job(b,[0],[0]))['tier'],'page_identity_review');b['url']='https://other.org/recruit';self.assertEqual(classify(b,job(b,[0],[0]))['tier'],'unresolved')
    def test_old_or_invalid_reference(self):
        b=fixture(['2025年6月現在、医師の募集をしております']);j=job(b,[0],[0],state='unknown',issues=['open_wording_not_supported']);self.assertEqual(classify(b,j)['tier'],'not_open');j['status_evidence'][0]['quote']='違う原文';self.assertRaises(ValueError,classify,b,j)
    def test_conflicting_workplace(self):
        b=fixture(['さくら病院では医師を募集しております。','勤務地 | はな病院']);self.assertEqual(classify(b,job(b,[0],[0],[1]))['tier'],'unresolved')
    def test_group_rows_cannot_borrow_specialty(self):
        b=fixture(['麻酔科医を募集しています。','さくら病院、はな病院勤務','募集科目 | 麻酔科','勤務地 | さくら病院 はな病院']);self.assertEqual(classify(b,job(b,[0],[0],[1,3],specialty='麻酔科'))['tier'],'explicit_group_option');self.assertEqual(classify(b,job(b,[0],[0],[1,3],specialty='内科'))['tier'],'unresolved')
if __name__=='__main__':unittest.main()
