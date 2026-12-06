import unittest
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import monthly_refresh as m

NOW=datetime(2026,12,6,12,tzinfo=timezone.utc)
STAMP=NOW.isoformat()
URL="https://example.com/jobs"
def facility():
    return {"facility_id":"abc","links":[],"jobs":[]}
def result(status="doctor_candidate",page_status="live_positive_candidate"):
    return {"facility_id":"abc","checked_at":STAMP,"status":status,
        "official_status":"verified_name_match","official_url":"https://example.com/",
        "reason":"fixture","recruitment_pages":[{"url":URL,"facility_name_match":"病院",
        "checked_at":STAMP,"page_status":page_status,"blocks":[{"anchor":"医師募集",
        "status":page_status,"status_quote":"医師募集","fields":{}}]}]}
def row(a,o):
    return {"facility_id":"abc","attempted_at":a["checked_at"],"attempt":a,"observation":o}

class RefreshTests(unittest.TestCase):
    def test_month_cutoff(self):
        self.assertEqual(m.month_start(NOW),datetime(2026,12,1,tzinfo=timezone.utc))
    def test_fresh_candidate(self):
        r=result()
        f=m.overlay(facility(),row(r,r),set(),NOW)
        self.assertEqual(f["map_evidence_state"],"recent_positive_candidate")
        self.assertEqual(f["jobs"][0]["evidence_state"],"recent_positive_candidate")
    def test_aged_verified_observation_survives_monthly_publication(self):
        r=result()
        f=m.overlay(facility(),row(r,r),set(),NOW+timedelta(days=20))
        self.assertEqual(f["jobs"][0]["evidence_state"],"stale_candidate")
        self.assertTrue(f["jobs"][0]["last_observation_positive"])
        self.assertEqual(f["jobs"][0]["observed_at"],STAMP)
    def test_failure_preserves_evidence_not_fresh(self):
        old=result()
        attempt=dict(old,status="blocked",checked_at="2026-12-06T13:00:00+00:00")
        f=m.overlay(facility(),row(attempt,old),set(),NOW)
        self.assertEqual(f["map_evidence_state"],"needs_review")
        self.assertEqual(f["jobs"][0]["evidence_state"],"needs_review")
        self.assertFalse(f["jobs"][0]["last_observation_positive"])
        self.assertEqual(f["jobs"][0]["observed_at"],STAMP)
    def test_explicit_closure_not_positive(self):
        r=result("recruitment_found","historical_or_closed")
        f=m.overlay(facility(),row(r,r),set(),NOW)
        self.assertEqual(f["jobs"][0]["evidence_state"],"historical_or_closed")
        self.assertFalse(f["jobs"][0]["last_observation_positive"])
        self.assertNotEqual(f["map_evidence_state"],"recent_positive_candidate")
    def test_old_candidate_on_unvisited_page_remains_stale(self):
        f=facility()
        f["jobs"]=[{"url":"https://example.com/other","anchor":"old","evidence_state":"recent_positive_candidate"}]
        r=result("not_found")
        r["recruitment_pages"]=[]
        f=m.overlay(f,row(r,r),set(),NOW)
        self.assertEqual(f["jobs"][0]["evidence_state"],"stale_candidate")
        self.assertEqual(f["map_evidence_state"],"needs_review")
    def test_checkpoint_never_discards_previous_observation_on_block(self):
        calls=[]
        def api(*args): calls.append(args)
        r=result()
        a=dict(r,status="blocked")
        m.checkpoint(api,facility(),a,{"observation":r},"test")
        self.assertEqual(calls[0][2][0]["observation"],r)
        self.assertEqual(calls[0][2][0]["attempt"]["status"],"blocked")
    def test_previous_unvisited_observation_remains_stale(self):
        calls=[]
        old=result()
        newer=dict(result("not_found"),recruitment_pages=[])
        m.checkpoint(lambda *args: calls.append(args),facility(),newer,{"observation":old},"test")
        stored=calls[0][2][0]
        self.assertTrue(stored["observation"]["recruitment_pages"][0]["refresh_retained"])
        f=m.overlay(facility(),stored,set(),NOW)
        self.assertEqual(f["jobs"][0]["evidence_state"],"stale_candidate")
        self.assertEqual(f["map_evidence_state"],"needs_review")
    def test_scope_uncertain_never_positive(self):
        r=result()
        r["recruitment_pages"][0]["facility_name_match"]=None
        f=m.overlay(facility(),row(r,r),set(),NOW)
        self.assertEqual(f["jobs"],[])
        self.assertEqual(f["map_evidence_state"],"needs_review")
    def test_no_observation_no_false_negative(self):
        r=result("error")
        f=m.overlay(facility(),row(r,None),set(),NOW)
        self.assertEqual(f["map_evidence_state"],"unknown_or_unavailable")
if __name__=="__main__":
    unittest.main()
