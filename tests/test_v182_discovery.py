import unittest
from types import SimpleNamespace
from unittest.mock import patch
import pilot_v182 as p

class DiscoveryTests(unittest.TestCase):
    def links(self,links,base="https://example.org/",master="https://example.org/",external=False):
        return p.links_for(SimpleNamespace(links=links),base,master,external)
    def test_cohort(self):
        self.assertEqual(len(p.load_rows()),10)
        self.assertEqual(len(p.SKIP),2)
        self.assertTrue(p.SKIP<=p.TARGETS)
    def test_prior_denied_never_calls_api(self):
        for row in p.load_rows():
            if row["facility_id"] in p.SKIP:
                def forbidden(*a,**kw):raise AssertionError("must not query/fetch")
                r=p.capture(forbidden,row,set(),999999999,None)
                self.assertEqual(r["result"]["reason"],"prior_denied_host_no_retry")
                self.assertEqual(r["pages"],[])
    def test_current_denied_never_calls_api(self):
        row=next(r for r in p.load_rows() if r["facility_id"] not in p.SKIP)
        r=p.capture(lambda *a: self.fail("must not fetch"),row,{p.live.host(row["website"])},999999999,None)
        self.assertEqual(r["result"]["reason"],"denied_host_no_retry")
    def test_identity_and_nursing_gateway(self):
        found=self.links([("/access.html","アクセス"),("/kangoshi/","看護部"),("/recruit/doctor/","医師募集"),("/recruit/","採用情報")])
        self.assertEqual([x["url"] for x in found],["https://example.org/recruit/doctor/","https://example.org/recruit/","https://example.org/access.html","https://example.org/kangoshi/"])
    def test_shared_corporate_domain(self):
        base="https://example.org/hospital-a/"
        found=self.links([("/hospital-a/recruit/","採用情報"),("/hospital-b/recruit/","医師募集"),("/recruit/","採用情報")],base,base)
        self.assertEqual([x["url"] for x in found],["https://example.org/hospital-a/recruit/"])
        self.assertFalse(p.scope_path("https://example.org/hospital-ab/recruit/",base))
    def test_application_and_patient_links_not_fetched(self):
        found=self.links([("/recruit/form","応募フォーム"),("/recruit/","患者募集"),("/recruit/login","ログイン")])
        self.assertFalse(found)
    def test_external_requires_exact_reobserved_edge(self):
        fid,src,dest=next(x for x in p.APPROVED if x[0]=="clinic:1421423289800")
        found=p.links_for(SimpleNamespace(links=[(dest,"法人採用情報")]),src,src,False,p.APPROVED,fid)
        self.assertEqual(found[0]["score"],65)
        self.assertTrue(p.v16.allowed_external(fid,src,dest,p.APPROVED))
        self.assertFalse(p.v16.allowed_external(fid,src+"about",dest,p.APPROVED))
        self.assertFalse(p.v16.allowed_external(fid,src,dest+"other",p.APPROVED))
        self.assertFalse(p.links_for(SimpleNamespace(links=[]),src,src,False,p.APPROVED,fid))
    def test_master_changed_no_fetch(self):
        row=next(r for r in p.load_rows() if r["facility_id"] not in p.SKIP)
        r=p.capture(lambda *a:[dict(row,name="別施設")],row,set(),999999999,None)
        self.assertEqual(r["result"]["reason"],"master_changed")
    def test_no_database_seeds(self):
        row=next(r for r in p.load_rows() if r["facility_id"] not in p.SKIP)
        class Locks:
            def get(self,root):
                from contextlib import nullcontext
                return nullcontext()
        def process(api,q,denied,deadline,**kw):
            self.assertEqual(kw["seed_urls"],())
            self.assertEqual(kw["page_limit"],12)
            self.assertIs(kw["fetcher"],p.FetcherV13)
            return {"status":"manual_review","manual_leads":[]}
        with patch.object(p.clinic,"process",side_effect=process):
            r=p.capture(lambda *a:[dict(row,website_url_valid=True)],row,set(),999999999,Locks())
        self.assertEqual(r["capture_status"],"unavailable_or_no_parsed_page")
    def test_pdf_remains_manual(self):
        self.assertFalse(p.live.approved("https://example.org/recruit/doctor.pdf","https://example.org/"))
if __name__=="__main__":unittest.main()
