import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from inventory_priority_v382 import RankedInventory,edge_score
from inventory_pdf_v382 import replay_pdfs
from test_inventory_v381 import F,ROOT,AT

class Priority(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.i=RankedInventory(Path(self.tmp.name)/'test.sqlite');self.i.add_facility(F)
 def tearDown(self):self.i.close();self.tmp.cleanup()
 def add(self,url,label,kind='html',source=ROOT):
  with self.i.db:self.i.add_edge(F['facility_id'],source,url,label,kind,AT)
 def test_recruit_before_profiles(self):
  self.i.mark(F['facility_id'],ROOT,'captured')
  for i in range(35):self.add(ROOT+'about/doctor/'+str(i),'医師紹介')
  self.add(ROOT+'recruit/','採用案内')
  self.add(ROOT+'doctor-sitemap.xml','robots Sitemap','sitemap')
  self.assertEqual(self.i.next(F['facility_id'])['url'],ROOT+'recruit/')
  self.assertEqual(self.i.summary()['url_states']['pending'],37)
 def test_pdf_before_misc(self):
  self.i.mark(F['facility_id'],ROOT,'captured')
  self.add(ROOT+'about/doctor/1','医師紹介')
  self.add(ROOT+'map.xml','robots Sitemap','sitemap')
  self.add(ROOT+'job.pdf','小児科常勤PDF','html',ROOT+'recruit/')
  self.assertEqual(self.i.next(F['facility_id'])['url'],ROOT+'job.pdf')
 def test_doctor_vs_nurse(self):
  self.assertGreater(edge_score(ROOT+'recruit/doctor/','html','医師',ROOT),edge_score(ROOT+'recruit/nurse/','html','看護師募集',ROOT))
 def test_general_links_retained(self):
  self.i.mark(F['facility_id'],ROOT,'captured')
  self.add(ROOT+'general/','一般案内')
  self.assertEqual(self.i.next(F['facility_id'])['url'],ROOT+'general/')
 def test_interactive_review(self):
  self.i.mark(F['facility_id'],ROOT,'captured')
  self.add(ROOT+'postpartum-care-reserve/confirm/','')
  self.add(ROOT+'recruit/','採用情報')
  self.assertEqual(self.i.next(F['facility_id'])['url'],ROOT+'recruit/')
  self.assertEqual(self.i.db.execute("select state from url where url=?",(ROOT+'postpartum-care-reserve/confirm/',)).fetchone()[0],'manual_review')
 def test_denied(self):
  self.i.stop(F['facility_id'],'policy_review')
  self.assertIsNone(self.i.next(F['facility_id']))

class Pdf(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.i=RankedInventory(Path(self.tmp.name)/'test.sqlite');self.i.add_facility(F)
  self.url=ROOT+'job.pdf';self.at='2026-12-11T00:01:00+09:00'
 def tearDown(self):self.i.close();self.tmp.cleanup()
 def save_home(self,link=True):
  t='<html><body><h1>架空総合病院</h1><p>東京都架空区架空1-2-3</p><h2>医師募集</h2>'+('<a href="/job.pdf">小児科医師（常勤）募集要項</a>' if link else '')+'</body></html>'
  self.i.record(F['facility_id'],ROOT,'html',AT,'text/html',t.encode(),t)
 def save_pdf(self):
  self.i.record(F['facility_id'],self.url,'pdf',self.at,'application/pdf',b'%PDF-test')
 def test_literal_source(self):
  self.save_home();self.save_pdf()
  lines=['小児科 常勤医師 募集要項（急募）','募集職種：小児科医師','勤務地：架空総合病院','お問い合わせ先：架空総合病院','住所：東京都架空区架空1-2-3']
  with patch('inventory_pdf_v382.parse_pdf',return_value=[dict(page=1,lines=lines)]):
   d=replay_pdfs(self.i.db)
  self.assertEqual(len(d['pdf_documents']),1)
  self.assertEqual([(r['specialty'],r['employment']) for r in d['pdf_condition_reviews']],[('小児科','常勤')])
  self.assertFalse(d['pdf_condition_reviews'][0]['auto_publish'])
 def test_no_anchor(self):
  self.save_home(False);self.save_pdf()
  with patch('inventory_pdf_v382.parse_pdf') as parser:
   d=replay_pdfs(self.i.db);parser.assert_not_called()
  self.assertFalse(d['pdf_condition_reviews']);self.assertEqual(d['pdf_issues'][0]['reason'],'no_eligible_saved_source_anchor')
if __name__=='__main__':unittest.main()
