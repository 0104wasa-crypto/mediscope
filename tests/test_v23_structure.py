import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import pilot_v23 as p
from v23_structure import BoundaryStructure,StructuredPageV23,annotate_evidence,same_table

class StructuralTests(unittest.TestCase):
    def parsed(self,html):
        s=BoundaryStructure(html);self.assertTrue(s.integrity)
        return s
    def test_distinct_adjacent_tables(self):
        s=self.parsed("<h2>医師採用</h2><table><tr><th>診療科</th><td>内科</td></tr></table><table><tr><th>雇用形態</th><td>常勤</td></tr></table>")
        rows=[u for u in s.units if u["kind"]=="table_row"]
        self.assertEqual([u["table_id"] for u in rows],["T0001","T0002"])
    def test_same_table_spans_and_heading(self):
        s=self.parsed("<h1>採用情報</h1><h2>医師</h2><table><tr><th rowspan='2'>内科</th><td>常勤</td></tr><tr><td>非常勤</td></tr></table><h2>看護師</h2><p>募集</p>")
        rows=[u for u in s.units if u["kind"]=="table_row"]
        self.assertEqual([u["row_index"] for u in rows],[1,2])
        self.assertEqual(rows[0]["cells"][0]["rowspan"],2)
        self.assertEqual([h["text"] for h in rows[0]["heading_path"]],["採用情報","医師"])
        self.assertEqual([h["text"] for h in s.units[-1]["heading_path"]],["採用情報","看護師"])
        page={"units":s.units,"structure_integrity":True,"url":"https://example.org/a","checked_at":"2026-12-09T01:00:00+00:00"}
        b={"evidence":[{"source_index":i,"text":u["text"],"unit_kind":u["kind"]} for i,u in enumerate(s.units)]}
        annotate_evidence(b,page);a,c=[e["structure"] for e in b["evidence"] if e["unit_kind"]=="table_row"]
        self.assertTrue(same_table(a,c))
        d=deepcopy(c);d["page_url"]="https://example.org/b";self.assertFalse(same_table(a,d))
        d=deepcopy(c);d["checked_at"]="2026-12-10T01:00:00+00:00";self.assertFalse(same_table(a,d))
        d=deepcopy(c);d["table_id"]="T0002";self.assertFalse(same_table(a,d))
    def test_nested_and_malformed_not_proofs(self):
        for html in ("<table><tr><td><table><tr><td>内科</td></tr></table></td></tr></table>","<table><tr><td>内科","<tr><td>内科</td></tr>"):
            with self.subTest(html=html):
                s=BoundaryStructure(html);self.assertFalse(s.integrity)
                self.assertTrue(all(not u["structure_integrity"] for u in s.units))
    def test_hidden_table_not_visible(self):
        s=self.parsed("<table hidden><tr><td>偽求人</td></tr></table><table><tr><td>医師募集</td></tr></table>")
        self.assertEqual([u["text"] for u in s.units],["医師募集"])
        self.assertEqual(s.units[0]["table_id"],"T0001")
    def test_fallback_not_structure(self):
        doc=StructuredPageV23("<body><a href='/recruit'>医師募集</a></body>")
        self.assertNotEqual(doc.fallback_mode,"none")
        self.assertFalse(doc.structure_integrity)
        self.assertTrue(all(not u["structure_integrity"] and u["table_id"] is None for u in doc.structure.units))
    def test_annotation_rejects_changed_literal(self):
        page={"units":[{"text":"医師募集","kind":"text"}],"structure_integrity":True,"url":"https://example.org/","checked_at":"2026-12-09T01:00:00+00:00"}
        with self.assertRaises(ValueError):annotate_evidence({"evidence":[{"source_index":0,"text":"内科募集","unit_kind":"text"}]},page)
    def test_exact_approved_edge_only(self):
        fid,src,dst,label=p.REVIEWED[0];d=SimpleNamespace(links=[(dst,label),(dst+"other",label)])
        got=p.links_for(d,src,src,False,p.APPROVED,fid)
        self.assertIn(dst,{x["url"] for x in got if x["score"]==65})
        self.assertNotIn(dst+"other",{x["url"] for x in got if x["score"]==65})
        self.assertFalse(any(x["score"]==65 for x in p.links_for(d,src,src,True,p.APPROVED,fid)))
        self.assertFalse(any(x["score"]==65 for x in p.links_for(d,src,src,False,p.APPROVED,"wrong")))
        self.assertFalse(any(x["score"]==65 for x in p.links_for(SimpleNamespace(links=[(dst,"別のラベル")]),src,src,False,p.APPROVED,fid)))
    def test_cohort_and_project_guard(self):
        self.assertEqual(len(p.load_rows()),12);self.assertEqual(len(p.APPROVED),5)
        import re
        y=Path(".github/workflows/v23-structured-corporate.yml").read_text(encoding="utf-8")
        url=re.search(r"(?m)^\s*SUPABASE_URL:\s*(\S+)\s*$",y).group(1)
        with patch.dict(p.os.environ,{"SUPABASE_URL":url,"SUPABASE_SERVICE_ROLE_KEY":"sb_secret_offline_test"}),patch.object(p.discover,"build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=b"[]"
            self.assertEqual(p.discover.api("facilities",{"select":"facility_id","limit":1}),[])
    def test_denied_no_retry(self):
        row=p.load_rows()[0]
        o=p.capture(lambda *a:self.fail("no network"),row,{p.live.host(row["website"])},999999999,None)
        self.assertEqual(o["result"]["reason"],"denied_host_no_retry")
    def test_packet_contains_exact_table_metadata(self):
        r=p.load_rows()[0];f=p.blind_meta(r);url=f["website"]
        doc=StructuredPageV23("<h2>医師募集</h2><table><tr><th>職種</th><td>内科医師</td></tr><tr><th>雇用形態</th><td>常勤</td></tr></table>")
        pg={"url":url,"checked_at":"2026-12-09T01:02:03+00:00","root_url":url,"root_provenance":"master","from_url":None,"requested_url":url,"identity":{},"identity_context":[],"fallback_mode":"none","scope_outside_master_path":False,"structure_integrity":doc.structure_integrity,"units":doc.structure.units}
        pkt,fs,man=p.make_packet([r],[{"facility":f,"capture_status":"observed","result":{"manual_leads":[]},"pages":[pg],"roots":[]}])
        rows=[e for s in fs[0]["sources"] for e in s["evidence"] if e["unit_kind"]=="table_row"]
        self.assertEqual(len(rows),2)
        self.assertTrue(same_table(rows[0]["structure"],rows[1]["structure"]))
        self.assertEqual(rows[0]["structure"]["cells"][1]["text"],"内科医師")
if __name__=="__main__":unittest.main()
