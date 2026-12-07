import unittest
from ai_review_v14 import validate, build_queue, request_body, run
import tempfile
from pathlib import Path

def section(**kw):
    return dict({"id":"1","url":"https://example.org/recruit","heading":"医師募集","role_hint":"physician","status_hint":"positive_wording_unverified","identity_hint":"requires_facility_specific_review","quotes":["医師募集","現在募集中","勤務地：みどり病院"]},**kw)
def item(*sections):
    return dict(facility_id="test",facility_name="みどり病院",baseline="physician_section_observed_unverified",sections=list(sections),source_incomplete=False)
def answer(**kw):
    return dict({"id":"1","status":"active_wording","attribution":"facility_specific","quote":"現在募集中","facility_quote":"勤務地：みどり病院"},**kw)
class V14Tests(unittest.TestCase):
    def test_positive_unverified(self):
        r=validate(item(section()),{"sections":[answer()]})
        self.assertEqual(r["status"],"physician_positive_wording_unverified")
        self.assertFalse(r["verified_vacancy"])
    def test_fabricated_quote(self):
        r=validate(item(section()),{"sections":[answer(quote="随時募集中")]})
        self.assertEqual(r["status"],"unknown")
    def test_cross_section_quote(self):
        r=validate(item(section(quotes=["医師募集"]),section(id="2")),{"sections":[answer(),answer(id="2")]})
        self.assertEqual(r["sections"][0]["status"],"unknown")
    def test_footer_name_not_scope(self):
        r=validate(item(section(quotes=["現在募集中","みどり病院"])),{"sections":[answer(facility_quote="みどり病院")]})
        self.assertEqual(r["sections"][0]["attribution"],"unknown")
    def test_other_role_not_active(self):
        self.assertEqual(validate(item(section(role_hint="other",heading="看護師募集")),{"sections":[answer()]})["status"],"unknown")
    def test_historical_conflict(self):
        r=validate(item(section(status_hint="mixed_status")),{"sections":[answer()]})
        self.assertEqual(r["status"],"conflicting_physician_evidence")
    def test_requirements_not_active(self):
        r=validate(item(section()),{"sections":[answer(status="requirements_only",quote="医師募集")]})
        self.assertEqual(r["status"],"physician_requirements_unverified")
    def test_missing_section(self):
        r=validate(item(section(),section(id="2")),{"sections":[answer()]})
        self.assertEqual(r["reason"],"missing_sections")
    def test_duplicate_section(self):
        r=validate(item(section()),{"sections":[answer(),answer()]})
        self.assertEqual(r["reason"],"invalid_section_ids")
    def test_invalid_type(self):
        self.assertEqual(validate(item(section()),{"sections":[answer(status=[])]})["status"],"unknown")
    def test_non_target_not_no_vacancy(self):
        r=validate(item(section()),{"sections":[answer(status="profile_or_navigation",attribution="unknown",quote="医師募集")]})
        self.assertEqual(r["status"],"non_target_evidence_observed")
        self.assertFalse(r["verified_vacancy"])
    def test_no_retry_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"state.json"; state={"version":"0.7.1","entries":{},"usage":[]}
            calls=[]
            def request(body,key):
                calls.append(1)
                return {"sections":[answer()]}, "100", "100000"
            q=[item(section())]
            r=run(q,"test",1,state,path,requester=request,sleeper=lambda _:None,clock=lambda:1.0)
            self.assertEqual(r["calls"],1)
            r=run(q,"test",1,state,path,requester=request,sleeper=lambda _:None,clock=lambda:2.0)
            self.assertEqual(r["calls"],0)
            self.assertEqual(len(calls),1)
    def test_no_rate_headers_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            s={"version":"0.7.1","entries":{},"usage":[]}
            r=run([item(section())],"test",1,s,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},None,None),sleeper=lambda _:None)
            self.assertEqual(r["stop_reason"],"rate_headers_missing")
    def test_queue_mismatch(self):
        with self.assertRaises(ValueError):build_queue([],{},["test"])
    def test_nurse_closure_not_physician_conflict(self):
        n=section(id="2",heading="看護師募集",role_hint="other",status_hint="closed_or_historical",quotes=["看護師募集","現在募集しておりません"])
        r=validate(item(section(),n),{"sections":[answer(),answer(id="2",status="historical_or_closed",quote="現在募集しておりません",attribution="unknown")]})
        self.assertEqual(r["status"],"physician_positive_wording_unverified")
        self.assertEqual(r["sections"][1]["status"],"historical_or_closed")
    def test_only_other_role_closure(self):
        n=section(heading="看護師募集",role_hint="other",status_hint="closed_or_historical",quotes=["現在募集しておりません"])
        r=validate(item(n),{"sections":[answer(status="historical_or_closed",quote="現在募集しておりません",attribution="unknown")]})
        self.assertEqual(r["status"],"non_target_evidence_observed")
    def test_physician_closure_still_conflict(self):
        n=section(id="2",heading="非常勤医師募集",status_hint="closed_or_historical",quotes=["非常勤医師募集","現在募集しておりません"])
        r=validate(item(section(),n),{"sections":[answer(),answer(id="2",status="historical_or_closed",quote="現在募集しておりません",attribution="unknown")]})
        self.assertEqual(r["status"],"conflicting_physician_evidence")
    def test_low_minute_tokens_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            queue=[item(section()),dict(item(section()),facility_id="test2")]
            waits=[]
            r=run(queue,"test",2,state,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},"100","3000"),sleeper=waits.append)
            self.assertEqual(r["calls"],2)
            self.assertEqual(waits,[65])
            self.assertEqual(r["low_minute_token_readings"],2)
            self.assertIsNone(r["stop_reason"])
    def test_daily_remaining_still_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            queue=[item(section()),dict(item(section()),facility_id="test2")]
            waits=[]
            r=run(queue,"test",2,state,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},"1","8000"),sleeper=waits.append)
            self.assertEqual(r["calls"],1)
            self.assertEqual(waits,[])
            self.assertEqual(r["stop_reason"],"provider_daily_requests_low")
    def test_invalid_negative_remaining(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            r=run([item(section())],"test",1,state,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},"100","-1"),sleeper=lambda _:None)
            self.assertEqual(r["stop_reason"],"invalid_rate_headers")
    def test_rate_limit_error_not_retried(self):
        from urllib.error import HTTPError
        from io import BytesIO
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            calls=[]
            def request(*_):
                calls.append(1)
                raise HTTPError("https://example.org",429,"rate limit",{},BytesIO(b"{}"))
            r=run([item(section()),dict(item(section()),facility_id="test2")],"test",2,state,Path(tmp)/"state.json",requester=request,sleeper=lambda _:None)
            self.assertEqual(len(calls),1)
            self.assertEqual(r["stop_reason"],"http_429")
            self.assertEqual(len(state["usage"]),1)
    def test_default_rolling_token_cap_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[{"time":1.0,"charge":160000}]}
            r=run([item(section())],"test",1,state,Path(tmp)/"state.json",requester=lambda *_:self.fail("unexpected API call"),clock=lambda:2.0)
            self.assertEqual(r["calls"],0)
            self.assertEqual(r["stop_reason"],"rolling_daily_budget")
    def test_explicit_override_preserves_usage_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[{"time":1.0,"charge":160000}]}
            r=run([item(section())],"test",1,state,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},"100","8000"),clock=lambda:2.0,override_local_token_budget=True)
            self.assertEqual(r["calls"],1)
            self.assertTrue(r["override_local_token_budget"])
            self.assertEqual(len(state["usage"]),2)
            self.assertGreater(sum(x["charge"] for x in state["usage"]),160000)
    def test_override_does_not_bypass_provider_daily_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            state={"version":"0.7.1","entries":{},"usage":[]}
            r=run([item(section()),dict(item(section()),facility_id="test2")],"test",2,state,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},"1","8000"),sleeper=lambda _:None,override_local_token_budget=True)
            self.assertEqual(r["calls"],1)
            self.assertEqual(r["stop_reason"],"provider_daily_requests_low")
    def test_override_waives_per_run_budget_only_when_requested(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            with patch("ai_review_v14.MAX_BUDGET",1):
                for override in (False,True):
                    state={"version":"0.7.1","entries":{},"usage":[]}
                    r=run([item(section())],"test",1,state,Path(tmp)/"state.json",requester=lambda *_:({"sections":[answer()]},"100","8000"),override_local_token_budget=override)
                    self.assertEqual(r["calls"],int(override))
                    self.assertEqual(r["stop_reason"],None if override else "run_budget_cap")
if __name__=="__main__":
    unittest.main()
