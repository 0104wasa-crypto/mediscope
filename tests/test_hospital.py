import unittest
from unittest.mock import patch
from hospital_discovery import run, pending_batch, scan
import discover

class HospitalTests(unittest.TestCase):
    def test_resume_and_missing_url(self):
        rows=[dict(facility_id=str(i),facility_type="hospital",name="病院",address="東京",website="https://example.org" if i else None,website_url_valid=bool(i)) for i in range(3)]
        saved={}
        def api(table,params=None,body=None):
            if body:
                saved[body[0]["facility_id"]]=body[0]
            else: return [{"facilities":r} for r in rows if r["facility_id"] not in saved][:params["limit"]]
        def crawl(f):
            return dict(facility_id=f["facility_id"],status="not_found",job_decision="excluded",candidates=[])
        run(api,2,"a",crawl)
        self.assertEqual(saved["0"]["status"],"needs_official_url")
        self.assertEqual(len(saved),2)
        run(api,2,"b",crawl)
        self.assertEqual(len(saved),3)
        self.assertEqual(saved["1"]["batch_id"],"a")
        self.assertEqual(saved["2"]["batch_id"],"b")
        self.assertEqual(run(api,2,"c",crawl)[0],[])
    def test_persist_failure_resumes(self):
        rows=[dict(facility_id=str(i),facility_type="hospital",name="病院",address="東京",website="https://example.org",website_url_valid=True) for i in range(2)]
        saved={}
        fail=[True]
        def api(table,params=None,body=None):
            if body:
                r=body[0]
                if r["facility_id"]=="1" and fail[0]: raise RuntimeError("DB unavailable")
                saved[r["facility_id"]]=r
            else: return [{"facilities":r} for r in rows if r["facility_id"] not in saved][:params["limit"]]
        def crawl(f): return dict(facility_id=f["facility_id"],status="not_found",job_decision="excluded",candidates=[])
        with self.assertRaises(RuntimeError): run(api,2,"a",crawl)
        self.assertEqual(list(saved),["0"])
        fail[0]=False
        run(api,2,"b",crawl)
        self.assertEqual(saved["0"]["batch_id"],"a")
        self.assertEqual(saved["1"]["batch_id"],"b")
    def test_invalid_cohort(self):
        with self.assertRaises(ValueError): pending_batch(lambda *a:[{"facilities":{"facility_id":"x","facility_type":"clinic"}}],1)
        with self.assertRaises(ValueError): pending_batch(lambda *a:[],101)
    def test_denied_host_no_more_requests(self):
        with patch.object(discover,"safe_url",return_value=discover.urlsplit("https://example.org/")),patch.object(discover,"DENIED_HOSTS",{"example.org"}),patch.object(discover,"build_opener") as opener:
            with self.assertRaises(PermissionError): discover.raw_get("https://example.org/recruit")
            opener.assert_not_called()
