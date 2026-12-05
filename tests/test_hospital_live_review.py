import unittest
from unittest.mock import patch
from datetime import datetime,timezone
from email.message import Message
import discover
import hospital_live_review as live

ROOT="https://example.org/"
URL=ROOT+"recruit/doctor"
NOW=datetime(2026,12,5,tzinfo=timezone.utc)
def page(text): return discover.Page("<html><body>"+"".join("<p>"+x+"</p>" for x in text.split("\n"))+"</body></html>")
def classify(text): return live.classify(URL,page(text),"テスト病院",NOW)
class LiveTests(unittest.TestCase):
    def test_positive_current(self):
        p=classify("テスト病院\n非常勤医師を募集しています。\n募集科目：人工透析\n勤務曜日：土曜日\n勤務時間：9:00～17:00\n給与：日給10万円")
        self.assertEqual(p["status"],"live_positive_candidate")
        self.assertEqual(p["blocks"][0]["fields"]["specialty"][0]["value"],"人工透析")
        self.assertEqual(p["blocks"][0]["fields"]["weekday"][0]["value"],"土曜日")
    def test_role_name_and_no_inference(self):
        self.assertEqual(classify("他院\n医師を募集しています。")["status"],"needs_review")
        self.assertEqual(classify("テスト病院\n常勤医師募集\n勤務曜日：土曜日\n勤務時間：9:00～17:00")["status"],"needs_review")
        self.assertEqual(classify("テスト病院\n常勤医師で対応しています。\n診療科：内科")["status"],"no_evidence")
    def test_closed_and_expired(self):
        self.assertEqual(classify("テスト病院\n医師募集\n募集終了")["status"],"historical_or_closed")
        self.assertEqual(classify("テスト病院\n医師募集\n募集期限：2026年11月1日")["status"],"historical_or_closed")
        self.assertEqual(classify("テスト病院\n医師を募集しています。\n応募期限：2026年11月1日")["status"],"needs_review")
    def test_other_role_boundary(self):
        p=classify("テスト病院\n常勤医師を募集しています。\n診療科：内科\n看護師募集\n給与：月給30万円")
        self.assertEqual(p["blocks"][0]["fields"]["pay"],[])
    def test_host_restriction(self):
        self.assertTrue(live.approved("https://www.example.org/a",ROOT))
        for url in ["https://evil.example.org/a","https://example.org.evil.com/a","https://example.org/a.pdf","https://user@example.org/a","https://example.org:1234/a"]:
            self.assertFalse(live.approved(url,ROOT))
    def test_denial_saved_and_reused(self):
        writes=[]
        def api(t,p,b): writes.extend(b)
        f=live.Fetcher(api,set(),ROOT,float("inf"))
        with patch.object(discover,"raw_get",return_value=(429,{},b"")) as get:
            with self.assertRaises(PermissionError): f.raw(URL)
            with self.assertRaises(PermissionError): f.raw(ROOT)
            self.assertEqual(get.call_count,1)
        self.assertEqual(writes[0]["host"],"example.org")
    def test_robots_and_redirect_no_external(self):
        f=live.Fetcher(lambda *a:None,set(),ROOT,float("inf"))
        with patch.object(discover,"raw_get",return_value=(302,{"Location":"https://external.org/robots.txt"},b"")) as get:
            with self.assertRaises(live.Deferred): f.allowed(URL)
            self.assertEqual(get.call_count,1)
        f=live.Fetcher(lambda *a:None,set(),ROOT,float("inf"))
        with patch.object(f,"allowed"),patch.object(discover,"raw_get",return_value=(302,{"Location":"https://external.org/job"},b"")) as get:
            with self.assertRaises(live.Deferred): f.page(URL)
            self.assertEqual(get.call_count,1)
    def test_robots_disallow(self):
        f=live.Fetcher(lambda *a:None,set(),ROOT,float("inf"))
        with patch.object(discover,"raw_get",return_value=(200,{},b"User-agent: *\nDisallow: /recruit")) as get:
            with self.assertRaises(PermissionError): f.page(URL)
            self.assertEqual(get.call_count,1)
    def test_terms_denial(self):
        h=Message(); h["Content-Type"]="text/html; charset=utf-8"
        f=live.Fetcher(lambda *a:None,set(),ROOT,float("inf"))
        with patch.object(f,"allowed"),patch.object(discover,"raw_get",return_value=(200,h,"<p>スクレイピングは禁止</p>".encode())):
            with self.assertRaises(PermissionError): f.page(URL)
    def test_previously_blocked_skips(self):
        q={"facility_id":"x","source_hash":"a"}
        source={"homepage_url":ROOT,"facilities":{"website":ROOT,"website_url_valid":True,"name":"テスト病院"}}
        with patch.object(live.Fetcher,"page") as fetch:
            r=live.process(None,q,source,{"source_hash":"a"},{"example.org"},float("inf"))
            self.assertEqual(r["status"],"unavailable")
            fetch.assert_not_called()
    def test_budget(self):
        f=live.Fetcher(lambda *a:None,set(),ROOT,0)
        with patch.object(discover,"raw_get") as get:
            with self.assertRaises(live.Deferred): f.raw(URL)
            get.assert_not_called()
