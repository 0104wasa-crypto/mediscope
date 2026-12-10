import unittest
from python_core_v33 import *
F={'facility_id':'hospital:synthetic','name':'テスト総合病院'}
H={'id':'H1','text':'医師募集','level':1}
def u(t,kind='text',hs=None):return dict(text=t,kind=kind,heading_path=[H] if hs is None else hs,structure_integrity=True,table_id=None,row_index=None)
def table(k,v,tid='T1'):
 a=u(k+' | '+v,'table_row');a.update(table_id=tid,row_index=1,cells=[dict(text=k,rowspan=1,colspan=1,link_only=False),dict(text=v,rowspan=1,colspan=1,link_only=False)]);return a
def page(us,**kw):
 p=dict(url='https://test.example/recruit/doctor/',checked_at='2026-12-10T01:00:00Z',fallback_mode='none',structure_integrity=True,truncated=False,unit_count=len(us),units=us,recruitment_context=True,scope_outside_master_path=False,identity={'body':{'name':True,'address':True},'whole_page':{'name':True,'address':True}});p.update(kw);return p
def active(p):return [r for r in extract_page(F,p) if r['status']=='active_wording']
def pairset(p):return {(r['specialty'],r['employment']) for r in active(p) if r['specialty'] and r['employment']}
class Core(unittest.TestCase):
 def test_direct_count(self):self.assertIn(('消化器内科','常勤'),pairset(page([u('消化器内科医師（常勤、若干名）の募集をしております。')])))
 def test_part_time(self):self.assertIn(('皮膚科','非常勤'),pairset(page([u('皮膚科医師（非常勤）を募集します。')])))
 def test_list(self):self.assertEqual(pairset(page([u('常勤の整形外科医、脳外科医、麻酔科医と非常勤の麻酔科医を募集中です。')])),{('整形外科','常勤'),('脳外科','常勤'),('麻酔科','常勤'),('麻酔科','非常勤')})
 def test_role_missing(self):self.assertFalse(active(page([u('看護師を募集中です。')])))
 def test_training(self):self.assertFalse(active(page([u('初期研修医を募集中です。')])))
 def test_dentist(self):self.assertFalse(active(page([u('歯科医師を募集中です。')])))
 def test_closed(self):self.assertFalse(active(page([u('医師募集終了。')])))
 def test_conflict(self):self.assertFalse(active(page([u('内科医師（常勤）募集中'),u('募集は終了しました。')])))
 def test_requirements_not_active(self):self.assertFalse(active(page([u('内科医師（常勤）募集','heading')])))
 def test_no_inferred_pair(self):self.assertFalse(pairset(page([u('内科医師を募集します。常勤看護師の募集もしています。')])))
 def test_explicit_list_missing_employment(self):
  h={'id':'L','text':'募集中の診療科'};p=page([u('募集中の診療科','heading',[h]),u('総合内科',hs=[h])]);r=active(p);self.assertTrue(any(x['specialty']=='総合内科' and not x['employment'] for x in r))
 def test_missing_role(self):self.assertFalse(active(page([u('募集中')])) )
 def test_form(self):self.assertFalse(extract_page(F,page([u('医師募集中')],url='https://test.example/apply/')))
 def test_truncated(self):self.assertFalse(extract_page(F,page([u('医師募集中')],truncated=True)))
 def test_incomplete(self):self.assertFalse(active(page([u('内科医師（常勤）募集中')],structure_integrity=False)))
 def test_fallback(self):self.assertFalse(extract_page(F,page([u('医師募集中')],fallback_mode='legacy_body_review_only')))
 def test_bad_unit_count(self):self.assertFalse(extract_page(F,page([u('医師募集中')],unit_count=2)))
 def test_lecture(self):self.assertFalse(active(page([u('内科医師の講演会参加者を募集中')])) )
 def test_reference(self):self.assertFalse(active(page([u('医師募集中の資料をご参照ください')])) )
 def test_conditional_text(self):
  h={'id':'H2','text':'皮膚科医師（非常勤）'};p=page([u(h['text'],'heading',[h]),u('○応募期限',hs=[h]),u('随時（募集人数に達した時点で終了）',hs=[h])]);self.assertIn(('皮膚科','非常勤'),pairset(p))
 def test_conditional_table(self):
  p=page([u('医師募集','heading'),table('募集診療科','内科'),table('雇用形態','常勤'),table('応募締め切り','充足し次第終了')]);self.assertIn(('内科','常勤'),pairset(p))
 def test_expired_date_review(self):
  p=page([u('医師募集','heading'),table('募集診療科','内科'),table('雇用形態','常勤'),table('応募期限','2024年3月1日'),u('医師募集中')]);self.assertFalse(active(p))
 def test_cross_table(self):self.assertFalse(pairset(page([u('医師募集','heading'),table('募集診療科','内科','T1'),table('雇用形態','常勤','T2'),u('医師募集中')])))
 def test_cross_heading(self):
  h2={'id':'H2','text':'看護師募集'};p=page([u('医師募集','heading'),table('募集診療科','内科'),u('看護師募集','heading',[h2]),u('常勤看護師募集中',hs=[h2])]);self.assertFalse(pairset(p))
 def test_other_role_under_phys_heading(self):self.assertFalse(active(page([u('医師募集','heading'),u('看護師募集中'),u('募集中')])))
 def test_no_cross_scope(self):
  r=active(page([u('内科医師（常勤）募集中')],scope_outside_master_path=True));self.assertTrue(r);self.assertTrue(all(x['scope']=='workplace_review' for x in r))
 def test_named_scope(self):
  r=active(page([u('テスト総合病院 医師募集中')],scope_outside_master_path=True));self.assertTrue(any(x['scope']=='explicit_target_text_review' for x in r))
 def test_no_publish(self):self.assertTrue(all(not r['verified_vacancy'] and not r['auto_publish'] and r['evidence'] for r in extract_page(F,page([u('内科医師（常勤）募集中')]))))
 def test_stale_heading(self):
  h={'id':'H2','text':'医師（last update：2023/07/20）'};self.assertFalse(active(page([u(h['text'],'heading',[h]),u('随時募集',hs=[h])])))
 def test_multi_employment_no_cross_product(self):self.assertFalse(pairset(page([u('内科医師と外科医師を募集。常勤、非常勤は応相談。')])) )
class HeadingList(unittest.TestCase):
 def fixture(self,active_text=True,items=('形成外科医','若手頭頸部外科医','頭頸部腫瘍内科医')):
  h=[{'id':'A','text':'【外科センター】常勤医師募集'},{'id':'B','text':'募集対象'},{'id':'C','text':'対象職種'}]
  us=[u(h[0]['text'],'heading',h[:1])]
  if active_text:us.append(u('医師を募集します。',hs=h[:1]))
  us.extend([u(h[1]['text'],'heading',h[:2]),u(h[2]['text'],'heading',h)])
  us.extend(u(t,hs=h) for t in items)
  return page(us)
 def test_heading_list(self):self.assertEqual({(r['specialty'],r['employment']) for r in active(self.fixture()) if r['kind']=='explicit_employment_heading_role_list'},{('形成外科医','常勤'),('若手頭頸部外科医','常勤'),('頭頸部腫瘍内科医','常勤')})
 def test_heading_list_title_only(self):self.assertFalse(any(r['kind']=='explicit_employment_heading_role_list' for r in active(self.fixture(False))))
 def test_heading_list_nonphysician(self):self.assertFalse(any(r['kind']=='explicit_employment_heading_role_list' for r in active(self.fixture(items=('形成外科医','看護師')))))
 def test_heading_list_multiple_employment(self):self.assertFalse(any(r['kind']=='explicit_employment_heading_role_list' for r in active(self.fixture(items=('形成外科医','非常勤医師')))))
 def test_heading_list_duplicate(self):self.assertFalse(any(r['kind']=='explicit_employment_heading_role_list' for r in active(self.fixture(items=('形成外科医','形成外科医')))))
 def test_heading_list_scope_unconfirmed(self):
  p=self.fixture();p['scope_outside_master_path']=True
  self.assertTrue(all(r['scope']=='workplace_review' for r in active(p) if r['kind']=='explicit_employment_heading_role_list'))
if __name__=='__main__':unittest.main()
