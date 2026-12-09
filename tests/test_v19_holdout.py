import json,tempfile,unittest
from pathlib import Path
import pilot_v19 as p

class HoldoutTests(unittest.TestCase):
 def test_cohort(self):
    rows=p.load_rows();self.assertEqual(len(rows),100)
 def fixture(self):
    f={"facility_id":"clinic:example","name":"架空クリニック","address":"東京都架空町1-2-3","website":"https://example.org/","prefecture":"東京都","facility_type":"clinic"}
    e=[{"id":"E0001","text":"医師を募集しております","source_index":0,"unit_kind":"text"}]
    page={"url":f["website"],"identity":{"whole_page":{"name":True,"address":True}},"identity_context":["架空クリニック"],"checked_at":"2026-12-09T00:00:00+00:00","requested_url":f["website"],"from_url":None,"root_url":f["website"],"root_provenance":"master","external_source_edge":None}
    b={"bundle_id":"b1","facility_id":f["facility_id"],"url":page["url"],"observation_date":"2026-12-09","source_incomplete":False,"evidence":e}
    o={"facility":f,"capture_status":"observed","result":{"official_status":"verified_name_match","manual_leads":[]},"pages":[page],"roots":[]}
    q={"facilities":[f],"capture_manifest":[{"facility_id":f["facility_id"],"bundle_count":1}],"bundles":[b],"packet_digest":p.packet_digest([b])}
    return q,[o]
 def test_all_sources_preserved(self):
    q,o=self.fixture();fs,man=p.audit_facilities(q,o)
    self.assertEqual(fs[0]["sources"][0]["evidence"],q["bundles"][0]["evidence"])
    self.assertEqual(fs[0]["page_index"][0]["requested_url"],o[0]["pages"][0]["requested_url"])
    self.assertNotIn("sampling_stratum",json.dumps(fs))
    self.assertEqual(man[0]["source_count"],1)
 def test_no_source_facility_kept_in_manifest(self):
    q,o=self.fixture();q["bundles"]=[];q["packet_digest"]=p.packet_digest([]);q["capture_manifest"][0]["bundle_count"]=0
    o[0]["pages"]=[];o[0]["capture_status"]="not_retried"
    fs,man=p.audit_facilities(q,o)
    self.assertFalse(fs);self.assertEqual(man[0]["capture_status"],"not_retried")
 def test_mismatch_fails(self):
    q,o=self.fixture();q["bundles"][0]["evidence"][0]["text"]="changed"
    with self.assertRaises(ValueError):p.audit_facilities(q,o)
 def test_unknown_url_fails(self):
    q,o=self.fixture();q["bundles"][0]["url"]="https://example.org/else";q["packet_digest"]=p.packet_digest(q["bundles"])
    with self.assertRaises(ValueError):p.audit_facilities(q,o)
 def test_packet_preserves_facility(self):
    q,o=self.fixture();fs,_=p.audit_facilities(q,o)
    with tempfile.TemporaryDirectory() as d:
        idx=p.packets(fs,d);packet=json.loads((Path(d)/idx[0]["filename"]).read_text(encoding="utf-8"))
        self.assertEqual(packet["schema_version"],"1.8-audit")
        self.assertEqual(packet["packet_digest"],p.packet_digest(packet["facilities"]))
        self.assertEqual(packet["facilities"],fs)
 def test_oversized_flag(self):
    q,o=self.fixture();fs,_=p.audit_facilities(q,o);fs[0]["sources"][0]["evidence"][0]["text"]="x"*(p.MAX_BYTES+1)
    with tempfile.TemporaryDirectory() as d:
        self.assertTrue(p.packets(fs,d)[0]["oversized_single_facility"])
 def test_workflow_project_matches_api_guard(self):
    import re
    from unittest.mock import patch
    workflow=Path(".github/workflows/v19-holdout.yml").read_text(encoding="utf-8")
    url=re.search(r"(?m)^\s*SUPABASE_URL:\s*(\S+)\s*$",workflow).group(1)
    # Exercise the actual API guard without opening a network connection or loading real credentials.
    with patch.dict(p.os.environ,{"SUPABASE_URL":url,"SUPABASE_SERVICE_ROLE_KEY":"sb_secret_offline_test"}), patch.object(p.discover,"build_opener") as opener:
        opener.return_value.open.return_value.__enter__.return_value.read.return_value=b"[]"
        self.assertEqual(p.discover.api("facilities",{"select":"facility_id","limit":1}),[])
        opener.return_value.open.assert_called_once()
if __name__=="__main__":unittest.main()
