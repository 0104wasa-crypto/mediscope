import unittest,copy
from v22_proofs import pair_certificate,scope_certificate,evidence_index,risk_on_page,same_review,employment_values,linked_scope_certificate

class ProofTests(unittest.TestCase):
 def fixture(self,units,sp='内科',em='非常勤',sr='S01:E0001',er='S01:E0001'):
    p={'url':'https://example.org/recruit','units':[dict(kind=k,text=t) for k,t in units],'truncated':False}
    f={'sources':[{'source_id':'S01','url':p['url'],'page_id':'P02','observation_date':'2026-12-09','evidence':[{'id':f'E{i+1:04d}','text':t,'source_index':i,'unit_kind':k} for i,(k,t) in enumerate(units)]}]}
    j={'status_grade':'open_evidence_supported','conflict_refs':[],'option_issues':[],'specialty_options':[{'value':sp,'refs':[sr]}],'employment_options':[{'value':em,'refs':[er]}]}
    return j,f,{'pages':[p]}
 def pair(self,units,**kwargs):
    j,f,o=self.fixture(units,**kwargs);return pair_certificate(j,evidence_index(f,o))
 def test_same_clause(self):self.assertEqual(self.pair([('paragraph','内科の非常勤医師を募集しています')])['kind'],'explicit_single_phrase')
 def test_not_substring(self):self.assertIsNone(self.pair([('paragraph','内科非常勤医師を募集しています')],em='常勤'))
 def test_specialty_substring(self):self.assertIsNone(self.pair([("paragraph","消化器内科非常勤医師を募集しています")]))
 def test_multiple_employment(self):self.assertIsNone(self.pair([('paragraph','内科常勤医師または非常勤医師を募集しています')],em='常勤'))
 def test_not_other_role(self):self.assertIsNone(self.pair([('paragraph','内科非常勤医師を募集しています。看護師募集')]))
 def test_no_open(self):
    j,f,o=self.fixture([('paragraph','内科非常勤医師')]);j['status_grade']='non_open_claim';self.assertIsNone(pair_certificate(j,evidence_index(f,o)))
 def test_multiple_specialty(self):
    j,f,o=self.fixture([('paragraph','内科非常勤医師を募集しています')]);j['specialty_options'].append({'value':'外科','refs':['S01:E0001']});self.assertIsNone(pair_certificate(j,evidence_index(f,o)))
 def test_table_pair(self):self.assertEqual(self.pair([('table_row','職種 | 内科医師'),('table_row','資格 | 医師免許'),('table_row','雇用形態 | 非常勤')],er='S01:E0003')['kind'],'single_physician_table_pair')
 def test_table_heading_boundary(self):self.assertIsNone(self.pair([('table_row','職種 | 内科医師'),('heading','看護師募集'),('table_row','雇用形態 | 非常勤')],er='S01:E0003'))
 def test_duplicate_role_rows(self):self.assertIsNone(self.pair([('table_row','職種 | 内科医師'),('table_row','職種 | 看護師'),('table_row','雇用形態 | 非常勤')],er='S01:E0003'))
 def test_duplicate_employment_rows(self):self.assertIsNone(self.pair([('table_row','職種 | 内科医師'),('table_row','雇用形態 | 常勤'),('table_row','雇用形態 | 非常勤')],er='S01:E0003'))
 def test_wrong_offset(self):
    j,f,o=self.fixture([('paragraph','内科非常勤医師を募集しています')]);f['sources'][0]['evidence'][0]['source_index']=99;self.assertIsNone(pair_certificate(j,evidence_index(f,o)))
 def test_fallback(self):
    j,f,o=self.fixture([('paragraph','内科非常勤医師を募集しています')]);o['pages'][0]['fallback_mode']='legacy_body_review_only';self.assertIsNone(pair_certificate(j,evidence_index(f,o)))
 def test_changed_raw(self):
    j,f,o=self.fixture([('paragraph','内科非常勤医師を募集しています')]);o['pages'][0]['units'][0]['text']='書き換え';self.assertFalse(evidence_index(f,o))
 def test_assignment_risk(self):self.assertTrue(risk_on_page({'units':[{'text':'就業場所の変更の範囲：当院の定めるすべての施設'}]}))
 def test_benefit_not_assignment(self):self.assertFalse(risk_on_page({'units':[{'text':'法人内に保育施設を有し、子育て世代の医師も活躍'}]}))
 def test_closure(self):self.assertTrue(risk_on_page({'units':[{'text':'医師 現在、募集していません。'}]}))
 def test_conflict(self):
    j,f,o=self.fixture([('paragraph','内科非常勤医師を募集しています')]);j['conflict_refs']=['S01:E0001'];self.assertIsNone(pair_certificate(j,evidence_index(f,o)))
 def test_unknown_scope_not_promoted(self):self.assertIsNone(scope_certificate({'round_id':'v20_repeat','display':'open_evidence_scope_review','scope_claim':'unknown'},[],{}, {}, {}))
 def test_review_agreement_required(self):
    r='S01:E0001';j={'round_id':'v20_repeat','facility_id':'test','status_claim':'open_wording','scope_claim':'contextual_target','conflict_refs':[],'status_grade':'open_evidence_supported','graph_proposals':[{'kind':'connected_identity_review','path':['P01','P02']}],'role_refs':[r],'status_refs':[r],'scope_refs':[r],'citations':{r:{'text':'医師募集'}}};old=copy.deepcopy(j);old['round_id']='v19';self.assertTrue(same_review(j,old,['P01','P02'],{r:1}));old['citations'][r]['text']='別の募集';self.assertFalse(same_review(j,old,['P01','P02'],{r:1}))

 def linked_fixture(self):
    p1={'url':'https://example.org/recruit','units':[{'kind':'paragraph','text':'架空総合病院では、医師の募集を行っています。'}],'truncated':False}
    p2={'url':'https://example.org/recruit/medicine','units':[{'kind':'table_row','text':'職種 | 内科医師'},{'kind':'table_row','text':'雇用形態 | 常勤'},{'kind':'paragraph','text':'内科常勤医師を募集しています。'}],'truncated':False}
    f={'facility':{'name':'架空総合病院'},'official_status':'verified_name_match','page_index':[{'page_id':pid,'url':url,'identity':{'whole_page':{'name':True,'address':True}},'identity_context':['架空総合病院']} for pid,url in [('P01','https://example.org/'),('P02',p1['url']),('P03',p2['url'])]],'sources':[]}
    for pid,src,p in [('P02','S01',p1),('P03','S02',p2)]:f['sources'].append({'source_id':src,'page_id':pid,'url':p['url'],'observation_date':'2026-12-09','evidence':[{'id':f'E{i+1:04d}','text':u['text'],'source_index':i,'unit_kind':u['kind']} for i,u in enumerate(p['units'])]})
    o={'pages':[p1,p2]};idx=evidence_index(f,o);r='S01:E0001';a='S02:E0001';b='S02:E0002';c='S02:E0003'
    j={'facility_id':'test','round_id':'v20_repeat','display':'open_evidence_scope_review','scope_claim':'explicit_target','status_claim':'open_wording','status_grade':'open_evidence_supported','scope_issues':['scope_different_page'],'conflict_refs':[],'role_refs':[a],'status_refs':[r,c],'scope_refs':[r],'citations':{k:{'text':v[1]['text']} for k,v in idx.items()}}
    old=copy.deepcopy(j);old['round_id']='v19';old['graph_proposals']=[{'kind':'linked_specialty_review','edge':['P02','P03'],'path':['P01','P02','P03']}]
    pair={'specialty':'内科','employment':'常勤','refs':[a,b]};g=({'P01':['P01'],'P02':['P01','P02'],'P03':['P01','P02','P03']},{('P01','P02'):['医師採用'],('P02','P03'):['内科医師募集']},['P02','P03'])
    return j,old,f,o,idx,pair,g
 def test_linked_posting_certificate(self):
    from unittest.mock import patch
    j,old,f,o,idx,pair,g=self.linked_fixture()
    with patch('v22_proofs.graph',return_value=g):self.assertEqual(linked_scope_certificate(j,[old],f,o,idx,pair)['kind'],'corroborated_named_linked_posting')
 def test_linked_posting_parent_only_not_enough(self):
    from unittest.mock import patch
    j,old,f,o,idx,pair,g=self.linked_fixture();j['status_refs']=['S01:E0001']
    with patch('v22_proofs.graph',return_value=g):self.assertIsNone(linked_scope_certificate(j,[old],f,o,idx,pair))
 def test_linked_posting_wrong_link(self):
    from unittest.mock import patch
    j,old,f,o,idx,pair,g=self.linked_fixture();g[1][('P02','P03')]=['外科医師募集']
    with patch('v22_proofs.graph',return_value=g):self.assertIsNone(linked_scope_certificate(j,[old],f,o,idx,pair))
 def test_linked_posting_actual_transfer_veto(self):
    from unittest.mock import patch
    j,old,f,o,idx,pair,g=self.linked_fixture();o['pages'][1]['units'].append({'kind':'paragraph','text':'勤務地は法人内の各院、配属先未定'})
    with patch('v22_proofs.graph',return_value=g):self.assertIsNone(linked_scope_certificate(j,[old],f,o,idx,pair))

if __name__=='__main__':unittest.main()
