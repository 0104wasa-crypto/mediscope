import unittest,copy
from external_policy_v29 import approved_edge,select_root,profile_only,APPROVED_EDGE,can_navigate_reviewed_root,homepage_gate
FID,SRC,DST,LABEL=APPROVED_EDGE
def fixture():
    edge={"from_url":SRC,"url":DST,"link_label":LABEL,"score":65}
    page={"url":SRC,"root_provenance":"master","fallback_mode":"none","truncated":False,"checked_at":"2026-12-09T23:00:00+09:00","identity":{"whole_page":{"name":True,"address":True}},"observed_links":[edge]}
    return page,edge
class Tests(unittest.TestCase):
    def test_exact(self):
        p,e=fixture();self.assertTrue(approved_edge(FID,p,e,set()))
    def test_denied_source(self):
        p,e=fixture();self.assertFalse(approved_edge(FID,p,e,{"saikazo.org"}))
    def test_denied_destination(self):
        p,e=fixture();self.assertFalse(approved_edge(FID,p,e,{"recruit.saikazo.org"}))
    def test_wrong_facility(self):
        p,e=fixture();self.assertFalse(approved_edge("other",p,e,set()))
    def test_changed_target(self):
        p,e=fixture();e["url"]="https://example.org";self.assertFalse(approved_edge(FID,p,e,set()))
    def test_changed_source(self):
        p,e=fixture();p["url"]=SRC+"/other";self.assertFalse(approved_edge(FID,p,e,set()))
    def test_changed_label(self):
        p,e=fixture();e["link_label"]="応募フォーム";self.assertFalse(approved_edge(FID,p,e,set()))
    def test_missing_link(self):
        p,e=fixture();p["observed_links"]=[];self.assertFalse(approved_edge(FID,p,e,set()))
    def test_identity(self):
        p,e=fixture();p["identity"]["whole_page"]["address"]=False;self.assertFalse(approved_edge(FID,p,e,set()))
    def test_external_chain(self):
        p,e=fixture();p["root_provenance"]="reviewed_external_link";self.assertFalse(approved_edge(FID,p,e,set()))
    def test_fallback(self):
        p,e=fixture();p["fallback_mode"]="fallback";self.assertFalse(approved_edge(FID,p,e,set()))
    def test_truncated(self):
        p,e=fixture();p["truncated"]=True;self.assertFalse(approved_edge(FID,p,e,set()))
    def test_blocked_base(self):
        p,e=fixture();self.assertIsNone(select_root(FID,[p],{"status":"blocked","official_status":"verified_name_match"},set()))
    def test_terms(self):
        p,e=fixture();self.assertIsNone(select_root(FID,[p],{"status":"manual_review","official_status":"verified_name_match","reason":"terms_not_checked"},set()))
    def test_select(self):
        p,e=fixture();self.assertEqual(select_root(FID,[p],{"status":"recruitment_found","official_status":"verified_name_match"},set()),{k:e[k] for k in ("from_url","url","link_label")})
    def test_profile(self):
        self.assertTrue(profile_only("医師のご紹介"));self.assertFalse(profile_only("医師募集・ご紹介"))
    def test_verified_route_without_destination_identity(self):
        p,e=fixture();base={"status":"recruitment_found","official_status":"verified_name_match"}
        edge=select_root(FID,[p],base,set())
        self.assertTrue(can_navigate_reviewed_root(FID,DST,edge,[p],base,set()))
        self.assertTrue(homepage_gate(False,True,True))
    def test_master_identity_still_mandatory(self):
        self.assertFalse(homepage_gate(False,False,True))
        self.assertTrue(homepage_gate(True,False,False))
    def test_external_identity_not_authorization(self):
        self.assertFalse(homepage_gate(True,True,False))
    def test_changed_root_and_deny(self):
        p,e=fixture();base={"status":"recruitment_found","official_status":"verified_name_match"}
        edge=select_root(FID,[p],base,set())
        self.assertFalse(can_navigate_reviewed_root(FID,DST+"/other",edge,[p],base,set()))
        self.assertFalse(can_navigate_reviewed_root(FID,DST,edge,[p],base,{"recruit.saikazo.org"}))
    def test_removed_edge(self):
        p,e=fixture();base={"status":"recruitment_found","official_status":"verified_name_match"}
        edge=select_root(FID,[p],base,set());p["observed_links"]=[]
        self.assertFalse(can_navigate_reviewed_root(FID,DST,edge,[p],base,set()))
if __name__=="__main__":unittest.main()
