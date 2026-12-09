import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import pilot_v20_capture as p

class CaptureIntegrity(unittest.TestCase):
    def test_cohort(self):
        self.assertEqual(len(p.load_rows()),7)
        self.assertEqual(len(p.APPROVED),0)
    def test_structured_body_preserved(self):
        doc=p.StructuredPageV20("<html><body><h1>医師募集</h1><p>医師を募集しています。</p></body></html>")
        self.assertEqual(doc.fallback_mode,"none")
        self.assertTrue(any(u["kind"]=="heading" for u in doc.structure.units))
    def test_link_only_legacy_fallback(self):
        doc=p.StructuredPageV20("<html><body><a href='/recruit'>医師募集</a></body></html>")
        self.assertEqual(doc.fallback_mode,"legacy_body_review_only")
        self.assertEqual(doc.structure.units,[{"kind":"fallback_text","text":"医師募集"}])
    def test_whole_page_fallback(self):
        doc=p.StructuredPageV20("<html><body><header><p>医師を募集しています。</p></header><script>fake</script></body></html>")
        self.assertEqual(doc.fallback_mode,"whole_page_review_only")
        self.assertIn("医師を募集しています。",doc.structure.units[0]["text"])
        self.assertNotIn("fake",doc.structure.units[0]["text"])
    def test_no_text(self):
        doc=p.StructuredPageV20("<html><body><script>fake</script></body></html>")
        self.assertEqual(doc.fallback_mode,"no_text")
        self.assertEqual(doc.structure.units,[])
    def test_sibling_recruitment_and_scope(self):
        base="https://example.org/clinic/a/"
        page=SimpleNamespace(links=[("/recruit/doctor/","医師採用情報"),("/clinic/b/","別のクリニック"),("/recruit/entry/","応募フォーム"),("https://outside.example/recruit/","医師募集"),("/recruit/patients/","患者募集")])
        links=p.links_for(page,base,base)
        urls={x["url"] for x in links}
        self.assertIn("https://example.org/recruit/doctor/",urls)
        self.assertNotIn("https://example.org/clinic/b/",urls)
        self.assertNotIn("https://example.org/recruit/entry/",urls)
        self.assertNotIn("https://example.org/recruit/patients/",urls)
        self.assertEqual(p.APPROVED,set())
    def test_denied(self):
        row=p.load_rows()[0]
        o=p.capture(lambda *a: self.fail("no network"),row,{p.live.host(row["website"])},999999999,None)
        self.assertEqual(o["result"]["reason"],"denied_host_no_retry")
    def test_fallback_packet_provenance(self):
        row=p.load_rows()[0];f=p.blind_meta(row);u=f["website"]
        page={"url":u,"checked_at":"2026-12-09T01:02:03+00:00","root_url":u,"root_provenance":"master","from_url":None,"requested_url":u,"identity":{},"identity_context":[],"fallback_mode":"whole_page_review_only","scope_outside_master_path":True,"units":[{"kind":"fallback_text","text":"医師を募集しています。"}]}
        obs=[{"facility":f,"capture_status":"observed","result":{"manual_leads":[]},"pages":[page],"roots":[]}]
        pkt,fs,man=p.make_packet([row],obs)
        self.assertFalse(pkt["bundles"][0]["source_order_verified"])
        self.assertTrue(pkt["bundles"][0]["source_incomplete"])
        self.assertEqual(fs[0]["sources"][0]["fallback_mode"],"whole_page_review_only")
        self.assertTrue(fs[0]["sources"][0]["scope_outside_master_path"])
        self.assertEqual(fs[0]["sources"][0]["evidence"][0]["text"],"医師を募集しています。")
    def test_workflow_project_guard(self):
        import re
        y=Path(".github/workflows/v20-capture-integrity.yml").read_text(encoding="utf-8")
        url=re.search(r"(?m)^\s*SUPABASE_URL:\s*(\S+)\s*$",y).group(1)
        with patch.dict(p.os.environ,{"SUPABASE_URL":url,"SUPABASE_SERVICE_ROLE_KEY":"sb_secret_offline_test"}),patch.object(p.discover,"build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=b"[]"
            self.assertEqual(p.discover.api("facilities",{"select":"facility_id","limit":1}),[])
if __name__=="__main__":unittest.main()
