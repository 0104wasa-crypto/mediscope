"""Page-local DOM boundaries. Review-only, never vacancy verification."""
from copy import deepcopy
from structured_evidence_v13 import Structure
from pilot_v20_capture import StructuredPageV20

class BoundaryStructure(Structure):
    def __init__(self,html):
        self.table_stack=[];self.table_count=0;self.heading_count=0
        self.heading_path=[];self.integrity=True
        super().__init__(html)
        if self.table_stack or any(t[0] in ("table","tr","td","th") and not t[1] for t in self.stack):
            self.integrity=False
        for u in self.units:
            u["structure_integrity"]=bool(self.integrity and not self.truncated)
    def handle_starttag(self,tag,attrs):
        visible=not self.hidden()
        if visible and tag=="tr" and self.row is not None:
            self.integrity=False
        if visible and tag in ("td","th") and self.cell is not None:
            self.integrity=False
        super().handle_starttag(tag,attrs)
        if self.hidden() or not visible:return
        if tag=="table":
            if self.table_stack:self.integrity=False
            self.table_count+=1
            self.table_stack.append({"id":"T%04d"%self.table_count,"rows":0})
        elif tag=="tr":
            if not self.table_stack:self.integrity=False
            else:self.table_stack[-1]["rows"]+=1
    def handle_endtag(self,tag):
        visible=not self.hidden()
        if visible and tag=="table" and (self.row is not None or not self.table_stack):
            self.integrity=False
        if visible and tag=="tr" and self.cell is not None:self.integrity=False
        super().handle_endtag(tag)
        if visible and tag=="table" and self.table_stack:self.table_stack.pop()
        # If malformed nesting removed a visible table without its end tag,
        # invalidate the structural proof rather than assigning a new row to it.
        active=sum(t[0]=="table" and not t[1] for t in self.stack)
        if active!=len(self.table_stack):self.integrity=False
    def emit(self,kind,text="",**extra):
        before=len(self.units)
        super().emit(kind,text,**extra)
        if len(self.units)==before:return
        u=self.units[-1]
        if kind=="heading":
            level=u["level"];self.heading_count+=1
            self.heading_path=[h for h in self.heading_path if h["level"]<level]
            self.heading_path.append({"id":"H%04d"%self.heading_count,"level":level,"text":u["text"]})
        u["heading_path"]=deepcopy(self.heading_path)
        if kind=="table_row":
            if not self.table_stack:
                self.integrity=False
                u.update(table_id=None,row_index=None)
            else:
                t=self.table_stack[-1];u.update(table_id=t["id"],row_index=t["rows"])
        else:u.update(table_id=None,row_index=None)

class StructuredPageV23(StructuredPageV20):
    def __init__(self,html):
        super().__init__(html)
        st=BoundaryStructure(html)
        if st.units:
            self.structure=st
            self.fallback_mode="none"
        else:
            # Reuse legacy fallback, but never fabricate a table or heading.
            for u in self.structure.units:
                u.update(structure_integrity=False,table_id=None,row_index=None,heading_path=[])
        self.structure_integrity=bool(st.units and st.integrity and not st.truncated)

def annotate_evidence(bundle,page):
    """Check literal source unit, then attach structural provenance."""
    for e in bundle["evidence"]:
        i=e["source_index"];u=page["units"][i]
        if e["text"]!=u["text"] or e["unit_kind"]!=u["kind"]:
            raise ValueError("source unit mismatch")
        e["structure"]={k:deepcopy(u.get(k)) for k in ("structure_integrity","table_id","row_index","heading_path")}
        e["structure"].update(page_url=page["url"],checked_at=page["checked_at"])
        if u["kind"]=="table_row":e["structure"]["cells"]=deepcopy(u["cells"])
        if not page.get("structure_integrity",False) or page.get("truncated"):
            e["structure"]["structure_integrity"]=False
    return bundle

def same_table(a,b):
    """Only structural relationship; neither a job pair nor a vacancy verdict."""
    if not a.get("structure_integrity") or not b.get("structure_integrity"):return False
    if not a.get("page_url") or not a.get("checked_at") or a["page_url"]!=b.get("page_url") or a["checked_at"]!=b.get("checked_at"):return False
    if not a.get("table_id") or a["table_id"]!=b.get("table_id"):return False
    if a.get("heading_path")!=b.get("heading_path"):return False
    return isinstance(a.get("row_index"),int) and isinstance(b.get("row_index"),int) and a["row_index"]!=b["row_index"]
