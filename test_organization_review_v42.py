import unittest,json
from organization_review_v42 import *

F=dict(facility_id='clinic:fixture',name='医療法人社団架空会 あすなろクリニック',prefecture='東京都',address='東京都府中市宮町1-100',website='https://fixture.example/',facility_type='clinic')
M=dict(name='あすなろクリニック',prefecture='東京都',location='府中市宮町',host='fixture.example',route_url='')
G=dict(organization_id='fixture',label='架空会',portal_url='https://group.example/doctor/',membership_source_url='https://group.example/members/',recruitment_source_url='https://group.example/doctor/',route_kind='group_all_clinics_wording',reviewed_at='2026-12-11',source_observation='web_page_text',notes='fixture',members=[M],authorized_for_fetch=False,verified_vacancy=False)
def registry(g=G):return dict(schema_version=1,groups=[g])
def report(f=F):
    return dict(f,handoff_queue='unresolved',capture_stop_reason='prior_policy_or_robots_stop_no_retry',recruitment_status='要確認',verified_vacancy='False',auto_publish='False',cohort='fresh_160')
def proof(q,p=3,kind='archived_body'):
    return dict(quote=q,priority=p,source_kind=kind,source_url=F['website'],reason='fixture',observed_at='2026-12-11')
def row(u,ps,p=3):
    return dict(F,review_url=u,priority=str(p),handoff_queue='doctor_priority',classification=LEVEL[p],proofs=json.dumps(ps),source_acquisition='原文取得済み',recruitment_status='要確認',verified_vacancy='False',auto_publish='False')
class Registry(unittest.TestCase):
    def test_match_exact_location_and_host(self):self.assertEqual(match(M,F),'name_location_host_legal_prefix')
    def test_wrong_location(self):self.assertFalse(match(M,dict(F,address='東京都立川市柴崎町')))
    def test_wrong_prefecture(self):self.assertFalse(match(M,dict(F,prefecture='埼玉県')))
    def test_name_suffix_requires_corporate_prefix(self):self.assertFalse(match(M,dict(F,name='第二あすなろクリニック')))
    def test_name_only_not_promoted(self):
        m=dict(M,location='',host='');rr,_=routes(registry(dict(G,members=[m])),[F]);self.assertTrue(rr[0]['match_strength'].startswith('name_prefecture_only'))
        a,_=enrich([report()],[],rr);self.assertEqual(a[0]['review_queue'],'registry_portal_review')
    def test_ambiguous_no_assignment(self):
        rr,u=routes(registry(),[F,dict(F,facility_id='clinic:other')]);self.assertFalse(rr);self.assertEqual(u[0]['reason'],'ambiguous_master_match')
    def test_reject_unsafe_portal(self):
        with self.assertRaises(ValueError):routes(registry(dict(G,portal_url='https://group.example/doctor/?token=secret')),[F])
    def test_manual_only(self):
        rr,u=routes(registry(),[F]);self.assertFalse(u);self.assertFalse(rr[0]['authorized_for_fetch']);self.assertFalse(rr[0]['facility_mapping_verified']);self.assertFalse(rr[0]['verified_vacancy'])
        a,_=enrich([report()],[],rr);self.assertEqual(a[0]['refined_handoff_queue'],'unresolved');self.assertEqual(a[0]['review_queue'],'registry_doctor_route');self.assertEqual(a[0]['refined_priority'],'0')
    def test_metadata_drift(self):
        rr,_=routes(registry(),[F]);a,s=enrich([report(dict(F,website='https://different.example/'))],[],rr);self.assertEqual(a[0]['registry_route_count'],0);self.assertEqual(len(s),1)
    def test_frozen_collision(self):
        reg=read_json(REG);rr,un=routes(reg,read_json(MASTER)['facilities']);self.assertNotIn('hospital:1411401282000',{r['facility_id'] for r in rr});self.assertNotIn('clinic:1322137940110',{r['facility_id'] for r in rr});self.assertIn('clinic:1322137100026',{r['facility_id'] for r in rr})
class Proofs(unittest.TestCase):
    def test_training_only_downgrade(self):
        r=row(F['website']+'resident/',[proof('臨床研修医採用試験')]);p,s,c=refine([r]);self.assertEqual(p[0]['priority'],'1');self.assertTrue(c);self.assertFalse(s)
    def test_explicit_general_retained(self):
        r=row(F['website']+'resident/',[proof('専攻医募集・常勤医師の採用')]);p,s,c=refine([r]);self.assertEqual(p[0]['priority'],'3')
    def test_common_menu_only(self):
        q='HOME | 医師紹介 | 診療案内 | 求人案内 | 交通案内'
        a=row(F['website'],[proof(q)]);b=row(F['website']+'about/',[dict(proof(q),source_url=F['website']+'about/')])
        p,s,c=refine([a,b]);self.assertFalse(p);self.assertEqual(len(s),2)
    def test_anchor_survives_menu(self):
        q='HOME | 医師紹介 | 診療案内 | 求人案内 | 交通案内'
        a=row(F['website'],[proof(q),proof('医師募集',2,'archived_anchor')]);b=row(F['website']+'about/',[dict(proof(q),source_url=F['website']+'about/')])
        p,s,c=refine([a,b]);self.assertEqual(len(p),1);self.assertEqual(p[0]['priority'],'2')
if __name__=='__main__':unittest.main()
