import unittest
from unittest.mock import patch
from hospital_review import review,review_page,run,source_lines

URL="https://example.org/recruit/doctor"
def row(text="",status="doctor_candidate",scope="facility_or_group_unverified",signals=None,reason=None):
    return {"facility_id":"hospital:1","status":status,"checked_at":"2026-12-05T00:00:00+00:00","homepage_url":"https://example.org","job_decision":"active_candidate" if status=="doctor_candidate" else "needs_review","decision_reason":reason,"ai_context":[{"url":URL,"text":text,"scope":scope}] if text else [],"candidates":[{"url":URL,"kind":"doctor_candidate","page_decision":"active","signals":signals or [],"scope":scope}]}
class ReviewTests(unittest.TestCase):
    def test_false_positive_profile(self):
        r=review(row("当院では常勤医師と非常勤医師で対応しています。\n診療科：内科\n給与：20万円"))
        self.assertEqual(r["status"],"needs_review")
        self.assertFalse(any(p["blocks"] for p in r["pages"]))
    def test_explicit_and_fields(self):
        r=review(row("非常勤医師を募集しています。\\n募集科目：人工透析\\n勤務曜日：毎週土曜日\\n勤務時間：9:00～17:00\\n日給：10万円\\n看護師募集\\n給与：30万円"))
        self.assertEqual(r["status"],"active_candidate")
        f=r["pages"][0]["blocks"][0]["fields"]
        self.assertEqual(f["specialty"][0]["value"],"人工透析")
        self.assertEqual(f["weekday"][0]["value"],"毎週土曜日")
        self.assertNotIn("30万円",str(f))
        self.assertTrue(all(x.get("quote") for values in f.values() for x in values))
    def test_closure_conflict(self):
        r=review(row("医師募集\n募集終了\n非常勤医師を募集しています。"))
        self.assertEqual(r["status"],"needs_review")
    def test_closed(self):
        self.assertEqual(review(row("医師募集\n募集終了"))["status"],"historical_or_closed")
    def test_old(self):
        self.assertEqual(review(row("医師募集\n2023年度 募集しています"))["status"],"historical_or_closed")
    def test_trainees(self):
        self.assertFalse(review(row("初期研修医募集\n給与：30万円"))["pages"][0]["blocks"])
    def test_group_unknown(self):
        self.assertEqual(review(row("医師を募集しています。",scope="group_or_facility_unverified"))["status"],"needs_review")
    def test_role_sections_not_combined(self):
        r=review(row("常勤医師募集\n勤務曜日：月曜日\n非常勤医師募集\n給与：日給8万円"))
        self.assertEqual(r["status"],"needs_review")
        self.assertEqual(len(r["pages"][0]["blocks"]),2)
    def test_signal_fragments_not_combined(self):
        r=review(row(signals=[{"text":"医師募集","type":"review"},{"text":"勤務時間：9:00～17:00","type":"review"},{"text":"給与：10万円","type":"review"}]))
        self.assertEqual(r["status"],"needs_review")
        self.assertFalse(r["pages"][0]["blocks"][0]["fields"]["pay"])
    def test_unavailable(self):
        self.assertEqual(review(row("医師を募集しています。",status="blocked"))["status"],"unavailable")
    def test_agency_explicit_only(self):
        p=review_page(URL,["医師募集","人材紹介会社からの紹介はお断りします"],2026,"facility_or_group_unverified")
        self.assertEqual(len(p["agency_refusal_quotes"]),1)
        p=review_page(URL,["医師募集","紹介会社について"],2026,"facility_or_group_unverified")
        self.assertFalse(p["agency_refusal_quotes"])
    def test_resume(self):
        r=row("医師を募集しています。")
        previous=review(r)
        writes=[]
        def api(table,params,body=None):
            if body: writes.extend(body)
            elif table=="hospital_discovery_v08": return [r]
            else: return [{"facility_id":r["facility_id"],"source_hash":previous["source_hash"],"version":"0.8.2"}]
        with patch("hospital_review.TOTAL",1):
            run(api)
        self.assertEqual(writes,[])
    def test_new_snapshot_reprocessed(self):
        r=row("医師を募集しています。")
        writes=[]
        def api(table,params,body=None):
            if body: writes.extend(body)
            elif table=="hospital_discovery_v08": return [r]
            else: return [{"facility_id":r["facility_id"],"source_hash":"old","version":"0.8.2"}]
        with patch("hospital_review.TOTAL",1):
            run(api)
        self.assertEqual(len(writes),1)
