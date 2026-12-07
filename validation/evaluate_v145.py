"""Development checks derived from the same saved evidence; not held-out truth."""
import argparse
import json
from pathlib import Path
from collections import Counter

# One expected signal per check, not a complete independent vacancy label.
CHECKS=[
("clinic:1322136900720","1","open_wording","employment","常勤"),
("clinic:1322136900720","2","open_wording","employment","非常勤"),
("clinic:1322136200403","1","non_target",None,None),
("clinic:1322136900409","1","historical",None,None),
("clinic:1322136800114","1","non_target",None,None),
("clinic:1322136800114","3","closed",None,None),
("clinic:1322136900344","1","closed",None,None),
("clinic:1221230000046","1","open_wording",None,None),
("clinic:1221230000046","4","context",None,None),
("clinic:1121102074100","1","open_wording","employment","非常勤"),
("clinic:1421408875400","1","open_wording","employment","常勤"),
("clinic:1421408875400","2","closed","employment","非常勤"),
("clinic:1322137616170","5","closed",None,None),
("hospital:1311130500550","3","requirements_only",None,None),
("hospital:1111101127000","2","conditional_open",None,None),
("hospital:1111101127000","4","expired",None,None),
("hospital:1311137300002","1",None,"attribution","other_facility"),
]

def evaluate(report):
    byid={r["facility_id"]:r for r in report["results"]}
    checks=[]
    for fid,sid,status,field,expected in CHECKS:
        r=byid.get(fid)
        sec=next((x for x in r.get("sections",[]) if x["id"]==sid),None) if r and not r.get("error") else None
        if sec is None:outcome="not_evaluated"
        elif status in ("non_target","context"):outcome="pass" if sec["kind"]==status else "fail"
        else:
            outcome="fail"
            for j in sec["jobs"]:
                if status and j["status"]!=status:continue
                if field and expected not in (j.get(field) or ""):continue
                if field=="employment" and expected=="常勤" and ("非常勤" in (j.get(field) or "") or "準常勤" in (j.get(field) or "")):continue
                outcome="pass";break
        checks.append({"facility_id":fid,"section_id":sid,"expected_status":status,"field":field,"expected":expected,"outcome":outcome})
    return {"checks":checks,"counts":dict(Counter(x["outcome"] for x in checks)),"independent_accuracy_verified":False,
            "note":"Targeted development checks on previously observed source excerpts; not precision/recall or employer-confirmed vacancy truth."}

def main():
    p=argparse.ArgumentParser();p.add_argument("--report",default="v145_report/results.json");a=p.parse_args()
    path=Path(a.report);r=evaluate(json.loads(path.read_text()))
    path.with_name("development_checks.json").write_text(json.dumps(r,ensure_ascii=False,indent=2))
    print(json.dumps({"development_check_counts":r["counts"]},ensure_ascii=False))
if __name__=="__main__":main()
