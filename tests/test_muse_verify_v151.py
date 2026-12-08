import copy
import hashlib
import json
import unittest
from datetime import date
import muse_verify_v151 as v

class VerifyTests(unittest.TestCase):
    def test_role_aliases(self):
        self.assertTrue(v.medical_role("麻酔科医","麻酔科医も募集しています"))
        self.assertTrue(v.medical_role("Urologist","Recruiting urologists"))
        self.assertTrue(v.medical_role("放射線診断専門医 必須","応募条件 | 放射線診断専門医"))
        self.assertTrue(v.medical_role("月曜日の内科外来","給与 | 医師免許取得後、満5年"))
        for text in ("歯科医師","専攻医","physician assistant","dentist","看護師","放射線診断専門医の紹介"):
            self.assertFalse(v.medical_role(text,"募集要項"),text)
    def test_english_same_specialty(self):
        self.assertTrue(v.english_open("Urologist","Recruiting urologists","Urology"))
        self.assertTrue(v.english_open("Physicians we are recruiting\nUrologist","We are inviting applications from physicians.\nSpecialty | [Urgent] Urology","Urology"))
        self.assertFalse(v.english_open("Urologist","Recruiting obstetrician-gynecologists","Urology"))
        self.assertFalse(v.english_open("Urologist","Not recruiting urologists","Urology"))
    def test_historical_month(self):
        now=date(2026,12,9)
        self.assertTrue(v.prior_asof("医師 募集中（２０２６年６月現在）",now))
        self.assertTrue(v.prior_asof("医師 募集中（令和8年12月1日現在）",now))
        self.assertFalse(v.prior_asof("医師 募集中（2026年12月現在）",now))
        self.assertFalse(v.prior_asof("2020年開院。医師を募集しております。",now))
        self.assertFalse(v.prior_asof("医師 募集中 | 看護師 募集中（2025年6月現在）",now))
    def test_workplace_exact_address(self):
        b={"facility_name":"さくらクリニック","facility_address":"東京都中央区銀座１－２－３"}
        def check(t,n):return v.labeled_target(b,n,[{"quote":t}])
        self.assertTrue(check("勤務地 | さくらクリニック 〒123-4567 東京都中央区銀座1-2-3 1F","さくらクリニック 〒123-4567 東京都中央区銀座1-2-3 1F"))
        self.assertFalse(check("勤務地 | さくらクリニック 東京都中央区銀座1-2-30","さくらクリニック 東京都中央区銀座1-2-30"))
        self.assertFalse(check("勤務地 | さくらクリニック または はなクリニック","さくらクリニック"))
        self.assertFalse(check("応募先 | さくらクリニック 東京都中央区銀座1-2-3","さくらクリニック"))
        self.assertFalse(check("さくらクリニック 東京都中央区銀座1-2-3","さくらクリニック"))
        self.assertTrue(v.labeled_target({"facility_name":"独立行政法人国立病院機構さくら病院","facility_address":""},"さくら病院",[{"quote":"勤務地 | さくら病院"}]))
    def test_recover_no_unsupported_open(self):
        b={"observation_date":"2026-12-09"}
        byid={"E001":{"index":0,"quote":"Urologist"},"E002":{"index":1,"quote":"Recruiting obstetrician-gynecologists"}}
        raw={"role_ids":["E001"],"status_ids":["E002"],"status":"open_wording","field_ids":[],"workplace_ids":[],"specialty":"","employment":"","workplace":""}
        result=v.recover(b,raw,byid)
        self.assertEqual(result["status"],"unknown")
        self.assertFalse(result["verified_vacancy"])
        raw["status_ids"]=["E999"]
        with self.assertRaises(ValueError):v.recover(b,raw,byid)
    def test_overlay_preserves_unknown_facility_and_recovers_role(self):
        b={"bundle_id":"b","facility_id":"f","facility_name":"さくら病院","observation_date":"2026-12-09","evidence":[{"id":"E001","text":"麻酔科医を募集しています。"}]}
        digest=hashlib.sha256(json.dumps([b],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        packet={"bundles":[b],"packet_digest":digest}
        answers={"packet_digest":digest,"results":[{"bundle_id":"b","answer":{"kind":"jobs","jobs":[{"role_ids":["E001"],"status_ids":["E001"],"status":"open_wording","field_ids":["E001"],"workplace_ids":[],"specialty":"麻酔科","employment":"","workplace":""}]}}]}
        baseline={"packet_digest":digest,"records":[{"bundle_id":"b","facility_id":"f","section":{"jobs":[],"kind":"unknown","issues":["physician_evidence_missing"]}}],"facilities":[{"facility_id":"f","prediction":"unresolved","candidate_records":0}],"summary":{}}
        saved=copy.deepcopy(baseline);out=v.improve(packet,answers,baseline)
        self.assertEqual(baseline,saved)
        self.assertEqual(out["changes"],{"role_recovered":1})
        self.assertEqual(out["records"][0]["section"]["jobs"][0]["status"],"open_wording")
        self.assertEqual(out["facilities"][0]["prediction"],"unresolved")
        self.assertFalse(out["independent_accuracy_verified"])
        with self.assertRaises(ValueError):v.improve(packet,dict(answers,packet_digest="wrong"),baseline)
if __name__=="__main__":unittest.main()
