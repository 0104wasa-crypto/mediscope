import unittest
from datetime import datetime,timezone
from structured_evidence_v13 import StructuredPage,analyze,identity,phones,address_key
F={"name":"みどり病院","phone":"03-1234-5678","address":"東京都中央区銀座1丁目2番3号"}
NOW=datetime(2026,12,6,tzinfo=timezone.utc)
def inspect(html):
    return analyze(StructuredPage(html),F,NOW)
class StructuredTests(unittest.TestCase):
    def test_table_row_and_cells(self):
        p=inspect("<main><h1>採用情報</h1><h2>医師募集</h2><table><tr><th>勤務時間</th><td>9:00～17:00</td></tr><tr><th>給与</th><td>日給10万円</td></tr></table></main>")
        s=p["sections"][0]
        self.assertEqual(s["status"],"detailed_requirements_unverified")
        self.assertEqual(s["fields"][1]["values"],["日給10万円"])
    def test_role_separation(self):
        p=inspect("<h1>採用情報</h1><h2>医師募集</h2><p>募集終了</p><h2>看護師募集</h2><p>募集中</p>")
        self.assertEqual([(s["role"],s["status"]) for s in p["sections"]],[("physician","closed_or_historical"),("other","positive_wording_unverified")])
    def test_alias(self):
        p=inspect("<h1>採用情報</h1><h2>ドクター</h2><p>随時募集</p>")
        self.assertEqual(p["sections"][0]["role"],"physician")
    def test_nav_profile_hidden_excluded(self):
        p=inspect("<header>医師募集中</header><nav><a>医師募集</a></nav><h1>医師紹介</h1><p>院長</p><div hidden>医師募集中</div><p><a href='/jobs'>医師募集中</a></p>")
        self.assertEqual(p["sections"],[])
    def test_contact_match_not_job_scope(self):
        p=StructuredPage("<footer>東京都中央区銀座１－２－３ TEL 03-1234-5678</footer><h1>法人採用情報</h1>")
        a=identity(F,p)
        self.assertTrue(a["homepage_candidate"])
        self.assertEqual(a["job_scope"],"requires_facility_specific_review")
    def test_phone_only_not_enough(self):
        self.assertFalse(identity(F,StructuredPage("<p>03-1234-5678</p>"))["homepage_candidate"])
    def test_body_match(self):
        p=StructuredPage("<h1>みどり病院</h1><p>東京都中央区銀座1-2-3</p>")
        self.assertEqual(identity(F,p)["job_scope"],"body_identity_candidate")
    def test_rowspan_preserved_not_inferred(self):
        p=inspect("<h1>医師募集</h1><table><tr><th rowspan='2'>給与</th><td>常勤</td><td>年俸</td></tr><tr><td>非常勤</td><td>日給</td></tr></table>")
        self.assertEqual(p["sections"][0]["fields"][0]["spans"][0],[2,1])
        self.assertEqual(len(p["sections"][0]["fields"]),1)
    def test_row_role_label(self):
        p=inspect("<table><tr><th>募集職種</th><td>非常勤医師</td></tr><tr><th>給与</th><td>日給10万円</td></tr></table>")
        self.assertEqual(p["sections"][0]["role"],"physician")
    def test_old_current_statement(self):
        p=inspect("<h1>医師募集</h1><p>2022年9月現在、募集中</p>")
        self.assertEqual(p["sections"][0]["status"],"mixed_status")
    def test_expired_deadline(self):
        p=inspect("<h1>医師募集</h1><p>応募期限：2026年11月30日</p>")
        self.assertEqual(p["sections"][0]["status"],"closed_or_historical")
    def test_other_occupations(self):
        p=inspect("<h1>歯科医師募集</h1><p>募集中</p>")
        self.assertEqual(p["sections"][0]["role"],"other")
if __name__=="__main__":
    unittest.main()
