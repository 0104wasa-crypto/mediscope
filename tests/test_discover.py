import unittest
from discover import Page, links, doctor_evidence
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
if __name__=="__main__": unittest.main()
