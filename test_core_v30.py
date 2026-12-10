import copy,unittest
from condition_rows_v293 import horizontal,blocks,collect
from integrate_v30 import match,bound_job,evidence_index,anchor_indices,flags
H=[dict(id='H1',text='常勤医師'),dict(id='H2',text='募集要項(医師)')]
def row(i,values,h=H):return dict(kind='table_row',text=' | '.join(values),table_id='T1',row_index=i,heading_path=h,structure_integrity=True,cells=[dict(text=x,tag='th' if i==1 or j==0 else 'td',rowspan=1,colspan=1,link_only=False) for j,x in enumerate(values)])
def page(units):return dict(url='https://example.org/recruit',checked_at='2026-12-09',fallback_mode='none',structure_integrity=True,truncated=False,unit_count=len(units),units=units)
def p():return page([dict(kind='heading',text='常勤医師',heading_path=H[:1]),row(1,['科目','募集人数','必要資格他','備考']),row(2,['内科','若干名','資格不問','']),row(3,['外科','1名','専門医',''])])
def b():
 h=[dict(id='H3',text='募集要項(内科医師)')];ts=['募集要項(内科医師)','・常勤','資格条件：一般内科','勤務内容：外来','勤務時間：9:00～17:00','年俸：規定による','・毎週金曜日 当直（非常勤）','資格条件：一般内科','勤務内容：病棟管理','勤務時間：金曜日17:00～土曜日9:00','給与：1回45,000円'];return page([dict(kind='heading' if i==0 else 'text',text=t,heading_path=h) for i,t in enumerate(ts)])
class ConditionTests(unittest.TestCase):
 def test_rows(self):self.assertEqual([x['role_literal'] for x in horizontal(p())],['内科','外科'])
 def test_never_promotes(self):self.assertTrue(all(not x['open_status_verified'] and not x['workplace_verified'] and not x['auto_publish'] for x in horizontal(p())))
 def test_link_label(self):
  x=p();x['units'][2]['cells'][0]['link_only']=True;self.assertTrue(horizontal(x)[0]['role_label_link_only'])
 def test_link_count(self):
  x=p();x['units'][2]['cells'][1]['link_only']=True;self.assertEqual(len(horizontal(x)),1)
 def test_wrong_header(self):
  x=p();x['units'][1]['cells'][1]['text']='在籍人数';self.assertFalse(horizontal(x))
 def test_no_heading(self):
  x=p();x['units'][0]['kind']='text';self.assertFalse(horizontal(x))
 def test_missing_row(self):
  x=p();x['units'][3]['row_index']=4;self.assertFalse(horizontal(x))
 def test_span(self):
  x=p();x['units'][3]['cells'][1]['colspan']=2;self.assertFalse(horizontal(x))
 def test_closed(self):
  x=p();x['units'][2]=row(2,['内科','若干名','募集終了','']);self.assertEqual(len(horizontal(x)),1)
 def test_training(self):
  x=p();x['units'][2]=row(2,['研修医','若干名','','']);self.assertEqual(len(horizontal(x)),1)
 def test_truncated(self):
  x=p();x['truncated']=True;self.assertFalse(horizontal(x))
 def test_blocks(self):
  r=blocks(b());self.assertEqual([x['employment_class'] for x in r],['常勤','非常勤']);self.assertNotIn('給与',r[0]['fields_literal']);self.assertNotIn('年俸',r[1]['fields_literal'])
 def test_core_without_hours_or_pay(self):
  x=b();x['units']=x['units'][:3];x['unit_count']=3;r=blocks(x);self.assertEqual(len(r),1);self.assertEqual(r[0]['core_indices'],[1,2])
 def test_duplicate_field(self):
  x=b();x['units'][5]['text']='勤務時間：8時';self.assertEqual(len(blocks(x)),1)
 def test_no_cross_block(self):
  x=b();x['units'][2]['text']='資格：医師免許';self.assertEqual([r['employment_class'] for r in blocks(x)],['非常勤'])
 def test_closed_block(self):
  x=b();x['units'][5]['text']='現在募集はありません';self.assertEqual(len(blocks(x)),1)
 def test_duplicate_scheme(self):
  x=p();y=copy.deepcopy(x);y['url']=x['url'].replace('https:','http:');r=collect([dict(facility=dict(facility_id='A',name='A'),pages=[x,y])]);self.assertEqual(len(r),2);self.assertEqual(len(r[0]['observed_urls']),2)
 def test_distinct_content(self):
  x=p();y=copy.deepcopy(x);y['url']=x['url'].replace('https:','http:');y['units'][2]=row(2,['内科','2名','資格不問','']);r=collect([dict(facility=dict(facility_id='A',name='A'),pages=[x,y])]);self.assertEqual(len(r),3)
def fixture():
    q={'url':'https://example.org/recruit','checked_at':'2026-12-09T00:00:00Z','units':[{'text':'常勤医師','heading_path':H[:1]},{'text':'消化器内科 | 若干名','heading_path':H},{'text':'医師を募集しております。','heading_path':H}]}
    s={'source_id':'S01','url':q['url'],'page_id':'P01','observation_date':'2026-12-09','fallback_mode':'none','evidence':[{'id':f'E{i}','source_index':i,'text':u['text']} for i,u in enumerate(q['units'])]}
    pm={'page_id':'P01','url':q['url'],'checked_at':q['checked_at'],'review_only_form_page':False}
    idx=evidence_index({'page_index':[pm],'sources':[s]},{q['url']:q})
    c={'facility_id':'f','page_url':q['url'],'checked_at':q['checked_at'],'kind':'specialty_table_row','source_units':[{'index':1}]}
    r={'role_refs':['S01:E0'],'field_refs':['S01:E1'],'status_refs':['S01:E2'],'scope_refs':[],'conflict_refs':[],'status':'open_wording'}
    a={'facility_id':'f','record_id':'j','scope_claim':'explicit_target','scope_grade':'supported','status_grade':'open_evidence_supported','citations':{ref:{'text':v[2]['text'],'url':q['url'],'observation_date':'2026-12-09'} for ref,v in idx.items()}}
    j={'facility_id':'f','raw':r,'axes':a,'job_index':1,'legacy_supported':True,'detail_review':False,'graph_review':False,'form_used':False}
    return q,s,pm,idx,c,j
class JoinTests(unittest.TestCase):
 def test_exact_join_review_only(self):
    q,s,pm,i,c,j=fixture();bound_job(j,i);m=match(c,j,i);self.assertEqual(m['tier'],'condition_linked_legacy_supported_review');self.assertFalse(m['auto_publish']);self.assertFalse(m['verified_vacancy']);self.assertFalse(m['workplace_verified']);self.assertEqual(m['status_evidence_scope'],'parent_section_only')
 def test_missing_anchor(self):
    q,s,pm,i,c,j=fixture();j['raw']['field_refs']=[];self.assertIsNone(match(c,j,i))
 def test_other_facility(self):
    q,s,pm,i,c,j=fixture();c['facility_id']='other';self.assertIsNone(match(c,j,i))
 def test_other_observation(self):
    q,s,pm,i,c,j=fixture();c['checked_at']='2026-12-10';self.assertIsNone(match(c,j,i))
 def test_other_scheme(self):
    q,s,pm,i,c,j=fixture();c['page_url']=q['url'].replace('https','http');self.assertIsNone(match(c,j,i))
 def test_wrong_heading(self):
    q,s,pm,i,c,j=fixture();q['units'][2]['heading_path']=[{'id':'H3','text':'非常勤医師'}];self.assertIn('no_same_section_active_wording',match(c,j,i)['review_flags'])
 def test_closure(self):
    q,s,pm,i,c,j=fixture();q['units'].append({'text':'募集終了'});self.assertIn('closure_or_conflict_review',match(c,j,i)['review_flags'])
 def test_form(self):
    q,s,pm,i,c,j=fixture();j['form_used']=True;self.assertIn('form_evidence_review',match(c,j,i)['review_flags'])
 def test_requirements(self):
    q,s,pm,i,c,j=fixture();j['raw']['status']='requirements_only';self.assertIn('non_open_status_claim',match(c,j,i)['review_flags'])
 def test_grade(self):
    q,s,pm,i,c,j=fixture();j['axes']['status_grade']='unknown';self.assertIn('status_grade_review',match(c,j,i)['review_flags'])
 def test_tampered_citation(self):
    q,s,pm,i,c,j=fixture();j['axes']['citations']['S01:E1']['text']='fake';self.assertRaises(ValueError,bound_job,j,i)
 def test_packet_time(self):
    q,s,pm,i,c,j=fixture();pm['checked_at']='wrong';self.assertRaises(ValueError,evidence_index,{'page_index':[pm],'sources':[s]},{q['url']:q})
 def test_packet_text(self):
    q,s,pm,i,c,j=fixture();s['evidence'][1]['text']='fake';self.assertRaises(ValueError,evidence_index,{'page_index':[pm],'sources':[s]},{q['url']:q})
 def test_duplicate_ref(self):
    q,s,pm,i,c,j=fixture();self.assertRaises(ValueError,evidence_index,{'page_index':[pm],'sources':[s,s]},{q['url']:q})
 def test_block_employment_not_crossed(self):
    c={'kind':'explicit_employment_block','source_units':[{'index':0},{'index':5},{'index':7},{'index':8}]};self.assertEqual(anchor_indices(c),{5,7,8})
 def test_core_anchor_excludes_optional_pay(self):
    c={'kind':'explicit_employment_block','source_units':[{'index':0},{'index':5},{'index':7},{'index':8}],'core_indices':[5,7]};self.assertEqual(anchor_indices(c),{5,7})
 def test_training_flag(self):
    q,s,pm,i,c,j=fixture();j['axes']['citations']['S01:E0']['text']='専攻医';self.assertIn('training_role_review',flags(j))
if __name__=='__main__':unittest.main()
