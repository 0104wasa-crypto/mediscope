import unittest
from discover import Page, links, doctor_evidence, classify_doctor, same_org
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

if __name__=="__main__": unittest.main()
