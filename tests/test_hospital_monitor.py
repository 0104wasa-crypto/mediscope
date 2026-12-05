import unittest,copy
from datetime import datetime,timezone
from hospital_monitor import canonical,changes,digest,update,fail,reserve,flush_events,TABLE,EVENTS,BUDGET

NOW=datetime(2026,12,5,tzinfo=timezone.utc)
def page(status="live_positive_candidate",pay="10万円"):
    return {"status":status,"blocks":[{"status":"live_positive_candidate","anchor":"非常勤医師募集","fields":{"pay":[{"value":pay,"quote":"給与："+pay}]}}] if status=="live_positive_candidate" else [],"closure_quotes":["医師募集終了"] if status=="historical_or_closed" else []}
class MonitorTests(unittest.TestCase):
    def test_semantic_noise(self):
        p=page(); q=copy.deepcopy(p); q["checked_at"]="later"; q["blocks"][0]["fields"]["pay"][0]["quote"]="変更した表記"
        self.assertEqual(canonical(p),canonical(q))
        self.assertIsNone(changes(canonical(p),canonical(q)))
    def test_transitions(self):
        a=canonical(page()); b=canonical(page(pay="12万円")); c=canonical(page("historical_or_closed")); d=canonical(page("no_evidence"))
        self.assertEqual(changes(a,b),"conditions_changed")
        self.assertEqual(changes(a,c),"closure_candidate")
        self.assertEqual(changes(a,d),"needs_review")
        self.assertEqual(changes(d,a),"new_candidate")
    def test_duplicate_jobs(self):
        p=page(); p["blocks"]*=2
        self.assertEqual(len(canonical(p)["jobs"]),1)
    def test_failure_preserves_baseline(self):
        b=canonical(page()); row={"target_id":"x","baseline":b,"events":[]}
        writes=[]
        fail(lambda t,p,b:writes.extend(b),row,"HTTP 429",NOW,True)
        self.assertEqual(writes[0]["baseline"],b)
        self.assertEqual(writes[0]["health"],"paused")
    def test_outbox_recovery(self):
        b=canonical(page()); row={"target_id":"x","facility_id":"f","url":"https://example.org/recruit","priority":1,"baseline":b,"baseline_hash":digest(b),"last_checked_at":NOW.isoformat(),"events":[]}
        state={}; events={}; crash=[True]
        def api(t,p=None,body=None):
            if t==TABLE: state.update(body[0])
            elif t==EVENTS and body:
                if crash[0]: raise RuntimeError("interrupted")
                events[body[0]["event_id"]]=body[0]
            elif t==EVENTS: return [events[p["event_id"][3:]]] if p["event_id"][3:] in events else []
        with self.assertRaises(RuntimeError): update(api,row,canonical(page(pay="12万円")),page(pay="12万円"),NOW)
        self.assertEqual(len(state["events"]),1)
        crash[0]=False
        flush_events(api,dict(state)); self.assertEqual(len(events),1); self.assertEqual(state["events"],[])
    def test_budget(self):
        rows=[{"run_id":"x","minutes":10} for _ in range(61)]
        def api(t,p,body=None):
            if body: rows.extend(body)
            else: return rows
        self.assertTrue(reserve(api,"y",10,lambda:NOW))
        self.assertFalse(reserve(api,"z",10,lambda:NOW))
        self.assertFalse(reserve(api,"y",1,lambda:NOW))
