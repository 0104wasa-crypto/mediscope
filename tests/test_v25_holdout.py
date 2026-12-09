import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pilot_v25 as p
class HoldoutTests(unittest.TestCase):
    def test_cohort(self):
        self.assertEqual(len(p.load_rows()),40);self.assertFalse(p.APPROVED)
    def test_form_filter(self):
        u="https://example.org/"
        page=SimpleNamespace(links=[("/recruit/doctor/","医師募集"),("/recruit/entry/","採用情報"),("/m_entry/","採用情報"),("/recruit/form/","医師募集"),("/recruit/jobs/","応募する"),("/recruit/career/","医師採用情報")])
        urls={x["url"] for x in p.links_for(page,u,u)}
        self.assertIn(u+"recruit/doctor/",urls);self.assertIn(u+"recruit/career/",urls)
        self.assertNotIn(u+"recruit/entry/",urls);self.assertNotIn(u+"m_entry/",urls);self.assertNotIn(u+"recruit/form/",urls);self.assertNotIn(u+"recruit/jobs/",urls)
    def test_denied(self):
        row=p.load_rows()[0]
        o=p.capture(lambda *a:self.fail("no network"),row,{p.live.host(row["website"])},999999999,None)
        self.assertEqual(o["result"]["reason"],"denied_host_no_retry")
    def test_project_guard(self):
        import re
        y=Path(".github/workflows/v25-holdout.yml").read_text(encoding="utf-8")
        url=re.search(r"(?m)^\s*SUPABASE_URL:\s*(\S+)\s*$",y).group(1)
        with patch.dict(p.os.environ,{"SUPABASE_URL":url,"SUPABASE_SERVICE_ROLE_KEY":"sb_secret_offline_test"}),patch.object(p.discover,"build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=b"[]"
            self.assertEqual(p.discover.api("facilities",{"select":"facility_id","limit":1}),[])
if __name__=="__main__":unittest.main()
