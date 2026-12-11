import json,tempfile,unittest
from pathlib import Path
from pilot_discovery_v40 import load_rows,export
class Holdout(unittest.TestCase):
 def test_cohort(self):self.assertEqual(len(load_rows()),40)
 def test_empty(self):
  f=load_rows()[0];o=dict(facility=f,pages=[],capture_status='not_retried',result={'reason':'denied_host_no_retry'})
  with tempfile.TemporaryDirectory() as t:
   s=export([o],Path(t)/'out');self.assertEqual(s['facility_queues'],{'unresolved':1});self.assertEqual(s['url_queues'],{});self.assertFalse(s['published'])
 def test_unknown_conditions(self):
  f=load_rows()[0];u=f['website'];p=dict(url=u,checked_at='2026-12-11T00:00:00+00:00',units=[{'kind':'heading','text':'医師募集','heading_path':[]}],observed_links=[])
  o=dict(facility=f,pages=[p],capture_status='observed',result={})
  with tempfile.TemporaryDirectory() as t:
   s=export([o],Path(t)/'out');self.assertEqual(s['facility_queues'],{'doctor_priority':1});self.assertFalse(s['published'])
if __name__=='__main__':unittest.main()
