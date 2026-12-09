import unittest,copy
from v24_detail import prove
def fixture():
    f={"facility_id":"clinic:test","name":"医療法人架空会　架空クリニック","address":"東京都架空区架空町二丁目４８－１架空ビル２階","website":"https://clinic.example/"}
    t="2026-12-09T01:00:00+00:00";root=f["website"];ext="https://group.example/recruit/";job=ext+"job/"
    def page(url,prov,units,parent=None,edge=None,links=()):
        return {"url":url,"requested_url":url,"root_url":root if prov=="master" else ext,"from_url":parent,"external_source_edge":edge,"root_provenance":prov,"checked_at":t,"identity":{"whole_page":{"name":True,"phone":True}},"units":units,"observed_links":list(links),"structure_integrity":True,"fallback_mode":"none","truncated":False}
    def unit(text,kind="text",hp=()):
        return {"text":text,"kind":kind,"heading_path":list(hp),"structure_integrity":True}
    h=[{"id":"H0001","level":1,"text":"架空クリニック 医師（常勤）の求人情報"}];req=h+[{"id":"H0002","level":2,"text":"募集要項"}];flow=h+[{"id":"H0003","level":2,"text":"採用フロー"}]
    units=[unit(h[0]["text"],"heading",h),unit("募集要項","heading",req)]+[unit(x,hp=req) for x in ["募集職種","医師（常勤）","募集事業所","医療法人架空会 架空クリニック","勤務地","〒123-4567 東京都架空区架空町2丁目48-1架空ビル2階","雇用形態","常勤"]]+[unit("採用フロー","heading",flow),unit("ご応募ください。",hp=flow)]
    e={"from_url":root,"url":ext,"link_label":"採用情報"};l={"from_url":ext,"url":job,"link_label":"医師（常勤）"}
    pages=[page(root,"master",[unit("架空クリニックでは医師を随時募集しています。")],links=[e]),page(ext,"reviewed_external_link",[],edge=e,links=[l]),page(job,"reviewed_external_link",units,ext,e)]
    obs={"facility":f,"pages":pages,"result":{"official_status":"verified_name_match"}}
    def source(p,sid):
        return {"source_id":sid,"url":p["url"],"observation_date":"2026-12-09","evidence":[{"id":f"E{i+1:04d}","text":u["text"],"unit_kind":u["kind"],"source_index":i} for i,u in enumerate(p["units"])]}
    fac={"facility":f,"sources":[source(pages[0],"S01"),source(pages[2],"S02")]}
    r=lambda i:f"S02:E{i+1:04d}"
    j={"status":"open_wording","scope":"explicit_target","role_refs":[r(3)],"status_refs":["S01:E0001",r(11)],"scope_refs":[r(i) for i in [4,5,6,7]],"field_refs":[r(9)],"conflict_refs":[],"workplace":"架空クリニック","employment":"常勤","option_relation":"single","employment_options":[{"value":"常勤","refs":[r(9)]}]}
    a={"facility_id":f["facility_id"],"reviewed_source_ids":["S01","S02"],"jobs":[j]}
    return fac,a,obs
def set_text(f,o,i,v):
    o["pages"][2]["units"][i]["text"]=v;f["sources"][1]["evidence"][i]["text"]=v
class TestDetail(unittest.TestCase):
    def test_positive(self):
        f,a,o=fixture();x=prove(f,a,o)[0]
        self.assertEqual(x["proof"]["employment"],"常勤");self.assertFalse(x["auto_publish"])
    def test_other_workplace(self):
        f,a,o=fixture();set_text(f,o,5,"他院");self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_wrong_address(self):
        f,a,o=fixture();set_text(f,o,7,"東京都架空区架空町2丁目48-2架空ビル2階");self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_not_fulltime(self):
        f,a,o=fixture();set_text(f,o,9,"非常勤");self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_group_scope(self):
        f,a,o=fixture();a["jobs"][0]["scope"]="explicit_option";self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_no_link(self):
        f,a,o=fixture();o["pages"][0]["observed_links"]=[];self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_no_current_wording(self):
        f,a,o=fixture();o["pages"][0]["units"][0]["text"]="医師紹介";f["sources"][0]["evidence"][0]["text"]="医師紹介";self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_closed(self):
        f,a,o=fixture();set_text(f,o,11,"募集は終了しました。");self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_cross_section(self):
        f,a,o=fixture();o["pages"][2]["units"][7]["heading_path"]=[];self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_partial(self):
        f,a,o=fixture();a["reviewed_source_ids"]=["S02"]
        with self.assertRaises(ValueError):prove(f,a,o)
    def test_changed_text(self):
        f,a,o=fixture();f["sources"][1]["evidence"][0]["text"]="fake"
        with self.assertRaises(ValueError):prove(f,a,o)
    def test_duplicate_label(self):
        f,a,o=fixture();u=copy.deepcopy(o["pages"][2]["units"][4:6]);o["pages"][2]["units"]+=u
        for i,v in enumerate(u,12):f["sources"][1]["evidence"].append({"id":f"E{i+1:04d}","source_index":i,"text":v["text"],"unit_kind":v["kind"]})
        self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_fallback(self):
        f,a,o=fixture();o["pages"][2]["fallback_mode"]="legacy_body_review_only";self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_role_not_physician(self):
        f,a,o=fixture();set_text(f,o,3,"医師事務");self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_omitted_unit(self):
        f,a,o=fixture();f["sources"][1]["evidence"].pop()
        with self.assertRaises(ValueError):prove(f,a,o)
    def test_unreviewed_master_fallback(self):
        f,a,o=fixture();o["pages"][0]["fallback_mode"]="legacy_body_review_only"
        self.assertIsNone(prove(f,a,o)[0]["proof"])
    def test_stale_master(self):
        f,a,o=fixture();v="2025年12月現在、架空クリニックでは医師を随時募集しています。";o["pages"][0]["units"][0]["text"]=v;f["sources"][0]["evidence"][0]["text"]=v
        self.assertIsNone(prove(f,a,o)[0]["proof"])
if __name__=="__main__":unittest.main()
