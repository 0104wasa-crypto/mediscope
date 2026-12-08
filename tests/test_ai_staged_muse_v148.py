import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from io import BytesIO
from ai_staged_muse_v148 import run, prompts, body, validate_facts, PROMPT, STAGES

def item(fid="test",sid="1"):
    return {"facility_id":fid,"facility_name":"みどり病院","section_id":sid,"url":"https://example.org/recruit",
            "heading":"非常勤医師募集","observation_date":"2026-12-06","source_order_verified":True,"source_incomplete":False,
            "evidence":[{"id":"E001","text":"非常勤医師募集"},{"id":"E002","text":"現在募集中"},{"id":"E003","text":"勤務地：みどり病院"}]}
def facts():
    return {"kind":"jobs","kind_ids":["E001"],"jobs":[{"role_ids":["E001"],"recruitment_ids":["E002"],"date_ids":[],"condition_ids":["E001"],"workplace_ids":["E003"]}]}
def verdict(status="open_wording"):
    return {"kind":"jobs","kind_ids":["E001"],"jobs":[{"role_ids":["E001"],"status":status,"status_ids":["E002"],"specialty":"","employment":"非常勤","field_ids":["E001"],"workplace":"みどり病院","workplace_ids":["E003"]}]}
class StagedTests(unittest.TestCase):
    def setUp(self):
        self.p=prompts(PROMPT.read_text(encoding="utf-8"))
        self.state={"version":"0.7.1","entries":{},"usage":[]}
    def test_prompts_separated(self):
        self.assertEqual(set(self.p),set(STAGES))
        self.assertNotIn("conditional_open=",self.p["extract"])
        self.assertIn("conditional_open=",self.p["audit"])
    def test_payloads(self):
        prev={"extract":{"raw_answer":facts()},"judge":{"raw_answer":verdict()}}
        for stage,keys in [("extract",{"source"}),("judge",{"source","extracted_facts"}),("audit",{"source","extracted_facts","draft_judgment"})]:
            b=body(item(),stage,self.p,prev)
            self.assertEqual(set(json.loads(b["messages"][1]["content"])),keys)
            self.assertEqual(b["reasoning_effort"],"low")
            self.assertEqual(b["max_completion_tokens"],2048)
    def test_facts_unknown_id(self):
        f=facts();f["jobs"][0]["date_ids"]=["E999"]
        self.assertIn("error",validate_facts(item(),f))
    def test_facts_missing_role(self):
        f=facts();f["jobs"][0]["role_ids"]=[]
        self.assertIn("error",validate_facts(item(),f))
    def test_facts_non_target(self):
        self.assertNotIn("error",validate_facts(item(),{"kind":"non_target","kind_ids":["E001"],"jobs":[]}))
    def test_resume_only_missing_stage(self):
        calls=[]
        def request(b,k):
            stage=b["response_format"]["json_schema"]["name"].split("_")[-1]
            calls.append(stage)
            return (facts() if stage=="extract" else verdict()),"100","5000"
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"s.json"
            r=run([item()],self.p,"k",self.state,path,2,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(r["stop_reason"],"call_cap")
            self.assertEqual(r["stage_counts"]["judge"]["complete"],1)
            self.assertEqual(r["complete_final_sections"],0)
            r=run([item()],self.p,"k",self.state,path,1,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(calls,["extract","judge","audit"])
            self.assertEqual(r["cache_hits"],2)
            self.assertEqual(r["complete_final_sections"],1)
            self.assertEqual(r["final_attributions"],{"target_candidate":1})
    def test_invalid_json_isolated(self):
        count=[]
        def request(b,k):
            count.append(1)
            if len(count)==1:raise HTTPError("https://example.org",400,"bad",{},BytesIO(b'{"error":{"code":"json_validate_failed"}}'))
            return (facts() if b["response_format"]["json_schema"]["name"].endswith("extract") else verdict()),"100","5000"
        with TemporaryDirectory() as tmp:
            r=run([item(),item("test2")],self.p,"k",self.state,Path(tmp)/"s.json",5,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(r["calls"],4)
            self.assertEqual(r["stage_counts"]["extract"]["errors"],{"json_generation_failed":1})
            self.assertEqual(r["complete_final_sections"],1)
    def test_http429_stops(self):
        def request(b,k):raise HTTPError("https://example.org",429,"rate",{},BytesIO(b'{"error":{"code":"rate_limit_exceeded"}}'))
        with TemporaryDirectory() as tmp:
            r=run([item(),item("test2")],self.p,"k",self.state,Path(tmp)/"s.json",5,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(r["calls"],1)
            self.assertEqual(r["stop_reason"],"http_429")
    def test_bad_facts_block_following_calls(self):
        def request(b,k):return {"kind":"jobs","kind_ids":[],"jobs":[]},"100","5000"
        with TemporaryDirectory() as tmp:
            r=run([item()],self.p,"k",self.state,Path(tmp)/"s.json",5,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(r["calls"],1)
            self.assertEqual(r["stage_counts"]["extract"]["complete"],0)
            self.assertEqual(r["stage_counts"]["judge"]["complete"],0)
    def test_pacing_and_missing_headers(self):
        waits=[]
        def request(b,k):return facts(),None,None
        with TemporaryDirectory() as tmp:
            r=run([item()],self.p,"k",self.state,Path(tmp)/"s.json",5,True,requester=request,sleeper=waits.append,clock=lambda:1.)
            self.assertEqual(r["stop_reason"],"rate_headers_missing")
            self.assertEqual(r["calls"],1)
            self.assertEqual(waits,[])
    def test_local_call_extension_is_explicit_and_bounded(self):
        self.state["usage"]=[{"time":1.0,"charge":1} for _ in range(100)]
        def request(b,k):
            return facts(),"952","6000"
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"s.json"
            r=run([item()],self.p,"k",self.state,path,1,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(r["calls"],0)
            self.assertEqual(r["stop_reason"],"rolling_daily_budget")
            r=run([item()],self.p,"k",self.state,path,1,True,requester=request,sleeper=lambda _:None,clock=lambda:1.,extend_local_call_cap=True)
            self.assertEqual(r["calls"],1)
            self.assertEqual(r["local_rolling_call_cap"],120)
            self.assertEqual(r["local_rolling_calls_used"],101)
            self.state["usage"]=[{"time":1.0,"charge":1} for _ in range(120)]
            self.state["entries"]={}
            r=run([item()],self.p,"k",self.state,path,1,True,requester=request,sleeper=lambda _:None,clock=lambda:1.,extend_local_call_cap=True)
            self.assertEqual(r["calls"],0)
            self.assertEqual(r["stop_reason"],"rolling_daily_budget")
if __name__=="__main__":unittest.main()
