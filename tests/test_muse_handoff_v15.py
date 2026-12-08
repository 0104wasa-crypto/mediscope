import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pilot_v15 as pilot
import muse_handoff_v15 as handoff

def row():
    return {"facility_id":"hospital:123","name":"みどり病院","address":"東京都1-2-3","website":"https://example.org/",
            "prefecture":"東京都","facility_type":"hospital","sampling_stratum":"needs_review"}
def observation():
    r=pilot.blind_meta(row())
    return {"facility":r,"capture_status":"observed","result":{"manual_leads":[]},"pages":[
        {"url":"https://example.org/recruit","checked_at":"2026-12-08T16:00:00+00:00","truncated":False,
         "units":[{"text":"非常勤医師募集"},{"text":"現在募集中"},{"text":"勤務地：みどり病院"}],
         "sections":[{"heading":"非常勤医師募集","units":[{"text":"現在募集中"},{"text":"勤務地：みどり病院"}]}]}]}
def bundle():
    return pilot.make_bundles(observation())[0]
def facts():
    return {"kind":"jobs","kind_ids":["E001"],"jobs":[{"role_ids":["E001"],"recruitment_ids":["E002"],"date_ids":[],"condition_ids":["E001"],"workplace_ids":["E003"]}]}
def verdict():
    return {"kind":"jobs","kind_ids":["E001"],"jobs":[{"role_ids":["E001"],"status":"open_wording","status_ids":["E002"],"specialty":"","employment":"非常勤","field_ids":["E001"],"workplace":"みどり病院","workplace_ids":["E003"]}]}
def packet():
    b=bundle()
    return {"schema_version":"1.5","packet_digest":pilot.packet_digest([b]),"bundles":[b],
            "capture_manifest":[{"facility_id":b["facility_id"],"capture_status":"observed","manual_leads":0,"truncated_pages":0,"bundle_count":1,"page_count":1}]}
class HoldoutTests(unittest.TestCase):
    def test_fixed_stratification(self):
        rows=pilot.load_cohort()
        self.assertEqual(len(rows),24)
        self.assertEqual(sum(r["facility_type"]=="hospital" for r in rows),12)
    def test_blind_metadata(self):
        self.assertNotIn("sampling_stratum",pilot.blind_meta(row()))
    def test_jst_and_literal_ids(self):
        b=bundle()
        self.assertEqual(b["observation_date"],"2026-12-09")
        self.assertEqual([e["text"] for e in b["evidence"]],["非常勤医師募集","現在募集中","勤務地：みどり病院"])
    def test_split_preserves_units(self):
        with patch.object(pilot,"MAX_BUNDLE_BYTES",8):
            self.assertEqual(pilot.split_units(["abc","def","ghi"]),[["abc","def"],["ghi"]])
    def test_unknown_role_fallback_no_fabricated_heading(self):
        o=observation();p=o["pages"][0];p["sections"]=[];p["recruitment_context"]=True
        b=pilot.make_bundles(o)[0]
        self.assertEqual(b["evidence"][0]["text"],"非常勤医師募集")
        self.assertNotIn(b["heading"],[e["text"] for e in b["evidence"]])
    def test_manual_leads_retained_as_incomplete(self):
        o=observation();o["result"]["manual_leads"]=[{"url":"https://example.org/a.pdf"}]
        self.assertTrue(pilot.make_bundles(o)[0]["source_incomplete"])
    def test_exports_keep_unavailable_facility_and_blind_reference(self):
        with TemporaryDirectory() as tmp:
            out=Path(tmp);r2=dict(row(),facility_id="clinic:456",facility_type="clinic")
            summary=pilot.prepare_packets([row(),r2],[observation()],out)
            self.assertEqual(summary["facilities"],2)
            p=json.loads((out/"muse_input.json").read_text())
            self.assertEqual(len(p["capture_manifest"]),2)
            self.assertEqual(p["capture_manifest"][1]["capture_status"],"not_processed")
            self.assertNotIn("sampling_stratum",json.dumps(p))
            with (out/"independent_review.csv").open(encoding="utf-8-sig") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual([x["reference_status"] for x in rows],["",""])
            self.assertNotIn("sampling_stratum",rows[0])
    def test_missing_fact_never_blocks(self):
        p=packet();out=handoff.prepare_judge(p,{})
        self.assertEqual(out["bundles"][0]["source"],p["bundles"][0])
        self.assertEqual(out["bundles"][0]["facts_hint"]["kind"],"unknown")
        self.assertTrue(out["bundles"][0]["fact_issues"])
    def test_non_target_inconsistent_group(self):
        b=bundle();b["evidence"][0]["text"]="受付スタッフ募集"
        f=facts();f["kind"]="non_target"
        hint,issues=handoff.sanitize_facts(b,f)
        self.assertEqual(hint["jobs"],[])
        self.assertIn("unsupported_physician_group",issues)
    def test_missing_context_ref(self):
        hint,issues=handoff.sanitize_facts(bundle(),{"kind":"context","kind_ids":[],"jobs":[]})
        self.assertEqual(hint["kind"],"unknown")
        self.assertIn("missing_kind_evidence",issues)
    def test_bad_optional_ref_preserves_valid_role(self):
        f=facts();f["jobs"][0]["condition_ids"]=["非常勤","E001","E999","E001"]
        hint,issues=handoff.sanitize_facts(bundle(),f)
        self.assertEqual(hint["jobs"][0]["condition_ids"],["E001"])
        self.assertEqual(hint["jobs"][0]["role_ids"],["E001"])
        self.assertTrue(issues)
    def test_answer_digest_and_ids(self):
        p=packet()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"a.json"
            pilot.write_json(path,{"packet_digest":"wrong","results":[]})
            with self.assertRaises(ValueError):handoff.answers(path,p)
            pilot.write_json(path,{"packet_digest":p["packet_digest"],"results":[{"bundle_id":"unknown","answer":{}}]})
            with self.assertRaises(ValueError):handoff.answers(path,p)
    def test_candidate_not_verified_vacancy(self):
        p=packet();r=handoff.verify(p,{p["bundles"][0]["bundle_id"]:verdict()})
        self.assertEqual(r["facilities"][0]["prediction"],"target_open_candidate")
        self.assertFalse(r["facilities"][0]["verified_vacancy"])
    def test_missing_answer_unresolved(self):
        self.assertEqual(handoff.verify(packet(),{})["facilities"][0]["prediction"],"unresolved")
    def test_no_bundles_unresolved(self):
        p=packet();p["bundles"]=[]
        self.assertEqual(handoff.verify(p,{})["facilities"][0]["prediction"],"unresolved")
    def test_evaluation_counts_abstention_as_miss(self):
        report={"facilities":[{"facility_id":"a","prediction":"unresolved"},{"facility_id":"b","prediction":"target_open_candidate"},{"facility_id":"c","prediction":"unresolved"}]}
        ref={"evidence_urls":"https://example.org/","reviewed_at":"2026-12-09","scope_notes":"official site","evidence_quotes":"募集中","workplace_evidence":"勤務地"}
        rows=[dict(ref,facility_id="a",reference_status="target_open_wording"),dict(ref,facility_id="b",reference_status="target_open_wording"),{"facility_id":"c","reference_status":"unknown"}]
        out=handoff.evaluate(report,rows)
        self.assertEqual(out["recall_target_candidate"],0.5)
        self.assertEqual(out["precision_target_candidate"],1)
        self.assertEqual(out["known_reference_count"],2)
        self.assertEqual(out["counts"]["reference_unknown"],1)
        with self.assertRaises(ValueError):handoff.evaluate(report,rows[:2])
if __name__=="__main__":unittest.main()
