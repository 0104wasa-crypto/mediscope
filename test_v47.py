import unittest
from unittest.mock import patch
import external_v46 as v
from test_integrated_v41 import F, ROOT, html, response, robots
import test_external_v46 as fixture


class Recovery(unittest.TestCase):
    def test_verified_detail(self):
        title = "【常勤】内科(本院)"
        url = "https://jobs.example/doctor/guidelines/a/"
        rows = [dict(text=x) for x in (title, "雇用形態", "応募資格", "給与")]
        label = title + " 本院(架空区)"
        body = title + " | 架空総合病院グループドクター採用サイト"
        self.assertTrue(v.main_office_job(F, url, label, rows, body))
        for u, l, items, b in [
            (url, label.replace("架空", "隣接"), rows, body),
            (url, label, rows, body.replace("架空", "他の")),
            (url, label, rows[:-1], body),
            (url, label, rows + [dict(text="勤務地：他院")], body),
            (url.replace("doctor", "staff"), label, rows, body),
        ]:
            self.assertIsNone(v.main_office_job(F, u, l, items, b))

    def test_floor(self):
        f = dict(F, address="東京都架空区架空町11-2東ビル6F")
        self.assertTrue(v.verified_home(f, "架空総合病院 架空区架空町11-2東ビル６階"))
        self.assertFalse(v.verified_home(f, "架空総合病院 架空区架空町11-2東ビル16階"))

    def test_campaign(self):
        url = "https://r4510.jp/test/?utm_source=test&utm_medium=referral"
        self.assertTrue(v.tracking_entry(url, "採用情報"))
        for bad in ("&token=abc", "&utm_source=x", "&utm_campaign=../", "&q=test"):
            self.assertFalse(v.tracking_entry(url + bad, "採用情報"))
        self.assertFalse(v.tracking_entry(url.replace("test/", "search/"), "採用情報"))
        self.assertFalse(v.tracking_entry(url.replace("r4510.jp", "other.tld"), "採用情報"))

    def test_block_priority(self):
        route = dict(route="external", chain=[ROOT, "https://jobs.example/"], label="採用")
        prior = dict(events=[dict(facility_id="a", result="request_or_time_budget")])
        routes = {"a": [route]}
        self.assertEqual(v.focus_routes(routes, prior, set(), []), routes)
        self.assertFalse(v.focus_routes(routes, prior, {"a"}, []))
        prior["events"].append(dict(facility_id="a", result="robots_check:robots_redirect_review"))
        self.assertFalse(v.focus_routes(routes, prior, set(), []))

    def test_direct_route_first(self):
        t = fixture.External()
        t.setUp()
        try:
            t.routes.insert(0, dict(route="external", chain=[ROOT, ROOT+"a/", fixture.SITE]))
            t.web[ROOT] = response(html('<a href="a/">案内</a>' + fixture.LINK))
            self.assertEqual(t.crawl(), [fixture.JOB])
            self.assertNotIn(ROOT+"a/", t.calls)
        finally:
            t.doCleanups()

    def test_tracking_tenant(self):
        t = fixture.External()
        t.setUp()
        try:
            base = "https://r4510.jp/example/?utm_source=test&utm_medium=referral"
            t.routes = [dict(route="external", chain=[ROOT, base])]
            t.web[ROOT] = response(html('<a href="'+base+'">採用</a>'))
            t.web["https://r4510.jp/robots.txt"] = robots()
            t.web[base] = response('<a href="job_123.html">医師募集</a><a href="/other/job_1.html">医師募集</a>')
            target = "https://r4510.jp/example/job_123.html"
            t.web[target] = response(fixture.DOC)
            self.assertEqual(t.crawl(), [target])
            self.assertNotIn("https://r4510.jp/other/job_1.html", t.calls)
        finally:
            t.doCleanups()
