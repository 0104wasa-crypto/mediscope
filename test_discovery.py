import unittest
from discovery import Page, classify, ranked_links
class TestDiscovery(unittest.TestCase):
    def parse(self,html):
        p=Page();p.feed(html);return p
    def test_links(self):
        p=self.parse('<a href="/recruit">採用情報</a><a href="/news">お知らせ</a><a href="https://other.example/doctor">医師募集</a>')
        links=ranked_links(p,"https://example.com/")
        self.assertEqual(len(links),2)
        self.assertTrue(links[0]["external"])
    def test_doctor(self):
        p=self.parse('<h1>医師募集</h1><p>非常勤 勤務曜日 応募方法</p>')
        self.assertEqual(classify(p)[0],"doctor_recruitment_candidate")
    def test_nurse(self):
        p=self.parse('<h1>看護師募集</h1><p>勤務条件 給与</p>')
        self.assertEqual(classify(p)[0],"recruitment_page_candidate")
    def test_closed(self):
        p=self.parse('<p>医師募集はありません</p>')
        self.assertEqual(classify(p)[0],"recruitment_page_candidate")
if __name__=="__main__":
    unittest.main()
