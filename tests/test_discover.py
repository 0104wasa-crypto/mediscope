import unittest
from discover import Page, links, doctor_evidence, classify_doctor, same_org
from job_classifier import page_evidence, integrate
class DiscoveryTests(unittest.TestCase):
    def test_links(self):
        p=Page('<a href="/recruit">採用情報</a><a href="/access">アクセス</a><a href="/doctor">医師募集</a>')
        self.assertEqual(links(p,"https://example.org/"),["https://example.org/doctor","https://example.org/recruit"])
    def test_doctor(self):
        self.assertTrue(doctor_evidence("非常勤医師募集 水曜日"))
        self.assertFalse(doctor_evidence("看護師募集 医療事務募集"))
        self.assertFalse(doctor_evidence("歯科医師募集"))
    def test_image_link(self):
        self.assertEqual(links(Page('<a href="/a"><img alt="採用情報"></a>'),"https://example.org/"),["https://example.org/a"])

    def test_navigation_not_evidence(self):
        p=Page('<nav><a href="/doctor">医師紹介</a><a href="/recruit">採用情報</a></nav><main><p>診療案内</p></main>')
        self.assertFalse(doctor_evidence(p.text))
        self.assertIn("https://example.org/recruit",links(p,"https://example.org/"))
    def test_historical(self):
        self.assertEqual(classify_doctor("2018年度の常勤医師を募集しています。")[0],"historical_or_closed")
        self.assertEqual(classify_doctor("医師募集は終了しました")[0],"historical_or_closed")
    def test_false_positive(self):
        self.assertFalse(doctor_evidence("精神科経験豊富な医師しか採用しておりません"))
        self.assertFalse(doctor_evidence("医師紹介\n求人情報"))
    def test_group(self):
        self.assertTrue(same_org("https://www.example.com/a","https://recruit.example.com/b"))
        self.assertFalse(same_org("https://example.com","https://other.com"))
    def test_robots_redirect_and_deny(self):
        from unittest.mock import patch
        import discover
        discover.ROBOTS.clear()
        with patch("discover.safe_url",side_effect=lambda u: __import__("urllib.parse",fromlist=["urlsplit"]).urlsplit(u)), patch("discover.raw_get",side_effect=[(301,{"Location":"/robot-rules.txt"},b""),(200,{},b"User-agent: *\nDisallow: /private\n")]):
            self.assertTrue(discover.allowed("https://test.example.org/public"))
            with self.assertRaisesRegex(PermissionError,"robots_disallow"):
                discover.allowed("https://test.example.org/private")
        discover.ROBOTS.clear()


    def test_filled(self):
        self.assertEqual(classify_doctor("医師求人情報\n只今、医師は充足しております。")[0],"historical_or_closed")
    def test_table(self):
        page=Page("<main><h1>採用情報</h1><table><tr><th>医師</th><td>常勤</td><td>整形外科</td></tr></table></main>")
        self.assertEqual(classify_doctor(page.text,url="https://example.org/recruit")[0],"doctor_candidate")
    def test_inquiry(self):
        self.assertEqual(classify_doctor("医師の求人は直接お問い合わせ下さい。")[0],"manual_review")
    def test_url_normalization(self):
        from discover import normalize_url
        self.assertEqual(normalize_url("https://www.flower-clinic .com/求人案内"),"https://www.flower-clinic.com/%E6%B1%82%E4%BA%BA%E6%A1%88%E5%86%85")
    def test_japanese_url_and_doctor_link(self):
        p=Page('<a href="/%E6%B1%82%E4%BA%BA/">求人</a><a href="/doctor.html">医師</a>')
        self.assertIn("https://example.org/doctor.html",links(p,"https://example.org/recruit/"))
    def test_non_job_context(self):
        self.assertFalse(doctor_evidence("常勤医師\n外来診療\n診療時間"))


    def test_cross_page_closed_wins(self):
        a=page_evidence("医師求人情報はこちら","https://example.org/recruit/")
        b=page_evidence("只今、医師は充足しております。","https://example.org/recruit/doctor")
        self.assertEqual(integrate([a,b])["decision"],"excluded")
    def test_conflict_review(self):
        a=page_evidence("非常勤医師を募集しています","https://example.org/recruit/")
        b=page_evidence("医師は充足しております。","https://example.org/recruit/doctor")
        self.assertEqual(integrate([a,b])["decision"],"needs_review")
    def test_profiles(self):
        for s in ["常勤の院長の他は非常勤医として診療をしています。","国立精神・神経医療研究センター 非常勤医師","医師との連携の良さを生かした訪問看護"]:
            self.assertEqual(page_evidence(s,"https://example.org/staff/")["page_decision"],"excluded")
    def test_bare_role(self):
        self.assertEqual(page_evidence("医師","https://example.org/recruit/")["page_decision"],"review")
    def test_active_group_review(self):
        p=page_evidence("非常勤医師を募集しています","https://example.org/recruit/")
        self.assertEqual(integrate([p])["decision"],"active_candidate")
        p["scope"]="group_or_facility_unverified"
        self.assertEqual(integrate([p])["decision"],"needs_review")
    def test_incomplete(self):
        self.assertEqual(integrate([],True)["decision"],"needs_review")


    def test_irrelevant_failure_does_not_veto(self):
        p=page_evidence("非常勤医師を募集しています","https://example.org/recruit/doctor")
        self.assertEqual(integrate([p],True,False)["decision"],"active_candidate")
        self.assertEqual(integrate([p],True,True)["review_type"],"promising")
    def test_review_types(self):
        self.assertEqual(integrate([],True)["review_type"],"unavailable")
        p=page_evidence("医師","https://example.org/recruit/")
        self.assertEqual(integrate([p])["review_type"],"insufficient_evidence")
    def test_detail_priority(self):
        p=Page('<a href="/recruit/nurse">看護師募集</a><a href="/recruit/doctor">医師</a>')
        self.assertEqual(links(p,"https://example.org/recruit/")[0],"https://example.org/recruit/doctor")


    def test_patient_reception_is_not_job_closure(self):
        p=page_evidence("担当医師 初診のみ 受付終了：10：30迄","https://example.org/")
        self.assertFalse(p["physician_closure"])
        self.assertEqual(p["page_decision"],"excluded")
    def test_other_role_does_not_make_doctor_active(self):
        p=page_evidence("医師\n看護師\n募集職種：看護師\n給与 30万円\n勤務時間 9時","https://example.org/recruit/")
        self.assertNotEqual(p["page_decision"],"active")
    def test_mixed_role_list_is_review(self):
        p=page_evidence("看護師（パート）看護助手（パート）保育士（正職員）医師看護師医療事務","https://example.org/recruit/")
        self.assertEqual(p["page_decision"],"review")
    def test_physician_section_closure(self):
        p=page_evidence("医師\n募集を終了しました\n看護師\n募集中","https://example.org/recruit/")
        self.assertTrue(p["physician_closure"])
    def test_ai_evidence_validation(self):
        from hybrid_review import validate_response
        item={"pages":[{"url":"https://example.org/recruit","text":"非常勤医師を募集しています。"}]}
        answer={"status":"active","attribution":"facility_confirmed","url":"https://example.org/recruit","quote":"非常勤医師を募集しています。"}
        self.assertTrue(validate_response(item,answer)["requires_human_review"])
        answer["quote"]="存在しない証拠"
        self.assertEqual(validate_response(item,answer)["status"],"unknown")
    def test_ai_queue_excludes_unavailable(self):
        from hybrid_review import export_review_queue
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as d:
            rows=[{"facility_id":"a","name":"A"}]
            r={"facility_id":"a","job_decision":"needs_review","review_type":"unavailable","decision_reason":"missing","ai_context":[{"url":"https://example.org","text":"医師"}]}
            self.assertEqual(export_review_queue([r],rows,Path(d)/"queue.json"),[])


    def test_trainee_only(self):
        self.assertEqual(page_evidence("専攻医募集\n医師国家試験合格見込み\n応募資格\n給与","https://example.org/recruit/resident")["page_decision"],"excluded")
    def test_ai_attribution_requires_name(self):
        from groq_audit import validate_audit
        item={"facility_name":"A病院","pages":[{"url":"https://example.org/recruit","text":"B病院で非常勤医師を募集しています。"}]}
        a={"status":"active","attribution":"facility_confirmed","role":"general_physician","url":"https://example.org/recruit","quote":"非常勤医師を募集しています。","facility_quote":"B病院で非常勤医師を募集しています。"}
        self.assertEqual(validate_audit(item,a)["attribution"],"unknown")
    def test_ai_call_cap(self):
        from groq_audit import run_audit
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"needs_review","pages":[{"url":"https://example.org/recruit","text":"A病院で非常勤医師を募集しています。"}]}
        answer={"status":"active","attribution":"facility_confirmed","role":"general_physician","url":"https://example.org/recruit","quote":"非常勤医師を募集しています。","facility_quote":"A病院で非常勤医師を募集しています。"}
        r=run_audit([item,item],"fake",1,lambda b,k:(answer,"100","100000"),lambda n:None)
        self.assertEqual(r["calls"],1)
        self.assertEqual(r["results"][0]["experimental_decision"],"active_candidate")
    def test_ai_429_no_retry(self):
        from groq_audit import run_audit
        from urllib.error import HTTPError
        def reject(b,k): raise HTTPError("https://api.groq.com",429,"rate",{},None)
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"needs_review","pages":[{"url":"https://example.org/recruit","text":"医師募集"}]}
        r=run_audit([item,item],"fake",20,reject,lambda n:None)
        self.assertEqual(r["calls"],1)
        self.assertEqual(r["stop_reason"],"http_429")


    def test_safe_http_diagnostic(self):
        from groq_audit import safe_http_diagnostic
        from urllib.error import HTTPError
        from io import BytesIO
        import json
        body={"error":{"code":"model_permission_blocked_project","type":"permissions_error","message":"Enable model. PRIVATE_TOKEN_EXAMPLE"}}
        e=HTTPError("https://api.groq.com",403,"Forbidden",{},BytesIO(json.dumps(body).encode()))
        d=safe_http_diagnostic(e)
        self.assertEqual(d["category"],"model_permission")
        self.assertEqual(d["provider_code"],"model_permission_blocked_project")
        self.assertNotIn("PRIVATE_TOKEN_EXAMPLE",json.dumps(d))
    def test_diagnostic_rejects_arbitrary_fields(self):
        from groq_audit import safe_http_diagnostic
        from urllib.error import HTTPError
        from io import BytesIO
        import json
        e=HTTPError("https://api.groq.com",403,"Forbidden",{},BytesIO(b'{"error":{"code":"SECRET_EXAMPLE","type":"SECRET_EXAMPLE","message":"SECRET_EXAMPLE"}}'))
        d=safe_http_diagnostic(e)
        self.assertNotIn("SECRET_EXAMPLE",json.dumps(d))
        self.assertEqual(d["category"],"permission_denied_unspecified")
    def test_diagnostic_non_json(self):
        from groq_audit import safe_http_diagnostic
        from urllib.error import HTTPError
        from io import BytesIO
        e=HTTPError("https://api.groq.com",403,"Forbidden",{},BytesIO(b"<html>secret</html>"))
        self.assertEqual(safe_http_diagnostic(e)["category"],"non_json_or_unreadable_error")


    def test_official_sdk_transport(self):
        import json
        from unittest.mock import patch, MagicMock
        from groq_audit import request_once
        raw=MagicMock()
        raw.headers={"x-ratelimit-remaining-requests":"50","x-ratelimit-remaining-tokens":"20000"}
        raw.parse.return_value.choices[0].message.content='{"status":"unknown"}'
        with patch("groq.Groq") as factory:
            factory.return_value.__enter__.return_value.chat.completions.with_raw_response.create.return_value=raw
            result=request_once({"model":"openai/gpt-oss-20b","messages":[]},"fake-key")
            self.assertEqual(result,({"status":"unknown"},"50","20000"))
            self.assertEqual(factory.call_args.kwargs["max_retries"],0)
            self.assertEqual(factory.call_args.kwargs["base_url"],"https://api.groq.com")
    def test_official_sdk_403_safe(self):
        import httpx, groq, json
        from unittest.mock import patch
        from urllib.error import HTTPError
        from groq_audit import request_once, safe_http_diagnostic
        response=httpx.Response(403,request=httpx.Request("POST","https://api.groq.com/openai/v1/chat/completions"),json={"error":{"code":"model_permission_blocked_project","message":"SECRET_EXAMPLE"}})
        with patch("groq.Groq") as factory:
            factory.return_value.__enter__.return_value.chat.completions.with_raw_response.create.side_effect=groq.PermissionDeniedError("SECRET_EXAMPLE",response=response,body=None)
            with self.assertRaises(HTTPError) as caught:
                request_once({"model":"openai/gpt-oss-20b","messages":[]},"fake-key")
            d=safe_http_diagnostic(caught.exception)
            self.assertEqual(d["category"],"model_permission")
            self.assertNotIn("SECRET_EXAMPLE",json.dumps(d))


    def test_sdk_actual_request_paths(self):
        import httpx, groq
        from unittest.mock import patch
        from groq_audit import request_once, list_models, request_body
        paths=[]
        def handler(req):
            paths.append((req.method,req.url.host,req.url.path))
            if req.method=="GET":
                return httpx.Response(200,json={"object":"list","data":[{"id":"openai/gpt-oss-20b","object":"model","created":0,"owned_by":"OpenAI"}]})
            return httpx.Response(200,json={"id":"test","object":"chat.completion","created":0,"model":"openai/gpt-oss-20b","choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":"{\"status\":\"unknown\"}"}}]})
        real_client=httpx.Client
        class MockClient(real_client):
            def __init__(self,**kwargs):
                super().__init__(transport=httpx.MockTransport(handler),**kwargs)
        with patch("httpx.Client",MockClient):
            self.assertIn("openai/gpt-oss-20b",list_models("fake"))
            result=request_once(request_body({"facility_name":"A病院","pages":[]}),"fake")
            self.assertEqual(result[0]["status"],"unknown")
        self.assertEqual(paths,[("GET","api.groq.com","/openai/v1/models"),("POST","api.groq.com","/openai/v1/chat/completions")])


    def test_ai_json_failure_continues(self):
        from groq_audit import run_audit, request_body
        from urllib.error import HTTPError
        from io import BytesIO
        import json
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"active_candidate","pages":[{"url":"https://example.org/recruit","text":"A病院で非常勤医師を募集しています。"}]}
        answer={"status":"active","attribution":"facility_confirmed","role":"general_physician","url":"https://example.org/recruit","quote":"非常勤医師を募集しています。","facility_quote":"A病院で非常勤医師を募集しています。"}
        calls=[]; sleeps=[]
        def request(b,k):
            calls.append(b)
            if len(calls)==1:
                raise HTTPError("https://api.groq.com",400,"error",{},BytesIO(json.dumps({"error":{"code":"json_validate_failed","message":"SECRET_EXAMPLE"}}).encode()))
            return answer,"100","100000"
        result=run_audit([item,dict(item,facility_id="b")],"fake",20,request,sleeps.append)
        self.assertEqual(result["calls"],2)
        self.assertEqual(result["json_failures"],1)
        self.assertEqual(result["validated_count"],1)
        self.assertEqual(result["results"][0]["experimental_decision"],"needs_review")
        self.assertEqual(result["results"][0]["baseline_decision"],"active_candidate")
        self.assertEqual(result["results"][1]["experimental_decision"],"active_candidate")
        self.assertNotIn("SECRET_EXAMPLE",json.dumps(result))
        self.assertEqual(sleeps,[60])
        self.assertEqual(request_body(item)["max_completion_tokens"],2048)
    def test_ai_malformed_response_continues(self):
        from groq_audit import run_audit
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"active_candidate","pages":[{"url":"https://example.org/recruit","text":"医師募集"}]}
        r=run_audit([item,dict(item,facility_id="b")],"fake",20,lambda b,k:(None,"100","100000"),lambda n:None)
        self.assertEqual(r["calls"],2)
        self.assertEqual(r["json_failures"],2)
        self.assertTrue(all(x["experimental_decision"]=="needs_review" for x in r["results"]))
    def test_ai_fatal_errors_stop(self):
        from groq_audit import run_audit
        from urllib.error import HTTPError
        from io import BytesIO
        import json
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"needs_review","pages":[{"url":"https://example.org/recruit","text":"医師募集"}]}
        for status in (400,401,403,429):
            with self.subTest(status=status):
                def reject(b,k):
                    raise HTTPError("https://api.groq.com",status,"error",{},BytesIO(json.dumps({"error":{"code":"invalid_request_error"}}).encode()))
                r=run_audit([item,item],"fake",20,reject,lambda n:None)
                self.assertEqual(r["calls"],1)
                self.assertEqual(r["stop_reason"],"http_"+str(status))
    def test_ai_budget_and_low_quota(self):
        from groq_audit import run_audit, MAX_BUDGET
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"needs_review","pages":[{"url":"https://example.org/recruit","text":"医師募集"*240}]}
        r=run_audit([dict(item,facility_id=str(i)) for i in range(20)],"fake",20,lambda b,k:(None,"100","100000"),lambda n:None)
        self.assertLessEqual(r["estimated_budget_used"],MAX_BUDGET)
        self.assertEqual(r["stop_reason"],"budget_cap")
        r=run_audit([item,item],"fake",20,lambda b,k:(None,"1","100000"),lambda n:None)
        self.assertEqual(r["calls"],1)
        self.assertEqual(r["stop_reason"],"provider_remaining_low")


    def test_resume_cache_and_changed_content(self):
        from groq_audit import run_audit
        from audit_state import load_state
        from tempfile import TemporaryDirectory
        from pathlib import Path
        item={"facility_id":"a","facility_name":"A病院","baseline_decision":"needs_review","pages":[{"url":"https://example.org/recruit","text":"医師募集"}]}
        items=[item,dict(item,facility_id="b")]
        calls=[]
        def request(b,k):
            calls.append(b)
            return None,"100","100000"
        with TemporaryDirectory() as d:
            p=Path(d)/"state.json"
            r=run_audit(items,"fake",1,request,lambda n:None,load_state(p),p,lambda:100000)
            self.assertEqual(r["calls"],1)
            r=run_audit(items,"fake",1,request,lambda n:None,load_state(p),p,lambda:100001)
            self.assertEqual(r["cache_hits"],1)
            self.assertEqual(r["calls"],1)
            r=run_audit(items,"fake",1,request,lambda n:None,load_state(p),p,lambda:100002)
            self.assertEqual(r["cache_hits"],2)
            self.assertEqual(r["calls"],0)
            changed=dict(item,pages=[{"url":"https://example.org/recruit","text":"医師募集終了"}])
            r=run_audit([changed],"fake",1,request,lambda n:None,load_state(p),p,lambda:100003)
            self.assertEqual(r["calls"],1)
            self.assertEqual(r["cache_hits"],0)
    def test_rolling_budget_and_expiry(self):
        from audit_state import reserve,load_state,DAILY_BUDGET,prune,TTL
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as d:
            p=Path(d)/"state.json"; state=load_state(p)
            self.assertTrue(reserve(state,p,DAILY_BUDGET,100000))
            self.assertFalse(reserve(state,p,1,100001))
            self.assertTrue(reserve(state,p,1,186401))
            state["entries"]["x"]={"time":100000,"result":{}}
            prune(state,100000+TTL)
            self.assertEqual(state["entries"],{})
    def test_evidence_failure_categories(self):
        from audit_state import evidence_failure
        item={"pages":[{"url":"https://example.org/recruit","text":"非常勤医師を募集しています。"}]}
        raw={"status":"active","attribution":"facility_confirmed","url":"https://example.org/recruit","quote":"非常勤医師を募集しています。"}
        self.assertIsNone(evidence_failure(item,raw))
        self.assertEqual(evidence_failure(item,dict(raw,url="https://example.org/other")),"url_not_in_input")
        self.assertEqual(evidence_failure(item,dict(raw,quote="存在しない求人募集")),"quote_not_verbatim")
    def test_full_cohort_comparison(self):
        from audit_state import compare
        from tempfile import TemporaryDirectory
        from pathlib import Path
        baseline=[{"facility_id":"a","job_decision":"needs_review"},{"facility_id":"b","job_decision":"active_candidate"},{"facility_id":"c","job_decision":"excluded"}]
        results=[{"facility_id":"a","baseline_decision":"needs_review","experimental_decision":"active_candidate"}]
        self.assertEqual(compare(baseline,results)["accuracy_status"],"truth_not_provided")
        with TemporaryDirectory() as d:
            p=Path(d)/"truth.csv"
            p.write_text("facility_id,doctor_job_status,facility_attribution\na,active,facility_confirmed\nb,no,not_applicable\nc,unknown,unknown\n",encoding="utf-8")
            r=compare(baseline,results,p)
            self.assertEqual(r["baseline_metrics"]["recall"],0)
            self.assertEqual(r["hybrid_metrics"]["recall"],1)
            self.assertEqual(r["hybrid_metrics"]["precision"],0.5)
            self.assertEqual(r["excluded_labels"],1)
            p.write_text("facility_id,doctor_job_status,facility_attribution\na,active,facility_confirmed\n",encoding="utf-8")
            with self.assertRaises(ValueError): compare(baseline,results,p)

if __name__=="__main__": unittest.main()
