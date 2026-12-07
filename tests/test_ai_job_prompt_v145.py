import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from ai_job_prompt_v145 import validate, validate_job, refs, run, body, build_queue, IDS

def section(id="1",quotes=None):
    return {"id":id,"url":"https://example.org/recruit","heading":"医師募集","quotes":quotes or ["医師（常勤）","現在募集中","勤務地","みどり病院","内科"]}
def item(*sections):
    return {"facility_id":"test","facility_name":"みどり病院","observation_date":"2026-12-06","source_incomplete":False,"sections":list(sections)}
def job(**changes):
    return dict(dict(role="physician",role_refs=[0],specialty="内科",employment="常勤",status="open_wording",status_refs=[1],workplace="みどり病院",attribution="target_candidate",workplace_refs=[2,3],field_refs=[0,4]),**changes)
def answer(*jobs,id="1",kind="jobs"):
    return {"id":id,"kind":kind,"kind_refs":[0],"jobs":list(jobs)}
class V145Tests(unittest.TestCase):
    def test_exact_evidence(self):
        s=section();r=validate(item(s),{"sections":[answer(job())]})["sections"][0]["jobs"][0]
        self.assertEqual(r["status"],"open_wording")
        self.assertEqual(r["attribution"],"target_candidate")
        self.assertEqual(r["status_evidence"][0]["quote"],"現在募集中")
        self.assertFalse(r["verified_vacancy"])
    def test_bad_index(self):
        for bad in ([99],[-1],[True],[0,0],["1"],None):
            with self.assertRaises(ValueError):refs(bad,["x"])
    def test_invalid_quote_and_wrong_workplace(self):
        s=section();r=validate_job(item(s),s,job(workplace="別病院",specialty="外科"))
        self.assertIsNone(r["workplace"]);self.assertIsNone(r["specialty"])
        self.assertEqual(r["attribution"],"unknown")
    def test_other_workplace(self):
        s=section(quotes=["常勤医師","現在募集中","勤務地","永生病院","内科"])
        r=validate_job(item(s),s,job(workplace="永生病院",attribution="other_facility"))
        self.assertEqual(r["attribution"],"other_facility")
    def test_application_contact_not_location(self):
        s=section(quotes=["常勤医師","現在募集中","応募先","みどり病院","内科"])
        self.assertEqual(validate_job(item(s),s,job())["attribution"],"unknown")
    def test_conditional_not_closed(self):
        s=section(quotes=["常勤医師","採用者決定次第締切","勤務地","みどり病院","内科"])
        self.assertEqual(validate_job(item(s),s,job(status="conditional_open"))["status"],"conditional_open")
        self.assertEqual(validate_job(item(s),s,job(status="closed"))["status"],"unknown")
    def test_expired_not_start_date(self):
        s=section(quotes=["常勤医師","応募期限 令和8年8月3日","勤務地","みどり病院","内科"])
        self.assertEqual(validate_job(item(s),s,job(status="expired"))["status"],"expired")
        s["quotes"][1]="採用予定日 令和8年8月3日"
        self.assertEqual(validate_job(item(s),s,job(status="expired"))["status"],"unknown")
    def test_historical_not_future(self):
        s=section(quotes=["常勤医師","2022年9月現在、募集中","勤務地","みどり病院","内科"])
        self.assertEqual(validate_job(item(s),s,job(status="historical"))["status"],"historical")
        s["quotes"][1]="2027年1月現在、募集中"
        self.assertEqual(validate_job(item(s),s,job(status="historical"))["status"],"unknown")
    def test_distinct_employment(self):
        s=section(quotes=["常勤医師","現在募集中","勤務地","みどり病院","内科","非常勤医師","現在募集しておりません"])
        r=validate(item(s),{"sections":[answer(job(),job(role_refs=[5],employment="非常勤",status="closed",status_refs=[6],field_refs=[5,4]))]})
        self.assertEqual([x["status"] for x in r["sections"][0]["jobs"]],["open_wording","closed"])
    def test_nurse_only(self):
        s=section(quotes=["看護師募集","現在募集中"])
        r=validate(item(s),{"sections":[answer(kind="non_target")]})
        self.assertEqual(r["sections"][0]["kind"],"non_target")
        with self.assertRaises(ValueError):validate_job(item(s),s,job(workplace_refs=[],field_refs=[]))
    def test_missing_sections(self):
        r=validate(item(section(),section("2")),{"sections":[answer(job())]})
        self.assertEqual(r["error"],"missing_sections")
    def test_duplicate_sections(self):
        self.assertEqual(validate(item(section()),{"sections":[answer(job()),answer(job())]})["error"],"invalid_section_ids")
    def test_no_kind_evidence(self):
        r=validate(item(section()),{"sections":[{"id":"1","kind":"non_target","jobs":[]}]})
        self.assertEqual(r["sections"][0]["kind"],"unknown")
    def test_no_open_without_explicit_wording(self):
        s=section(quotes=["医師募集","給与 応相談","勤務地","みどり病院","内科"])
        self.assertEqual(validate_job(item(s),s,job())["status"],"unknown")
    def test_queue_rejects_wrong_cohort(self):
        with self.assertRaises(ValueError):build_queue([],[])
    def test_cache_and_provider_limit(self):
        with TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            entry={"item":item(section()),"baseline":"unknown","original_sections":1}
            queue=[entry,dict(entry,item=dict(entry["item"],facility_id="test2"))]
            calls=[]
            def request(*_):
                calls.append(1)
                return {"sections":[answer(job())]},"1","5000"
            r=run(queue,"prompt","key",state,Path(tmp)/"s.json",2,True,requester=request,sleeper=lambda _:None,clock=lambda:1.)
            self.assertEqual(r["calls"],1);self.assertEqual(r["stop_reason"],"provider_daily_requests_low")
            r=run([entry],"prompt","key",state,Path(tmp)/"s.json",1,True,requester=request,sleeper=lambda _:None,clock=lambda:2.)
            self.assertEqual(r["calls"],0);self.assertEqual(r["cache_hits"],1)
            self.assertEqual(len(calls),1)
    def test_json_generation_failure_continues_without_retry(self):
        from urllib.error import HTTPError
        from io import BytesIO
        with TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            entry={"item":item(section()),"baseline":"unknown","original_sections":1}
            queue=[entry,dict(entry,item=dict(entry["item"],facility_id="test2"))]
            calls=[];waits=[]
            def request(*_):
                calls.append(1)
                if len(calls)==1:
                    raise HTTPError("https://example.org",400,"bad request",{},BytesIO(b'{"error":{"code":"json_validate_failed","type":"invalid_request_error"}}'))
                return {"sections":[answer(job())]},"100","6000"
            r=run(queue,"prompt","key",state,Path(tmp)/"s.json",2,True,requester=request,sleeper=waits.append,clock=lambda:1.)
            self.assertEqual(r["calls"],2)
            self.assertEqual(waits,[65])
            self.assertEqual(r["complete_responses"],1)
            self.assertEqual(r["remaining_incomplete"],1)
            self.assertEqual(r["response_errors"],{"json_generation_failed":1})
            self.assertEqual(len(state["usage"]),2)
            self.assertEqual(len(state["entries"]),1)
            self.assertIsNone(r["stop_reason"])
    def test_other_http400_still_stops(self):
        from urllib.error import HTTPError
        from io import BytesIO
        with TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            entry={"item":item(section()),"baseline":"unknown","original_sections":1}
            def request(*_):
                raise HTTPError("https://example.org",400,"bad request",{},BytesIO(b'{"error":{"code":"invalid_request_error"}}'))
            r=run([entry,dict(entry,item=dict(entry["item"],facility_id="test2"))],"prompt","key",state,Path(tmp)/"s.json",2,True,requester=request,sleeper=lambda _:None)
            self.assertEqual(r["calls"],1)
            self.assertEqual(r["stop_reason"],"http_400")
            self.assertEqual(r["remaining_incomplete"],2)
if __name__=="__main__":unittest.main()
