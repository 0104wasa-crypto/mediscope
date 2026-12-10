import unittest,copy
from pdf_link_refinement_v341 import refine
from pdf_review_v34 import select_links
ROOT='https://example.or.jp/'; BASE=ROOT+'recruit/'
def edge(name,url,eligible=False):return dict(url=url,from_url=BASE,link_label=name,pdf_triage='eligible' if eligible else 'manual_review',priority=100 if eligible else 0)
def page(label='小児科常勤【急募】PDF'):
 return dict(url=BASE,root_provenance='master',fallback_mode='none',structure_integrity=True,truncated=False,scope_outside_master_path=False,checked_at='2026-12-10T12:00:00Z',identity={'whole_page':{'name':True,'phone':True}},units=[{'kind':'heading','text':'採用案内'}],pdf_links=[edge('内科医師非常勤PDF',ROOT+'one.pdf',True),edge(label,ROOT+'two.pdf')])
class Refine(unittest.TestCase):
 def test_exact(self):
  for t in ('小児科常勤【急募】PDF','産婦人科非常勤PDF','消化器内科常勤(PDF)','麻酔科非常勤'):
   self.assertEqual(refine(page(t),ROOT)[1]['pdf_triage'],'eligible')
 def test_no_role_inference(self):
  for t in ('小児科常勤看護師PDF','産婦人科非常勤医療事務PDF','小児科PDF','常勤PDF','小児科常勤患者募集PDF','小児科常勤非常勤PDF','小児科常勤専攻医PDF','小児科常勤インタビューPDF'):
   self.assertEqual(refine(page(t),ROOT)[1]['pdf_triage'],'manual_review')
 def test_requires_heading(self):p=page();p['units']=[];self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_requires_phys_sibling(self):p=page();p['pdf_links']=p['pdf_links'][1:];self.assertEqual(refine(p,ROOT)[0]['pdf_triage'],'manual_review')
 def test_no_cross_host(self):p=page();p['pdf_links'][1]['url']='https://elsewhere.org/a.pdf';self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_no_query(self):p=page();p['pdf_links'][1]['url']+='?x=1';self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_no_http(self):p=page();p['pdf_links'][1]['url']=p['pdf_links'][1]['url'].replace('https','http');self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_source_bound(self):p=page();p['pdf_links'][1]['from_url']=ROOT;self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_no_truncated(self):p=page();p['truncated']=True;self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_no_external(self):p=page();p['root_provenance']='reviewed_external_link';self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_scope(self):p=page();p['scope_outside_master_path']=True;self.assertEqual(refine(p,ROOT)[1]['pdf_triage'],'manual_review')
 def test_no_mutation(self):p=page();before=copy.deepcopy(p);refine(p,ROOT);self.assertEqual(before,p)
 def test_policy_gate(self):
  p=page();p['pdf_links']=refine(p,ROOT);r={'official_status':'verified_name_match','status':'recruitment_found'}
  self.assertEqual(len(select_links([p],ROOT,r,set())),2);self.assertFalse(select_links([p],ROOT,r,{'example.or.jp'}));self.assertFalse(select_links([p],ROOT,dict(r,reason='terms_not_checked'),set()));self.assertFalse(select_links([p],ROOT,dict(r,official_status='unavailable'),set()))
if __name__=='__main__':unittest.main()
