import unittest
from datetime import datetime,timezone
from evidence_review_v12 import review_saved,review_live_page
URL="https://example.org/jobs"
NOW=datetime(2026,12,6,tzinfo=timezone.utc)
def row(**kwargs):
    return dict({"map_evidence_state":"needs_review"},**kwargs)
def page(**kwargs):
    return dict({"url":URL,"facility_name_match":"みどり病院","page_status":"no_evidence","blocks":[],"recruitment_evidence":["看護師募集"]},**kwargs)
class ReviewTests(unittest.TestCase):
    def test_other_roles_only_saved_scope(self):
        self.assertEqual(review_saved(row(),[page()],[])["status"],"other_roles_observed")
    def test_mixed_quote_not_other(self):
        p=page(recruitment_evidence=["看護師募集","医師募集"])
        self.assertEqual(review_saved(row(),[p],[])["status"],"role_unresolved")
    def test_generic_title_not_other(self):
        self.assertEqual(review_saved(row(),[page(recruitment_evidence=["採用情報"])],[])["status"],"role_unresolved")
    def test_unresolved_link(self):
        self.assertEqual(review_saved(row(),[page()],[{"url":"https://example.org/doctor"}])["status"],"discovery_incomplete")
    def test_unmatched_page(self):
        self.assertEqual(review_saved(row(),[page(facility_name_match=None)],[])["status"],"discovery_incomplete")
    def test_access_error_not_negative(self):
        self.assertEqual(review_saved(row(discovery_reason="robots_unavailable"),[],[])["status"],"access_or_technical")
    def test_closure_mixed_with_unknown(self):
        p=page(page_status="historical_or_closed",closure_quotes=["医師募集終了"])
        self.assertNotEqual(review_saved(row(),[p,page(url="https://example.org/other")],[])["status"],"physician_history")
    def test_mixed_distinct_specialties(self):
        p=review_live_page(URL,"消化器内科医師募集中\n勤務曜日：水曜\n整形外科医師募集終了","みどり病院", "みどり病院",NOW)
        self.assertTrue(p["mixed_status"])
        self.assertTrue(p["distinct_specialty_hint"])
    def test_mixed_generic_not_distinct(self):
        p=review_live_page(URL,"医師募集中\n医師募集終了","みどり病院","みどり病院",NOW)
        self.assertTrue(p["mixed_status"])
        self.assertFalse(p["distinct_specialty_hint"])
    def test_expired_not_live(self):
        p=review_live_page(URL,"医師募集中\n応募期限：2026年11月30日","みどり病院","みどり病院",NOW)
        self.assertNotEqual(p["sections"][0]["status"],"live_positive_candidate")
    def test_scope_required(self):
        p=review_live_page(URL,"医師募集中","別の施設","みどり病院",NOW)
        self.assertNotEqual(p["sections"][0]["status"],"live_positive_candidate")
    def test_doctor_alias_recruitment(self):
        p=review_live_page(URL,"ドクター募集要項\n※現在募集しております。\n看護師募集要項\n現在募集しておりません。","みどり病院","みどり病院",NOW)
        self.assertEqual(p["sections"][0]["anchor"],"ドクター募集要項")
        self.assertEqual(p["sections"][0]["status"],"live_positive_candidate")
        self.assertEqual(p["sections"][0]["blocks"][0]["anchor"],"ドクター募集要項")
    def test_alias_not_other_role(self):
        p=page(recruitment_evidence=["看護師募集","ドクター募集要項"])
        self.assertEqual(review_saved(row(),[p],[])["status"],"physician_possible")
    def test_doctor_profile_not_recruitment(self):
        p=review_live_page(URL,"ドクター紹介\nドクター補助の看護師募集","みどり病院","みどり病院",NOW)
        self.assertEqual(p["sections"],[])
    def test_old_current_statement(self):
        p=review_live_page(URL,"医師募集\n2022年9月現在、募集しております。","みどり病院","みどり病院",NOW)
        self.assertNotEqual(p["sections"][0]["status"],"live_positive_candidate")
    def test_closed_physician_other_role_active(self):
        p=review_live_page(URL,"医師募集\n現在募集しておりません。\n事務スタッフ募集\n現在募集しております。","みどり病院","みどり病院",NOW)
        self.assertEqual(p["sections"][0]["status"],"historical_or_closed")
if __name__=="__main__":
    unittest.main()
