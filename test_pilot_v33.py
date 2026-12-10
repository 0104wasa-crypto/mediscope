import unittest,tempfile,copy
from pathlib import Path
from pilot_v33 import load_rows,capture_all,validate_observations,validate_prediction,guarded_api,prediction,safe_cell
from pilot_v15 import blind_meta
import pilot_v25 as v25
from python_core_v33 import predict
from test_python_core_v33 import page,u

class Pilot(unittest.TestCase):
    def setUp(self):self.rows=load_rows()[:2]
    def test_cohort(self):self.assertEqual(len(load_rows()),40)
    def test_write_guard(self):
        calls=[]
        def api(path,params=None,body=None):calls.append((path,body));return []
        g=guarded_api(api);g("facilities",{"select":"facility_id"});g(v25.live.DENIED,{},[{"host":"example.org"}])
        with self.assertRaises(RuntimeError):g("facilities",{},[{"facility_id":"x"}])
        self.assertEqual(len(calls),2)
    def fixture(self):
        return [{"facility":blind_meta(r),"capture_status":"observed","result":{"reason":"test"},"roots":[],"pages":[page([u("消化器内科医師（常勤）募集中")])]} for r in self.rows]
    def test_capture_contract(self):
        o=self.fixture();by={r["facility"]["facility_id"]:r for r in o}
        with tempfile.TemporaryDirectory() as tmp:
            result=capture_all(lambda *args:[],self.rows,Path(tmp)/"capture",5,capture=lambda a,r,d,t,l:by[r["facility_id"]],deny=lambda a:set())
            self.assertEqual(len(result),2);self.assertFalse((Path(tmp)/"capture"/"muse_input.json").exists())
    def test_capture_error_unknown(self):
        def fail(*args):raise ValueError("test")
        with tempfile.TemporaryDirectory() as tmp:
            result=capture_all(lambda *args:[],self.rows,Path(tmp)/"capture",5,capture=fail,deny=lambda a:set())
            self.assertTrue(all(o["capture_status"]=="not_retried" and not o["pages"] for o in result))
    def test_coverage(self):
        o=self.fixture()
        with self.assertRaises(ValueError):validate_observations(self.rows,o[:1])
        with self.assertRaises(ValueError):validate_observations(self.rows,[o[0],o[0]])
    def test_prediction_evidence(self):
        o=self.fixture();fs,cs=predict(o);validate_prediction(o,fs,cs)
        self.assertTrue(cs and all(not r["auto_publish"] and not r["verified_vacancy"] for r in cs))
        bad=copy.deepcopy(cs);bad[0]["evidence"][0]["text"]="forged"
        with self.assertRaises(ValueError):validate_prediction(o,fs,bad)
        bad=copy.deepcopy(cs);bad[0]["auto_publish"]=True
        with self.assertRaises(ValueError):validate_prediction(o,fs,bad)
    def test_prediction_export(self):
        o=self.fixture()
        with tempfile.TemporaryDirectory() as tmp:
            cap=Path(tmp)/"capture.zip";cap.write_bytes(b"test")
            out=Path(tmp)/"prediction";prediction(o,out,cap)
            self.assertTrue((out/"candidates.json").exists())
            self.assertTrue((out/"candidates.csv").exists())
    def test_safe_csv(self):self.assertEqual(safe_cell("=1+1"),"'=1+1")
if __name__=="__main__":unittest.main()
