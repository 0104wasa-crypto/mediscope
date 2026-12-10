import unittest,copy
from types import SimpleNamespace
from urllib.parse import urljoin,urlsplit
from external_policy_v31 import ROUTES,reviewed_route,select_root,approved_edge,can_navigate_reviewed_root,external_links,host
from pilot_v31 import load_rows
BASE={"status":"recruitment_found","official_status":"verified_name_match"}
def fixture(route=ROUTES[0]):
    fid,src,dst,label=route
    edge={"from_url":src,"url":dst,"link_label":label,"score":65}
    p={"url":src,"root_provenance":"master","fallback_mode":"none","truncated":False,"checked_at":"2026-12-10T02:00:00+00:00","identity":{"whole_page":{"name":True,"phone":True}},"observed_links":[edge]}
    return fid,p,edge
class Authorization(unittest.TestCase):
    def test_all_reviewed(self):
        for r in ROUTES:
            fid,p,e=fixture(r)
            self.assertTrue(approved_edge(fid,p,e,set()))
            self.assertEqual(select_root(fid,[p],BASE,set()),reviewed_route(fid))
    def test_cohort(self):self.assertEqual(len(load_rows()),4)
    def test_other_facility(self):
        fid,p,e=fixture();self.assertFalse(approved_edge("wrong",p,e,set()))
    def test_other_source(self):
        fid,p,e=fixture();p["url"]+="?x=1";self.assertFalse(approved_edge(fid,p,e,set()))
    def test_destination_changed(self):
        fid,p,e=fixture();e["url"]="https://example.org/doctor/";self.assertFalse(approved_edge(fid,p,e,set()))
    def test_label_changed(self):
        fid,p,e=fixture();e["link_label"]="求人情報";self.assertFalse(approved_edge(fid,p,e,set()))
    def test_not_observed(self):
        fid,p,e=fixture();p["observed_links"]=[];self.assertFalse(approved_edge(fid,p,e,set()))
    def test_name_only(self):
        fid,p,e=fixture();p["identity"]["whole_page"]["phone"]=False;self.assertFalse(approved_edge(fid,p,e,set()))
    def test_fallback(self):
        fid,p,e=fixture();p["fallback_mode"]="legacy_body_review_only";self.assertFalse(approved_edge(fid,p,e,set()))
    def test_truncated(self):
        fid,p,e=fixture();p["truncated"]=True;self.assertFalse(approved_edge(fid,p,e,set()))
    def test_chain(self):
        fid,p,e=fixture();p["root_provenance"]="reviewed_external_link";self.assertFalse(approved_edge(fid,p,e,set()))
    def test_denied(self):
        fid,p,e=fixture()
        for h in (host(p["url"]),host(e["url"])):self.assertFalse(approved_edge(fid,p,e,{h}))
    def test_terms(self):
        fid,p,e=fixture()
        for reason in ("terms_not_checked","multiple_terms_manual_review","upstream_application_error"):
            self.assertIsNone(select_root(fid,[p],dict(BASE,reason=reason),set()))
    def test_master_blocked(self):
        fid,p,e=fixture();self.assertIsNone(select_root(fid,[p],dict(BASE,status="blocked"),set()))
    def test_navigation_authority_revoked(self):
        fid,p,e=fixture();r=reviewed_route(fid)
        self.assertTrue(can_navigate_reviewed_root(fid,r["url"],r,[p],BASE,set()))
        self.assertFalse(can_navigate_reviewed_root(fid,r["url"]+"other",r,[p],BASE,set()))
        self.assertFalse(can_navigate_reviewed_root(fid,r["url"],r,[p],BASE,{host(r["url"])}))
        p["observed_links"]=[];self.assertFalse(can_navigate_reviewed_root(fid,r["url"],r,[p],BASE,set()))
    def test_unreviewed_suzu(self):
        fid,p,e=fixture();self.assertIsNone(reviewed_route("clinic:1221226475000"))
class Traversal(unittest.TestCase):
    ROOT=ROUTES[0][2]
    def links(self,links,base=None):
        return external_links(SimpleNamespace(links=links),base or self.ROOT,self.ROOT,[],
          clean=lambda b,u:urljoin(b,u),valid=lambda u:bool(host(u)),approved=lambda u,r:host(u)==host(r) and not urlsplit(u).path.endswith(".pdf"),is_form=lambda u,l:"/apply" in u)
    def test_doctor_section(self):
        out=self.links([("/doctor/gastro/","消化器内科"),("/doctor/part/","非常勤医師"),("/doctor/gastro/","消化器内科")])
        self.assertEqual(len(out),2);self.assertEqual(out[0]["score"],100)
    def test_doctor_entry_from_gateway(self):
        out=self.links([("/doctor/","医師"),("/nurse/","看護師")],base="https://recruit.chibanishi-hp.or.jp/")
        self.assertEqual([x["url"] for x in out],[self.ROOT])
    def test_external_and_forms(self):
        self.assertEqual(self.links([("https://example.org/doctor/","医師募集"),("/doctor/apply","応募フォーム"),("/doctor/p.pdf","医師募集"),("/doctor/list","医師紹介"),("/doctor/training","専攻医募集"),("/doctor/nurse","看護師募集")]),[])
    def test_not_recruitment(self):
        self.assertEqual(self.links([("/about/","病院概要"),("/department/gastro","消化器内科"),("/news/","お知らせ")]),[])
    def test_wrong_base(self):
        self.assertEqual(self.links([("/doctor/gastro","医師募集")],base="https://other.org/"),[])
if __name__=="__main__":unittest.main()
