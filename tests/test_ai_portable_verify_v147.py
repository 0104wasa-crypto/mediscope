import unittest
from ai_portable_verify_v147 import restore_order, repair, validate, old_asof
from datetime import date

def item(lines,**extra):
    return dict({"facility_id":"test","facility_name":"みどり病院","observation_date":"2026-12-06","section_id":"1",
        "url":"https://example.org/recruit","heading":lines[0],"source_incomplete":False,
        "source_order_verified":True,"evidence":[{"id":f"E{i+1:03d}","text":x} for i,x in enumerate(lines)]},**extra)
def job(**extra):
    return dict({"role_ids":["E001"],"status":"open_wording","status_ids":["E002"],"specialty":"","employment":"",
                 "field_ids":[],"workplace":"","workplace_ids":[]},**extra)
def ans(*jobs,kind="jobs",ids=None):
    return {"kind":kind,"kind_ids":ids if ids is not None else ["E001"],"jobs":list(jobs)}
class PortableTests(unittest.TestCase):
    def test_old_asof(self):
        self.assertTrue(old_asof("２０２２年９月現在、非常勤医師を募集中",date(2026,12,6)))
        self.assertTrue(old_asof("令和5年4月時点",date(2026,12,6)))
        self.assertFalse(old_asof("2027年1月勤務開始予定",date(2026,12,6)))
        self.assertFalse(old_asof("2026年12月現在",date(2026,12,6)))
    def test_historical_repair_and_no_mutation(self):
        i=item(["医師採用情報","２０２２年９月現在、非常勤医師の募集を行っております。"])
        raw=ans(job())
        r=validate(i,raw)["section"]["jobs"][0]
        self.assertEqual(r["status"],"historical")
        self.assertEqual(r["employment"],"非常勤")
        self.assertEqual(raw["jobs"][0]["status"],"open_wording")
    def test_non_target_missing_reference(self):
        i=item(["受付スタッフ募集","業務内容 | 会計"])
        r=validate(i,ans(kind="non_target",ids=[]))
        self.assertEqual(r["section"]["kind"],"non_target")
    def test_no_nontarget_repair_in_mixed_section(self):
        i=item(["受付スタッフ募集","非常勤医師募集"])
        fixed,changes=repair(i,ans(kind="non_target",ids=[]))
        self.assertEqual(fixed["kind_ids"],[])
    def test_closed_physician_employment(self):
        i=item(["非常勤医師の方は現在募集しておりません。"])
        r=validate(i,ans(job(status="closed",status_ids=["E001"])))["section"]["jobs"][0]
        self.assertEqual(r["status"],"closed")
        self.assertEqual(r["employment"],"非常勤")
    def test_multiple_employment_no_inference(self):
        i=item(["常勤医師・非常勤医師募集","募集終了"])
        fixed,_=repair(i,ans(job(status="closed")))
        self.assertEqual(fixed["jobs"][0]["employment"],"")
    def test_headcount_requirements(self):
        i=item(["職種 | 医師","募集人員 | 若干名","業務内容 | 外来","給与 | 応相談"])
        r=validate(i,ans(job()))["section"]["jobs"][0]
        self.assertEqual(r["status"],"requirements_only")
    def test_headcount_only_not_requirements(self):
        i=item(["職種 | 医師","募集人員 | 若干名"])
        fixed,_=repair(i,ans(job()))
        self.assertEqual(fixed["jobs"][0]["status"],"open_wording")
    def test_competing_role_blocks_repair(self):
        i=item(["職種 | 医師","募集人員 | 若干名","業務内容 | 外来","給与 | 応相談","看護師募集"])
        fixed,_=repair(i,ans(job()))
        self.assertEqual(fixed["jobs"][0]["status"],"open_wording")
    def test_workplace_repair_requires_original_order(self):
        i=item(["医師募集","現在募集中","勤務地","みどり病院"])
        raw=ans(job(workplace="みどり病院",workplace_ids=["E004"]))
        r=validate(i,raw)["section"]["jobs"][0]
        self.assertEqual(r["attribution"],"target_candidate")
        r=validate(dict(i,source_order_verified=False),raw)["section"]["jobs"][0]
        self.assertEqual(r["attribution"],"unknown")
    def test_restore_original_order_and_keep_ids(self):
        i=item(["医師募集","みどり病院","勤務地"],source_order_verified=False)
        section={"heading":"医師募集","units":[{"text":"医師募集"},{"text":"勤務地"},{"text":"みどり病院"},{"text":"給与 | 応相談"}]}
        rows=[{"cohort":{"facility_id":"test"},"structured_pages":[{"url":i["url"],"sections":[section]}]}]+[
            {"cohort":{"facility_id":str(j)},"structured_pages":[]} for j in range(59)]
        r=restore_order([i],rows)[0]
        self.assertTrue(r["source_order_verified"])
        self.assertEqual([e["id"] for e in r["evidence"]],["E001","E003","E002","E004"])
        rows[0]["structured_pages"][0]["sections"]=[section,section]
        r=restore_order([i],rows)[0]
        self.assertFalse(r["source_order_verified"])
        self.assertEqual(r["evidence"],i["evidence"])
if __name__=="__main__":unittest.main()
