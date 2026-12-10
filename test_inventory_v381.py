import json,sqlite3,tempfile,unittest
from pathlib import Path
from site_inventory_v38 import Inventory
from inventory_review_v381 import replay,decode_snapshot
from pilot_inventory_v381 import rank
from pilot_v15 import blind_meta
F={'facility_id':'hospital:x','name':'架空総合病院','address':'東京都架空区架空1-2-3','website':'https://hospital.example/','prefecture':'東京都','facility_type':'hospital'}
ROOT=F['website']
AT='2026-12-11T00:00:00+09:00'
class Review(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.i=Inventory(Path(self.tmp.name)/'test.sqlite');self.i.add_facility(F)
 def tearDown(self):self.i.close();self.tmp.cleanup()
 def record(self,html):
  self.i.record(F['facility_id'],ROOT,'html',AT,'text/html',html.encode(),html)
 def test_html_pair(self):
  self.record('<html><body><h1>架空総合病院</h1><p>東京都架空区架空1-2-3</p><h2>内科医師（常勤）募集中</h2></body></html>')
  d=replay(self.i.db);self.assertEqual(len(d['snapshot_manifest']),1)
  r=next(x for x in d['search_review'] if (x['specialty'],x['employment'])==('内科','常勤'))
  self.assertEqual(r['snapshot_sha256'],d['snapshot_manifest'][0]['sha256'])
  self.assertFalse(r['auto_publish']);self.assertFalse(r['verified_vacancy'])
 def test_json_only(self):
  self.record('<html><body><h1>架空総合病院</h1><script type="application/ld+json">{"@type":"JobPosting","title":"内科医師","employmentType":"FULL_TIME"}</script></body></html>')
  d=replay(self.i.db);self.assertEqual(len(d['structured_review']),1);self.assertEqual(d['structured_review'][0]['raw_object']['employmentType'],'FULL_TIME');self.assertFalse(d['search_review'])
 def test_hash(self):
  self.record('<h1>架空病院</h1>');self.i.db.execute("UPDATE snapshot SET sha256='bad'");self.assertRaises(ValueError,replay,self.i.db)
 def test_stopped(self):
  self.record('<h2>内科医師（常勤）募集中</h2>');self.i.stop(F['facility_id'],'policy_review')
  d=replay(self.i.db);self.assertFalse(d['search_review']);self.assertEqual(d['snapshot_manifest'][0]['review_status'],'facility_stopped_review')
 def test_charset(self):
  s='<meta charset="Shift_JIS"><p>医師</p>';self.assertEqual(decode_snapshot(s.encode('cp932')),s)
 def test_invalid_charset(self):self.assertRaises(UnicodeError,decode_snapshot,b'\x81')
 def test_rank(self):
  other=dict(F,facility_id='hospital:y',website='https://other.example/');clinic=dict(F,facility_id='clinic:z',facility_type='clinic',website='https://clinic.example/')
  self.i.add_facility(other);self.i.add_facility(clinic)
  def o(f,n):return {'facility':blind_meta(f),'pages':[{'url':f['website'],'observed_links':[{'url':f['website']+f'job/{i}','link_label':'求人'} for i in range(n)]}]}
  rows=[F,other,clinic];obs=[o(F,3),o(other,10),o(clinic,20)]
  self.assertEqual([r['facility_id'] for r,n in rank(self.i,rows,obs)],['hospital:y','hospital:x'])
  self.i.stop('hospital:y','review');self.assertEqual([r['facility_id'] for r,n in rank(self.i,rows,obs)],['hospital:x'])
if __name__=='__main__':unittest.main()
