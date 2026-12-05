import unittest,time,threading,tempfile,csv
from unittest.mock import patch
from clinic_rollout import run,execute_batch,HostLocks,export_missing
import clinic_discovery as c

def row(i,url=None):
    return {"facility_id":"clinic:"+str(i),"input_url":url or "https://example"+str(i)+".org/","priority":1,"prefecture":"東京都","queue_order":i,"facilities":{"facility_type":"clinic"}}
def result(q):
    return {"facility_id":q["facility_id"],"status":"not_found","requests":1}
class RolloutTests(unittest.TestCase):
    def test_all_batches_until_empty(self):
        rows=[row(i) for i in range(1,202)]
        writes=[]; queries=[]
        def api(table,params,body=None):
            if body:
                writes.extend(body)
                for v in body: rows[:]=[r for r in rows if r["facility_id"]!=v["facility_id"]]
            else:
                queries.append(params)
                return rows[:params["limit"]]
        with patch.object(c,"denied_hosts",return_value=set()):
            s=run(api,30,"x",processor=lambda a,q,d,t:result(q),clock=lambda:0)
        self.assertEqual(s,{"saved":201,"batches":3,"stop_reason":"all_url_candidates_processed"})
        self.assertEqual(len({r["facility_id"] for r in writes}),201)
        self.assertTrue(all("priority" not in q and "prefecture" not in q for q in queries))
        self.assertTrue(all(r["queue_order"] and r["input_url"] for r in writes))
    def test_same_host_serialized(self):
        rows=[row(1,"https://example.org/a"),row(2,"https://www.example.org/b"),row(3,"https://other.org/c")]
        active=set(); guard=threading.Lock(); writes=[]
        from hospital_live_review import host
        def processor(api,q,denied,deadline):
            h=host(q["input_url"])
            with guard:
                self.assertNotIn(h,active); active.add(h)
            time.sleep(.02)
            with guard: active.remove(h)
            return result(q)
        n=execute_batch(lambda t,p,b:writes.extend(b),rows,set(),100,"x",HostLocks(),3,processor,lambda:0)
        self.assertEqual(n,3)
    def test_deadline_stops_before_network(self):
        with patch.object(c,"denied_hosts",return_value=set()),patch.object(c,"pending") as pending:
            ticks=iter([0,1000])
            s=run(None,15,"x",clock=lambda:next(ticks))
        pending.assert_not_called()
        self.assertEqual(s["stop_reason"],"time_budget")
    def test_missing_export_preserves_manual_status(self):
        a={"facility_id":"clinic:x","prefecture":"東京都","input_url":None,"official_status":"missing_url","facilities":{"name":"テスト診療所","address":"東京都","phone":None}}
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(export_missing(lambda *args:[a],d),1)
            with open(d+"/missing_official_urls.csv",encoding="utf-8-sig") as f: rows=list(csv.DictReader(f))
            self.assertEqual(rows[0]["official_status"],"missing_url")
            self.assertEqual(rows[0]["master_url"],"")
            self.assertIn("テスト診療所",rows[0]["manual_search_text"])
    def test_completed_checkpoints_survive_failure(self):
        rows=[row(1),row(2)]
        writes=[]
        def processor(api,q,d,t):
            if q["facility_id"]=="clinic:2": 
                time.sleep(.03)
                raise RuntimeError("unexpected")
            return result(q)
        with self.assertRaises(RuntimeError):
            execute_batch(lambda t,p,b:writes.extend(b),rows,set(),100,"x",HostLocks(),2,processor,lambda:0)
        self.assertEqual([r["facility_id"] for r in writes],["clinic:1"])
