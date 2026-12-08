import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from ai_section_prompt_v146 import validate, body, run, score, attribution, SCHEMA, ARMS, build_queue

def item(quotes=None,**changes):
    return dict({"facility_id":"test","facility_name":"医療法人社団青葉会　みどり病院","observation_date":"2026-12-06","source_incomplete":False,
            "section_id":"1","url":"https://example.org/recruit","heading":"医師募集",
            "evidence":[{"id":f"E{i+1:03d}","text":q} for i,q in enumerate(quotes or ["常勤医師募集","現在募集中","勤務地 | みどり病院","診療科 | 内科"])]},**changes)
def job(**changes):
    return dict(dict(role_ids=["E001"],status="open_wording",status_ids=["E002"],specialty="内科",
         employment="常勤",field_ids=["E001","E004"],workplace="みどり病院",workplace_ids=["E003"]),**changes)
def answer(*jobs,kind="jobs",ids=None):
    return {"kind":kind,"kind_ids":ids if ids is not None else ["E001"],"jobs":list(jobs)}
def first(i,j=None):
    return validate(i,answer(j or job()))["section"]["jobs"][0]
class Tests(unittest.TestCase):
    def test_same_prompt_different_settings(self):
        a=body(item(),"prompt","low2048");b=body(item(),"prompt","medium2048")
        self.assertEqual({k:v for k,v in a.items() if k!="reasoning_effort"},{k:v for k,v in b.items() if k!="reasoning_effort"})
        self.assertEqual(a["response_format"]["json_schema"]["schema"],SCHEMA)
        self.assertTrue(a["response_format"]["json_schema"]["strict"])
        for name,(effort,cap) in ARMS.items():
            r=body(item(),"prompt",name)
            self.assertEqual(r["reasoning_effort"],effort);self.assertEqual(r["max_completion_tokens"],cap)
    def test_supported_candidate(self):
        r=first(item())
        self.assertEqual(r["attribution"],"target_candidate");self.assertEqual(r["status"],"open_wording")
        self.assertEqual(r["employment"],"常勤");self.assertFalse(r["verified_vacancy"])
    def test_different_workplace(self):
        i=item(["常勤医師募集","現在募集中","勤務地 | 永生病院","内科"])
        r=first(i,job(workplace="永生病院"))
        self.assertEqual(r["attribution"],"other_facility")
    def test_split_workplace(self):
        i=item(["常勤医師募集","現在募集中","勤務地","みどり病院","内科"])
        r=first(i,job(workplace_ids=["E003","E004"],field_ids=["E001","E005"]))
        self.assertEqual(r["attribution"],"target_candidate")
    def test_contact_not_workplace(self):
        i=item(["常勤医師募集","現在募集中","応募先 | みどり病院","内科"])
        self.assertEqual(first(i)["attribution"],"unknown")
    def test_unrelated_name_not_workplace(self):
        i=item(["常勤医師募集","現在募集中","勤務地","東京都千代田区","応募先 | みどり病院","内科"])
        self.assertEqual(first(i,job(workplace_ids=["E003","E005"],field_ids=["E001","E006"]))["attribution"],"unknown")
    def test_bad_optional_reference_keeps_status(self):
        r=first(item(),job(field_ids=["E999"],workplace_ids=["E999"]))
        self.assertEqual(r["status"],"open_wording");self.assertEqual(r["attribution"],"unknown")
        self.assertIsNone(r["specialty"]);self.assertIn("field_bad_refs",r["issues"])
    def test_bad_role_ref_no_candidate(self):
        r=validate(item(),answer(job(role_ids=["E999"])))["section"]
        self.assertEqual(r["kind"],"unknown");self.assertFalse(r["jobs"])
    def test_closed_physician(self):
        i=item(["非常勤医師は現在募集しておりません"])
        r=first(i,job(status="closed",status_ids=["E001"],employment="非常勤",specialty="",field_ids=["E001"],workplace="",workplace_ids=[]))
        self.assertEqual(r["status"],"closed");self.assertEqual(r["employment"],"非常勤")
    def test_old_open_downgraded(self):
        i=item(["常勤医師募集","2022年9月現在、募集中","勤務地 | みどり病院","内科"])
        self.assertEqual(first(i)["status"],"unknown")
        self.assertEqual(first(i,job(status="historical"))["status"],"historical")
    def test_future_start_not_old(self):
        i=item(["常勤医師募集","現在募集中（2027年1月以降勤務可能）","勤務地 | みどり病院","内科"])
        self.assertEqual(first(i)["status"],"open_wording")
    def test_deadline_and_conditions(self):
        i=item(["常勤医師募集","応募期限 | 令和8年8月3日","勤務地 | みどり病院","内科"])
        self.assertEqual(first(i,job(status="expired"))["status"],"expired")
        i=item(["常勤医師募集","採用者決定次第締切","勤務地 | みどり病院","内科"])
        self.assertEqual(first(i,job(status="conditional_open"))["status"],"conditional_open")
    def test_requirements_needs_fields(self):
        i=item(["常勤医師募集","給与 | 応相談","勤務地 | みどり病院","内科"])
        self.assertEqual(first(i,job(status="requirements_only"))["status"],"requirements_only")
        self.assertEqual(first(i,job(status="requirements_only",status_ids=["E001"]))["status"],"unknown")
    def test_context_no_jobs(self):
        r=validate(item(["医師インタビュー"]),answer(kind="context"))["section"]
        self.assertEqual(r["kind"],"context");self.assertEqual(r["jobs"],[])
    def test_malformed_schema(self):
        self.assertEqual(validate(item(),{"kind":[],"jobs":[]})["error"],"invalid_schema")
        self.assertEqual(validate(item(),answer(kind="jobs"))["error"],"invalid_kind")
    def test_queue_strict_cohort(self):
        with self.assertRaises(ValueError):build_queue([])
    def test_cache_and_distinct_arms(self):
        with TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]};path=Path(tmp)/"s.json";calls=[]
            def request(b,k):
                calls.append(b["reasoning_effort"]);return answer(job()),"100","5000"
            for arm in ["low2048","low2048","medium2048"]:
                r=run([item()],"prompt",arm,"key",state,path,1,True,requester=request,clock=lambda:1.)
                self.assertEqual(r["complete_responses"],1)
            self.assertEqual(calls,["low","medium"])
    def test_json_failure_continues(self):
        from urllib.error import HTTPError
        from io import BytesIO
        with TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]};calls=[];waits=[]
            def request(*_):
                calls.append(1)
                if len(calls)==1:raise HTTPError("https://example.org",400,"bad",{},BytesIO(b'{"error":{"code":"json_validate_failed"}}'))
                return answer(job()),"100","5000"
            r=run([item(),item(facility_id="test2")],"prompt","low2048","key",state,Path(tmp)/"s.json",2,True,requester=request,sleeper=waits.append,clock=lambda:1.)
            self.assertEqual(r["response_errors"],{"json_generation_failed":1})
            self.assertEqual(r["complete_responses"],1);self.assertEqual(waits,[65])
    def test_other_400_stops(self):
        from urllib.error import HTTPError
        from io import BytesIO
        with TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            def request(*_):raise HTTPError("https://example.org",400,"bad",{},BytesIO(b'{"error":{"code":"invalid_request_error"}}'))
            r=run([item(),item(facility_id="test2")],"prompt","low2048","key",state,Path(tmp)/"s.json",2,True,requester=request)
            self.assertEqual(r["calls"],1);self.assertEqual(r["stop_reason"],"http_400")
if __name__=="__main__":unittest.main()
