import unittest
from unittest.mock import patch
import tempfile,csv,json
from pathlib import Path
from hospital_rollout import rollout,report,safe_cell

class RolloutTests(unittest.TestCase):
    def test_batches_and_stop(self):
        remaining=[241]; calls=[]
        def report_stub(api): return {"pending":remaining[0]}
        def runner(api,limit,batch_id,deadline=None):
            self.assertEqual(limit,100)
            n=min(limit,remaining[0]); remaining[0]-=n; calls.append(n)
            return [0]*n,[0]*n
        self.assertEqual(rollout(None,60,runner,lambda:0,report_stub),"complete")
        self.assertEqual(calls,[100,100,41])
        self.assertEqual(rollout(None,60,runner,lambda:0,report_stub),"complete")
        self.assertEqual(calls,[100,100,41])
    def test_budget_stops_without_requests(self):
        times=iter([0,3600])
        self.assertEqual(rollout(None,30,lambda *a,**k:self.fail("must not crawl"),lambda:next(times),lambda a:{"pending":100}),"time_budget")
    def test_partial_batch_checkpoint(self):
        self.assertEqual(rollout(None,60,lambda *a,**k:([0]*100,[0]*4),lambda:0,lambda a:{"pending":99}),"time_budget")
    def test_no_progress(self):
        self.assertEqual(rollout(None,60,lambda *a,**k:([],[]),lambda:0,lambda a:{"pending":1}),"no_progress")
    def test_report(self):
        rows=[]
        for i in range(1521):
            rows.append({"facility_id":str(i),"status":"doctor_candidate" if i==0 else "pending","homepage_url":"https://example.org","checked_at":"2026-12-05","candidates":[{"kind":"doctor_candidate","url":"https://example.org/jobs","evidence":"=1+1"}] if i==0 else [],"facilities":{"name":"病院","prefecture":"東京都" if i<605 else "神奈川県","address":"住所","phone":"03-0000-0000"}})
        def api(table,params): return rows[params["offset"]:params["offset"]+params["limit"]]
        with tempfile.TemporaryDirectory() as d:
            s=report(api,d)
            self.assertEqual(s["pending"],1520)
            with open(Path(d)/"doctor_candidates.csv",encoding="utf-8-sig") as f:
                r=list(csv.DictReader(f))
            self.assertEqual(len(r),1)
            self.assertEqual(r[0]["evidence"],"'=1+1")
            self.assertEqual(r[0]["verification"],"unverified_candidate")
    def test_cohort_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError): report(lambda *a:[],d)
