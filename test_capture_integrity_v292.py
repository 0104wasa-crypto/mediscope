import unittest
from capture_integrity_v292 import error_kind,diagnostics

class TestIntegrity(unittest.TestCase):
    def test_php_fatal(self):
        self.assertEqual(error_kind('Fatal error: Uncaught Error: Class "WP_AI_Client_Builder" not found in example.php Stack trace: #0 {main} thrown in example.php'),"upstream_application_error")
    def test_wp_critical(self):
        self.assertEqual(error_kind("このサイトで重大なエラーが発生しました。"),"upstream_application_error")
    def test_normal_recruitment(self):
        self.assertIsNone(error_kind("医師採用情報 常勤医師を募集しています。"))
    def test_quoted_error(self):
        self.assertIsNone(error_kind("病院広報：Fatal error: Uncaught Error: Stack trace:"))
    def test_incomplete_error_phrase(self):
        self.assertIsNone(error_kind("Fatal error: Uncaught Error"))
    def test_diagnostics(self):
        o={"facility":{"facility_id":"test"},"roots":[{"root_url":"https://example.org","result":{"reason":"upstream_application_error"}}]}
        d=diagnostics(o)
        self.assertEqual(d["upstream_error_roots"][0]["status"],"unknown_upstream_error")
        self.assertFalse(d["absence_proven"])
    def test_child_error(self):
        o={"facility":{"facility_id":"test"},"roots":[{"root_url":"https://example.org","result":{"manual_leads":[{"url":"https://example.org/doctor","reason":"upstream_application_error"}]}}]}
        self.assertEqual(diagnostics(o)["upstream_error_roots"][0]["affected_urls"][0]["url"],"https://example.org/doctor")
if __name__=="__main__":unittest.main()
