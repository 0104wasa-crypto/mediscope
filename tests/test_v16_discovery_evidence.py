import json
import unittest
from pathlib import Path
from types import SimpleNamespace
import pilot_v16 as p
import muse_scope_v16 as s

def bundle(lines,name="岡田病院",address="千葉県野田市柳沢221",identity=True):
    return {"facility_name":name,"facility_address":address,"source_order_verified":True,
            "scope_context":{"identity":{"body":{"name":identity,"address":identity,"phone":False}}},
            "evidence":[{"id":f"E{i+1:04}","text":line,"source_index":i,"unit_kind":"text"} for i,line in enumerate(lines)]}
def job(b,role,status,work=(),attr="unknown",state="open_wording",workplace=None):
    refs=lambda ids:[{"index":i,"quote":b["evidence"][i]["text"]} for i in ids]
    return {"role_evidence":refs(role),"status_evidence":refs(status),"workplace_evidence":refs(work),"attribution":attr,"status":state,"workplace":workplace}

class DiscoveryTests(unittest.TestCase):
    def test_physician_links_before_nursing(self):
        base="https://example.org/jobs/"
        page=SimpleNamespace(links=[("/kangobu/recruit/","看護師 採用情報"),("/jobs/j01/","常勤医師"),("/saiyo-nougeka/",""),("/jobs/j30/","医師事務作業補助者(常勤)"),("/jobs/?pager=1","次へ")])
        urls=[x["url"] for x in p.link_candidates(page,base)]
        self.assertEqual(urls[:2],["https://example.org/jobs/j01/","https://example.org/saiyo-nougeka/"])
        self.assertNotIn("https://example.org/jobs/?pager=1",urls)
    def test_nonjob_and_resident_not_prioritized(self):
        self.assertIsNone(p.priority("https://example.org/doctor/profile","医師紹介"))
        self.assertLess(p.priority("https://example.org/recruit/resident","研修医募集"),p.priority("https://example.org/recruit/doctor","医師募集"))
    def test_external_needs_exact_approved_link(self):
        a={("f","https://example.org/jobs","https://group.example.com/recruit")}
        self.assertTrue(p.allowed_external("f","https://example.org/jobs","https://group.example.com/recruit",a))
        self.assertFalse(p.allowed_external("other","https://example.org/jobs","https://group.example.com/recruit",a))
        self.assertFalse(p.allowed_external("f","https://example.org/other","https://group.example.com/recruit",a))
        self.assertFalse(p.allowed_external("f","https://example.org/jobs","https://group.example.com/other",a))
    def test_window_covers_all_units_in_order(self):
        units=[{"text":str(i)*8} for i in range(30)]
        ws=list(p.windows(units,40,2))
        self.assertEqual(set(i for a,b in ws for i in range(a,b)),set(range(30)))
        self.assertTrue(all(a<b for a,b in ws))
        self.assertTrue(all(ws[i+1][0]<ws[i][1] for i in range(len(ws)-1)))
    def test_named_subject_multiline(self):
        b=bundle(["岡田病院では","医師、看護師・准看護師、看護補助者を","募集しております。"])
        j=job(b,[1],[2])
        self.assertEqual(s.classify_scope(b,j),("named_recruiter_candidate",["E0001","E0002","E0003"]))
    def test_other_branch_never_promoted_from_page_identity(self):
        b=bundle(["騎西病院では","常勤医師を","募集しております。"],name="さきたまクリニック")
        j=job(b,[1],[2])
        self.assertEqual(s.classify_scope(b,j)[0],"page_identity_review")
        j["attribution"]="other_facility"
        self.assertEqual(s.classify_scope(b,j)[0],"other_facility")
    def test_contact_and_bare_name_not_workplace(self):
        b=bundle(["岡田病院","医師を募集しております。","連絡先 | 岡田病院 千葉県野田市柳沢221"])
        j=job(b,[1],[1],[2],workplace="岡田病院")
        self.assertEqual(s.classify_scope(b,j)[0],"unresolved")
    def test_unverified_adjacency_not_promoted(self):
        b=bundle(["岡田病院では","医師を","募集しております。"])
        b["evidence"][2]["source_index"]=30
        self.assertEqual(s.classify_scope(b,job(b,[1],[2]))[0],"page_identity_review")
    def test_scope_conflict_and_closed(self):
        b=bundle(["岡田病院では","関連施設に勤務する医師を","募集しております。"])
        self.assertEqual(s.classify_scope(b,job(b,[1],[2]))[0],"page_identity_review")
        self.assertEqual(s.classify_scope(b,job(b,[1],[2],state="closed"))[0],"not_open")
    def test_explicit_multisite_is_option_only(self):
        b=bundle(["医師を募集しております。","勤務地 | さくら病院 または 岡田病院 千葉県野田市柳沢221"])
        self.assertEqual(s.classify_scope(b,job(b,[0],[0],[1],workplace="岡田病院"))[0],"target_option_candidate")
        b["evidence"][1]["text"]="勤務地 | さくら病院 または 岡田病院 千葉県野田市柳沢2210"
        self.assertEqual(s.classify_scope(b,job(b,[0],[0],[1],workplace="岡田病院"))[0],"unresolved")
    def test_saved_replay_if_present(self):
        f=Path("prior/v15_holdout_report/observations.jsonl")
        if not f.exists():self.skipTest("saved artifact not loaded")
        obs=[json.loads(x) for x in f.read_text().splitlines()]
        self.assertEqual(len(obs),24)
        pages=0;units=0
        for o in obs:
            bs=p.make_bundles(o)
            for pi,page in enumerate(o["pages"],1):
                pages+=1;units+=len(page["units"])
                found={e["source_index"]:e["text"] for b in bs if b["bundle_id"].split(":")[-2]==f"p{pi}" for e in b["evidence"]}
                self.assertEqual(found,{i:u["text"] for i,u in enumerate(page["units"])})
        okada=next(o for o in obs if o["facility"]["facility_id"]=="hospital:1211202259400")
        bs=p.make_bundles(okada);self.assertTrue(any("岡田病院では" in [e["text"] for e in b["evidence"]] and any("医師、看護師" in e["text"] for e in b["evidence"]) and "募集しております。" in [e["text"] for e in b["evidence"]] for b in bs))
        niiza=next(o for o in obs if o["facility"]["facility_id"]=="hospital:1111100722200")
        leads=niiza["result"]["manual_leads"];ranked=sorted(leads,key=lambda l:-(p.priority(l["url"],l["link_label"],l["from_url"]) or 0))
        self.assertEqual(ranked[0]["url"],"https://niizashiki-hp.jp/jobs/j01/")
        print(json.dumps({"replay_pages":pages,"replay_body_units":units,"retained_body_units":units,"okada_multiline_preserved":True,"niiza_physician_link_ranked_first":True},ensure_ascii=False))
if __name__=="__main__":unittest.main()
