import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import external_v46 as v
import batch_discovery_v41 as batch
from test_integrated_v41 import F, ROOT, html, response, robots

SITE = "https://jobs.example/tenant/"
JOB = SITE + "doctor/"
DOC = "<h1>医師募集</h1><p>勤務地：架空総合病院</p>"
LINK = '<a href="' + SITE + '">法人採用情報</a>'


class External(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.calls = []
        self.db = []
        self.web = {
            ROOT + "robots.txt": robots(),
            ROOT: response(html(LINK)),
            "https://jobs.example/robots.txt": robots(),
            SITE: response('<h1>採用情報</h1><a href="doctor/">医師募集</a>'),
            JOB: response(DOC),
        }
        self.routes = [dict(route="external", chain=[ROOT, SITE])]

        def raw(u):
            self.calls.append(u)
            return self.web.get(u, response("", status=404))

        p = patch.object(v.discover, "raw_get", raw)
        p.start()
        self.addCleanup(p.stop)

    def api(self, path, params=None, body=None):
        self.assertEqual(path, v.live.DENIED)
        self.db.append(body)

    def crawl(self, denied=None):
        events, trace = v.explore(
            F, self.routes, self.api, denied or set(), time.monotonic() + 100, self.out
        )
        self.events = events
        self.trace = trace
        return [e["url"] for e in events if e["result"] == "doctor_body"]

    def test_job_detail_exact(self):
        u = SITE + "?job=fertility-specialist"
        self.web[SITE] = response('<a href="?job=fertility-specialist">医師募集</a>')
        self.web[u] = response(DOC + '<a href="more/">医師募集</a>')
        self.assertEqual(self.crawl(), [u])
        self.assertNotIn(SITE + "more/", self.calls)

    def test_reject_query_variants(self):
        for q in ("job=x&job=y", "job=x&token=secret", "job=../", "job=", "id=42", "job=x%26y"):
            self.assertFalse(v.document_exception(SITE, SITE + "?" + q, "医師募集"))
        self.assertFalse(v.document_exception(SITE, SITE + "?job=x", "応募する"))
        self.assertFalse(v.document_exception(SITE, SITE + "?job=x", "一般職募集"))

    def test_job_robots(self):
        u = SITE + "?job=doctor"
        self.web[SITE] = response('<a href="?job=doctor">医師募集</a>')
        self.web["https://jobs.example/robots.txt"] = robots("User-agent: *\nDisallow: /tenant/?job=doctor\n")
        self.web[u] = response(DOC)
        self.assertEqual(self.crawl(), [])
        self.assertNotIn(u, self.calls)

    def test_upload_pdf(self):
        pdf = "https://jobs.example/wordpress/wp-content/uploads/2026/05/doctor.pdf"
        self.web[SITE] = response('<a href="' + pdf + '">医師募集要項</a>')
        self.web[pdf] = response(b"%PDF-fixture", "application/pdf")
        with patch.object(v.cap, "parse_pdf", return_value=[dict(page=1, lines=["医師募集", "勤務地：架空総合病院"])]):
            self.assertEqual(self.crawl(), [pdf])
        self.assertFalse(v.document_exception(SITE, pdf, "応募用紙"))
        self.assertFalse(v.document_exception(SITE, pdf.replace("jobs.", "other."), "医師募集"))

    def test_tenant_listing(self):
        base = "https://job-gear.net/example/"
        detail = "https://job-gear.net/example2/AA01/MDkyujin_d.htm"
        self.routes = [dict(route="external", chain=[ROOT, base])]
        self.web[ROOT] = response(html(LINK.replace(SITE, base)))
        self.web["https://job-gear.net/robots.txt"] = robots()
        self.web[base] = response('<a href="' + detail + '">医師募集</a>')
        self.web[detail] = response(DOC)
        self.assertEqual(self.crawl(), [detail])
        self.assertFalse(v.document_exception(base, detail.replace("example2", "other2"), "医師募集"))
        self.assertFalse(v.document_exception(base, detail.replace("example2", "example22"), "医師募集"))

    def test_no_unlinked_exception(self):
        url = SITE + "?job=doctor"
        self.web[url] = response(DOC)
        t = v.Transport(self.api, set(), SITE, time.monotonic() + 100)
        with self.assertRaises(v.live.Deferred):
            t.fetch(url, "html")
        self.assertNotIn(url, self.calls)

    def test_exact_job_table(self):
        self.web[JOB] = response("<h1>医師募集</h1><p>施設名 | 架空総合病院</p><p>勤務形態 | 常勤</p>")
        self.assertEqual(self.crawl(), [JOB])

    def test_legal_name_requires_full_identity(self):
        f = dict(F, name="医療法人朝日会架空総合病院")
        rows = [{"text": "施設名 | 架空総合病院"}, {"text": "応募資格 | 医師免許"}]
        self.assertFalse(v.new_evidence(f, rows, False, f["name"]))
        self.assertTrue(v.new_evidence(f, rows, False, f["name"] + " " + f["address"]))

    def test_filter_then_actual_workplace(self):
        rows = [{"text": x} for x in ("勤務地", "雇用形態", "キーワード", "検索する",
                                      "勤務地", "【架空総合病院】東京都架空区架空1-2-3")]
        self.assertTrue(v.new_evidence(F, rows, False))
        self.assertFalse(v.new_evidence(F, rows[:4], False))
        self.assertFalse(v.new_evidence(F, rows + [{"text": "勤務先：別病院"}], False))
        rows[-1]["text"] = "【架空総合病院】東京都架空区架空1-2-30"
        self.assertFalse(v.new_evidence(F, rows, False))

    def test_named_site_direct_only(self):
        rows = [{"text":"架空総合病院の医師採用WEBサイトを開設しました。"}, {"text":"架空総合病院で働く"}]
        self.assertTrue(v.new_evidence(F, rows, True))
        self.assertFalse(v.new_evidence(F, rows, False))
        self.assertFalse(v.new_evidence(F, rows[:1], True))
        self.assertFalse(v.new_evidence(F, rows + [{"text":"勤務地：他病院"}], True))

    def test_prefecture_omission(self):
        f = dict(F, address="東京都架空市架空区桜町1-2-3")
        self.assertTrue(v.verified_home(f, "架空総合病院 架空市架空区桜町1-2-3"))
        for text in ("架空総合病院 架空市架空区桜町1-2-33", "架空総合病院 架空市架空区桜町1-2-3-4",
                     "架空市架空区桜町1-2-3", "架空総合病院 神奈川県架空市架空区桜町1-2-3"):
            self.assertFalse(v.verified_home(f, text))

    def test_route_priority(self):
        self.assertGreater(v.route_score(4, SITE, "採用", False, 1, [JOB]),
                           v.route_score(4, SITE, "採用", False, 1, []))
        self.assertGreater(v.route_score(5, JOB, "医師募集", True, 2, []),
                           v.route_score(4, SITE+"questionnaire.pdf", "問診票", True, 1, []))

    def test_reviewed_alternatives(self):
        from compare_v46 import supplemental
        row = dict(facility_id="a", review_url=JOB, scope="facility_site_review",
                   captured_document="True", candidate_status="relevant")
        fs = [dict(facility_id="a",reference_urls=2,autonomous_exact_hits=0)]
        self.assertEqual(supplemental(fs,[row],[row])["confirmed_facilities"], 1)
        self.assertEqual(supplemental(fs,[dict(row,scope="external_manual")],[row])["confirmed_facilities"], 0)
        fs[0]["autonomous_exact_hits"] = 1
        self.assertFalse(supplemental(fs,[row],[row])["confirmed_alternative_ids"])

    def test_replay_rejects_tampering(self):
        import replay_v462 as replay
        folder = self.out / "raw" / v.digest(b"fid")[:24]
        folder.mkdir(parents=True)
        sha = v.digest(b"original")
        (folder / (sha + ".gz")).write_bytes(v.gzip.compress(b"changed"))
        with self.assertRaises(ValueError):
            replay.raw_doc(self.out, "fid", sha)

    def test_direct_and_merge(self):
        self.assertEqual(self.crawl(), [JOB])
        self.assertEqual(
            self.calls, [ROOT + "robots.txt", ROOT, "https://jobs.example/robots.txt", SITE, JOB]
        )
        v.combine(self.out, [], {F["facility_id"]: F}, self.events)
        with v.Archive(self.out) as z:
            (row,) = v.read(z, "muse_review_urls.csv")
            self.assertEqual(row["evidence_type"], "external_workplace_v46")
            self.assertEqual(row["auto_publish"], "False")
            self.assertEqual(row["document_sha256"], v.digest(DOC.encode()))

    def test_stale(self):
        self.web[ROOT] = response(html("採用"))
        self.assertFalse(self.crawl())
        self.assertNotIn(SITE, self.calls)

    def test_unknown_master(self):
        self.web[ROOT] = response("<h1>架空総合病院</h1>" + LINK)
        self.assertFalse(self.crawl())
        self.assertNotIn(SITE, self.calls)

    def test_identity_recovery(self):
        self.web[ROOT] = response('<h1>架空総合病院</h1><a href="/about">病院概要</a>' + LINK)
        self.web[ROOT + "about"] = response(html("案内"))
        self.assertEqual(self.crawl(), [JOB])

    def test_group_footer(self):
        self.web[JOB] = response(html("<p>医師募集</p>"))
        self.assertFalse(self.crawl())
        self.assertEqual(self.events[-1]["result"], "organization_only")

    def test_conflict(self):
        self.web[JOB] = response(html("<p>医師募集</p><p>勤務地：別病院</p>"))
        self.assertFalse(self.crawl())
        self.assertEqual(self.events[-1]["result"], "conflicting_workplace")

    def test_pdf(self):
        self.web[SITE] = response('<a href="doctor.pdf">医師募集要項</a>')
        self.web[SITE + "doctor.pdf"] = response(b"%PDF-fixture", "application/pdf")
        with patch.object(v.cap, "parse_pdf", return_value=[dict(page=1, lines=["医師募集", "勤務地：架空総合病院"])]):
            self.assertEqual(self.crawl(), [SITE + "doctor.pdf"])

    def test_robots(self):
        self.web["https://jobs.example/robots.txt"] = robots("User-agent: *\nDisallow: /tenant/\n")
        self.assertFalse(self.crawl())
        self.assertNotIn(SITE, self.calls)
        self.assertTrue(self.db)

    def test_terms(self):
        self.web[SITE] = response('<a href="terms">利用規約</a><a href="doctor/">医師募集</a>')
        self.web[SITE + "terms"] = response("<p>スクレイピング禁止</p>")
        self.assertFalse(self.crawl())
        self.assertNotIn(JOB, self.calls)
        self.assertTrue(self.db)

    def test_denied(self):
        self.assertFalse(self.crawl({"jobs.example"}))
        self.assertEqual(len(self.calls), 2)

    def test_tenant_boundary(self):
        self.web[SITE] = response(
            "".join(
                '<a href="' + x + '">医師募集</a>'
                for x in [
                    "/other/doctor/",
                    "apply/",
                    "doctor/?token=x",
                    "https://elsewhere.example/",
                    "%252e%252e/doctor/",
                ]
            )
        )
        self.assertFalse(self.crawl())
        self.assertEqual(len(self.calls), 4)

    def test_redirect(self):
        dest = "https://new.example/"
        self.web[ROOT] = response("", status=301, location=dest)
        self.assertFalse(self.crawl())
        self.assertEqual(self.trace[-1]["migration_manual"], dest)
        self.assertNotIn(dest, self.calls)

    def test_budget(self):
        self.web[SITE] = response("".join(f'<a href="doctor/{i}">医師募集</a>' for i in range(30)))
        self.web.update({JOB + str(i): response(DOC) for i in range(30)})
        self.crawl()
        self.assertEqual(len(self.calls), 20)

    def test_internal(self):
        url = ROOT + "recruit/"
        self.web[ROOT] = response(html('<a href="/recruit/">採用情報</a>'))
        self.web[url] = response("<h1>医師募集</h1>")
        self.routes = [dict(route="internal", chain=[ROOT, url])]
        self.assertEqual(self.crawl(), [url])

    def test_offline_plan(self):
        checkpoint = self.out / "cp"
        t = v.cap.Transport(self.api, set(), ROOT, time.monotonic() + 100)
        r = v.cap.capture(F, t, checkpoint / "raw")
        path = batch.record_path(checkpoint, F["facility_id"])
        path.parent.mkdir()
        batch.write_json(path, r)
        batch.freeze_checkpoint(checkpoint, [F], path)
        v.write(self.out / "all_facilities.csv", [F], list(F))
        v.write(self.out / "muse_review_urls.csv", [], v.FIELDS)
        self.calls.clear()
        v.run(checkpoint, self.out, self.out / "offline")
        self.assertFalse(self.calls)
        (item,) = json.loads((self.out / "offline/plan.json").read_text())["planned"][F["facility_id"]]
        self.assertEqual(item["chain"], [ROOT, SITE])
        (checkpoint / r["snapshots"][0]["raw_file"]).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            v.run(checkpoint, self.out, self.out / "bad")

    def test_previous_stop(self):
        self.assertEqual(v.plan(None, None, dict(facility=F, result=dict(reason="robots_disallow"))), [])

    def test_no_live_default(self):
        with patch.dict(v.os.environ, {}, clear=True), self.assertRaises(ValueError):
            v.run("", "", self.out / "live", True)

    def test_pattern_robots(self):
        self.web["https://jobs.example/robots.txt"] = robots("User-agent: *\nDisallow: /*doctor\n")
        self.assertFalse(self.crawl())
        self.assertNotIn(SITE, self.calls)

    def test_other_role(self):
        self.web[JOB] = response("<h1>研修医募集</h1><p>勤務地：架空総合病院</p>")
        self.assertFalse(self.crawl())

    def test_similar_name(self):
        self.web[JOB] = response("<h1>医師募集</h1><p>勤務地：架空総合病院附属クリニック</p>")
        self.assertFalse(self.crawl())

    def test_429(self):
        self.web[SITE] = response("", status=429)
        self.assertFalse(self.crawl())
        self.assertEqual(self.db[0][0]["host"], "jobs.example")
        self.assertNotIn(JOB, self.calls)

    def test_stale_intermediate(self):
        self.routes = [dict(route="external", chain=[ROOT, ROOT + "jobs/", SITE])]
        self.assertFalse(self.crawl())
        self.assertNotIn(SITE, self.calls)

    def test_replay_via_recruitment(self):
        self.web[ROOT] = response(html('<a href="/jobs/">採用</a>'))
        self.web[ROOT + "jobs/"] = response(html(LINK))
        self.routes = [dict(route="external", chain=[ROOT, ROOT + "jobs/", SITE])]
        self.assertEqual(self.crawl(), [JOB])

    def test_unicode(self):
        from compare_v46 import encode_path

        self.assertEqual(encode_path("https://example.org/医?x=1"), "https://example.org/%E5%8C%BB?x=1")
        self.assertNotEqual(
            encode_path("https://example.org/a%2Fb"), encode_path("https://example.org/a/b")
        )

    def test_end_to_end_shadow(self):
        cp = self.out / "cp"
        t = v.cap.Transport(self.api, set(), ROOT, time.monotonic() + 100)
        r = v.cap.capture(F, t, cp / "raw")
        path = batch.record_path(cp, F["facility_id"])
        path.parent.mkdir()
        batch.write_json(path, r)
        batch.freeze_checkpoint(cp, [F], path)
        v.write(self.out / "all_facilities.csv", [F], list(F))
        v.write(self.out / "muse_review_urls.csv", [], v.FIELDS)

        def api(table, params=None, body=None):
            self.assertIsNone(body)
            return [dict(F, website_url_valid=True)] if table == "facilities" else []

        with patch.dict(v.os.environ, {"V46_FREE_CONFIRMED": "yes"}), patch.object(
            v.discover, "api", api
        ), patch.object(v.discover, "UA", "fixture"):
            v.run(cp, self.out, self.out / "shadow", True)
        with v.Archive(self.out / "shadow") as z:
            (row,) = v.read(z, "muse_review_urls.csv")
            self.assertEqual(row["scope"], "external_workplace_review")
            self.assertEqual(row["review_url"], JOB)
            self.assertEqual(json.loads(z.read("audit.json"))["requests"], 5)

    def test_paired_comparison(self):
        import compare_v46 as pair

        data = []
        for pref in ("東京都", "神奈川県", "千葉県", "埼玉県"):
            for kind in ("clinic", "hospital"):
                for i in range(25):
                    data.append(dict(F, facility_id=str(len(data)), prefecture=pref, facility_type=kind))
        baseline, shadow = self.out / "before", self.out / "after"
        for folder in (baseline, shadow):
            folder.mkdir()
            v.write(folder / "all_facilities.csv", data, list(data[0]))
        (self.out / "cohort.json").write_text(
            json.dumps(dict(seed="mediscope-v45-blind-20261212", facilities=data))
        )
        refs = [
            dict(
                facility_id=f["facility_id"],
                reference_status="page_found" if i == 0 else "unknown",
                scope_notes="fixture",
                reviewed_at="2026-12-12",
            )
            for i, f in enumerate(data)
        ]
        v.write(self.out / "independent_facilities.csv", refs, list(refs[0]))
        page = dict(
            facility_id="0",
            reference_url=JOB + "医",
            evidence_quote="医師募集",
            workplace_evidence=F["name"],
            page_type="doctor_page",
            reviewed_at="2026-12-12",
        )
        v.write(self.out / "independent_pages.csv", [page], list(page))
        v.write(baseline / "muse_review_urls.csv", [], v.FIELDS)
        self.crawl()
        e = dict(self.events[-1], facility_id="0", url=JOB + "%E5%8C%BB")
        v.combine(shadow, [], {f["facility_id"]: f for f in data}, [e])
        pair.compare(self.out, baseline, shadow, self.out, self.out / "comparison")
        result = json.loads((self.out / "comparison/comparison.json").read_text())
        self.assertEqual(result["gained"], ["0"])
        self.assertEqual(result["lost"], [])
