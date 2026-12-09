import copy, unittest
from muse_audit_v181 import improve, anchored_alias, chain, literal_location, FUTURE, address

def make_page(pid,url,parent=None,label='',full='公立さくら病院',strong=True):
    return {'page_id':pid,'url':url,'from_url':parent,'link_label':label,'root_provenance':'master','identity':{'whole_page':{'name':True,'phone':strong,'address':strong}},'identity_context':[full]}
def make_source(sid,pid,lines):
    return {'source_id':sid,'page_id':pid,'observation_date':'2026-12-09','evidence':[{'id':f'E{i+1:04d}','source_index':i,'text':t,'unit_kind':'text'} for i,t in enumerate(lines)]}
def fixture(lines=None):
    root='https://example.com/';url=root+'recruit';f={'facility':{'facility_id':'hospital:1','name':'公立さくら病院','address':'東京都千代田区丸の内1丁目2番地3','website':root},'official_status':'verified_name_match','page_index':[make_page('P01',root),make_page('P02',url,root,'医師採用')],'sources':[make_source('S01','P02',lines or ['さくら病院ではスタッフを募集しております。','現在は下記の職種を募集中です。','内科医師','応募期間 | 随時募集しております'])]}
    j={'status':'open_wording','scope':'explicit_target','workplace':'さくら病院','specialty':'内科','employment':'','role_refs':['S01:E0003'],'status_refs':['S01:E0002','S01:E0004'],'scope_refs':['S01:E0001'],'field_refs':['S01:E0003'],'conflict_refs':[],'identity_page_ids':['P01','P02']};a={'facility_id':'hospital:1','reviewed_source_ids':['S01'],'jobs':[j]};return f,a,j

def split_fixture():
    f,a,j=fixture();root=f['facility']['website'];f['page_index'] += [make_page('P03',root+'notice',root+'recruit','常勤医師募集'),make_page('P04',root+'details',root+'recruit','医師採用募集ページ')]
    f['sources']=[make_source('S01','P03',['現在、下記の常勤医師の募集を行っております。','・消化器内科','・外科','詳細はリクルートページをご覧ください。']),make_source('S02','P04',['消化器内科(常勤)','診療科 | 消化器内科','勤務地 | さくら病院（千代田区丸の内1-2-3）'])];a['reviewed_source_ids']=['S01','S02'];j.update(specialty='消化器内科',employment='常勤',role_refs=['S01:E0001','S01:E0002','S02:E0001'],status_refs=['S01:E0001'],scope_refs=['S02:E0003'],field_refs=['S02:E0001','S02:E0002'],identity_page_ids=['P01','P02','P03','P04']);return f,a,j

def cond_fixture():
    f,a,j=fixture(['医師募集','現在、常勤医師を募集しております。','定員に達し次第、募集は締め切らせていただきますので、ご了承ください。']);j.update(status='conditional_open',scope='contextual_target',workplace='',specialty='',employment='常勤',role_refs=['S01:E0001','S01:E0002'],status_refs=['S01:E0002','S01:E0003'],scope_refs=['S01:E0002'],field_refs=['S01:E0002']);return f,a,j

class V181(unittest.TestCase):
    def result(self,f,a):return improve(f,a)['jobs'][0]
    def test_alias(self):
        f,a,j=fixture();self.assertEqual(self.result(f,a)['v181_change'],'anchored_alias_named_subject')
    def test_alias_no_full_name(self):
        f,a,j=fixture();f['page_index'][1]['identity_context']=['さくら病院'];self.assertEqual(self.result(f,a)['tier'],'review')
    def test_alias_no_address(self):
        f,a,j=fixture();f['page_index'][1]['identity']['whole_page']['address']=False;self.assertEqual(self.result(f,a)['tier'],'review')
    def test_alias_not_prefix(self):
        f,a,j=fixture();f['facility']['name']='北さくら病院';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_alias_wrong_subject(self):
        f,a,j=fixture();f['sources'][0]['evidence'][0]['text']='関連施設のさくら病院ではスタッフを募集しております。';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_alias_local_closure(self):
        f,a,j=fixture(['さくら病院ではスタッフを募集しております。','現在は下記の職種を募集中です。','内科医師','内科医師の募集は終了しました。','応募期間 | 随時募集しております']);j['status_refs']=['S01:E0002','S01:E0005'];self.assertEqual(self.result(f,a)['tier'],'review')
    def test_split(self):
        f,a,j=split_fixture();self.assertEqual(self.result(f,a)['v181_change'],'matched_notice_detail')
    def test_split_wrong_address(self):
        f,a,j=split_fixture();f['sources'][1]['evidence'][2]['text']='勤務地 | さくら病院（千代田区丸の内1-2-30）';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_split_wrong_specialty(self):
        f,a,j=split_fixture();f['sources'][0]['evidence'][1]['text']='・呼吸器内科';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_split_wrong_employment(self):
        f,a,j=split_fixture();f['sources'][0]['evidence'][0]['text']='現在、下記の非常勤医師の募集を行っております。';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_split_broken_link(self):
        f,a,j=split_fixture();f['page_index'][3]['from_url']='https://example.com/missing';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_split_gap(self):
        f,a,j=split_fixture();f['sources'][0]['evidence'][3]['source_index']=8;self.assertEqual(self.result(f,a)['tier'],'review')
    def test_split_no_terminator(self):
        f,a,j=split_fixture();f['sources'][0]['evidence'][3]['text']='別の募集';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_conditional(self):
        f,a,j=cond_fixture();self.assertEqual(self.result(f,a)['v181_change'],'future_conditional_not_closed')
    def test_conditional_explicit_closed(self):
        f,a,j=cond_fixture();f['sources'][0]['evidence'][2]['text']+='なお、医師募集は終了しました。';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_conditional_quota_already_filled(self):
        f,a,j=cond_fixture();f['sources'][0]['evidence'][2]['text']+='定員に達しております。';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_conditional_no_present_open(self):
        f,a,j=cond_fixture();f['sources'][0]['evidence'][1]['text']='常勤医師';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_conditional_historical(self):
        f,a,j=cond_fixture();f['sources'][0]['evidence'][1]['text']='2026年6月現在、常勤医師を募集しております。';self.assertEqual(self.result(f,a)['tier'],'review')
    def test_conditional_conflict(self):
        f,a,j=cond_fixture();j['conflict_refs']=['S01:E0003'];self.assertEqual(self.result(f,a)['tier'],'review')
    def test_weak_identity_never_accept(self):
        f,a,j=fixture(['医師募集','現在、医師を募集しております。']);f['facility']['name']='さくら病院';f['facility']['address']='東京都千代田区1-2-3';f['page_index']=[make_page('P01',f['facility']['website'],full='千代田区さくら病院',strong=False),make_page('P02',f['facility']['website']+'recruit',f['facility']['website'],'医師募集',full='千代田区さくら病院',strong=False)];j.update(scope='contextual_target',workplace='',specialty='',role_refs=['S01:E0001'],status_refs=['S01:E0002'],scope_refs=['S01:E0002'],field_refs=[]);r=self.result(f,a);self.assertEqual(r['tier'],'review');self.assertEqual(r['v181_change'],'name_location_chain_review_only')
    def test_incomplete(self):
        f,a,j=fixture();f['sources'].append(make_source('S02','P02',['未確認']));self.assertEqual(self.result(f,a)['tier'],'review')
    def test_invalid_ref(self):
        f,a,j=fixture();j['scope_refs']=['S01:E9999'];self.assertEqual(self.result(f,a)['tier'],'review')
if __name__=='__main__':unittest.main()
