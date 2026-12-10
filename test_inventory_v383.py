import tempfile,unittest
from pathlib import Path
from inventory_priority_v382 import RankedInventory
from inventory_schedule_v383 import rank
from pilot_v15 import blind_meta
from test_inventory_v381 import F,AT

class Schedule(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.i=RankedInventory(Path(self.tmp.name)/'state.sqlite')
  self.rows=[dict(F,facility_id='hospital:'+str(n),website=('http' if n==1 else 'https')+'://site'+str(n)+'.example/',facility_type='clinic' if n==4 else 'hospital') for n in range(6)]
  for f in self.rows:self.i.add_facility(f)
  self.obs=[{'facility':blind_meta(f),'pages':[{'url':f['website'],'observed_links':[{'url':f['website']+'recruit/doctor/'+str(j),'link_label':'常勤医師募集'} for j in range(n)]}]} for n,f in enumerate(self.rows)]
 def tearDown(self):self.i.close();self.tmp.cleanup()
 def started(self,n,link,label):
  f=self.rows[n];u=f['website'];t='<a href="'+link+'">'+label+'</a>'
  self.i.record(f['facility_id'],u,'html',AT,'text/html',t.encode(),t)
 def ids(self):return [r['facility_id'] for r,n in rank(self.i,self.rows,self.obs)]
 def test_no_starvation(self):
  self.started(5,'/about/doctor/1','医師紹介')
  self.assertEqual(self.ids()[-1],'hospital:5')
 def test_http_root_and_clinic(self):
  self.assertIn('hospital:1',self.ids());self.assertIn('hospital:4',self.ids())
 def test_stopped(self):
  self.i.stop('hospital:5','policy_review');self.assertNotIn('hospital:5',self.ids())
 def test_reserve_new_slots(self):
  for n in range(3):self.started(n,'/recruit/doctor/1','医師募集')
  self.assertEqual(set(self.ids()[1:4]),{'hospital:3','hospital:4','hospital:5'})
 def test_old_links_not_authorized(self):
  f=self.rows[5];self.ids()
  urls=[x[0] for x in self.i.db.execute('SELECT url FROM url WHERE fid=?',(f['facility_id'],))]
  self.assertEqual(urls,[f['website']])
if __name__=='__main__':unittest.main()
