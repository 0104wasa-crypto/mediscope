"""V2.8 frozen blind holdout: reuse V2.7 ranking and V2.5 evidence capture unchanged."""
import argparse,json,os,shutil
from pathlib import Path
from collections import Counter
from urllib.parse import urlsplit
import pilot_v25 as v25
import pilot_v27 as v27
from discovery_v27 import capture_reason

COHORT=Path("validation/v28_holdout_cohort.json")

def host(u):
    return (urlsplit(u).hostname or "").lower().removeprefix("www.")

def load_rows():
    d=json.loads(COHORT.read_text(encoding="utf-8")); rows=d["facilities"]
    old=[json.loads(Path(f"validation/v{v}_holdout_cohort.json").read_text(encoding="utf-8")) for v in (17,19,25)]
    excluded={i for x in old for i in x["excluded_prior_ids"]}|{r["facility_id"] for x in old for r in x["facilities"]}
    old_hosts={host(r["website"]) for x in old for r in x["facilities"]}|set(d["excluded_previous_master_hosts"])
    ids={r["facility_id"] for r in rows}; hosts={host(r["website"]) for r in rows}
    expected={(p,k):5 for p in v25.v17.PREFS for k in ("clinic","hospital")}
    if len(rows)!=40 or len(ids)!=40 or len(hosts)!=40 or "" in hosts or ids&excluded or hosts&old_hosts or not excluded<=set(d["excluded_prior_ids"]):raise ValueError("cohort overlap or size")
    if Counter((r["prefecture"],r["facility_type"]) for r in rows)!=expected:raise ValueError("cohort balance")
    return rows

def independent(rows):
    out=Path("v28_independent")
    v25.independent(rows,out)
    f=out/"independent_instructions.txt"
    f.write_text(f.read_text(encoding="utf-8").replace("Ver.2.5","Ver.2.8"),encoding="utf-8")

def main():
    p=argparse.ArgumentParser();p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=35);a=p.parse_args()
    rows=load_rows();independent(rows)
    if a.prepare_only:print(json.dumps({"frozen_facilities":len(rows),"live_requests":0,"published":False}));return
    if os.environ.get("V28_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=35:p.error("confirm remaining free allowance")
    v27.install();v25.discover.UA="MediscopePilot/1.6";out=Path("v28_capture_report")
    v25.run(v25.discover.api,rows,out,a.minutes)
    sp=out/"summary.json";summary=json.loads(sp.read_text(encoding="utf-8"));summary.update(experiment="2.8-blind-holdout",independent_accuracy_verified=False);sp.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    obs=[json.loads(line) for line in (out/"observations.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(obs)!=40 or {o["facility"]["facility_id"] for o in obs}!={r["facility_id"] for r in rows}:raise ValueError("observation coverage")
    (out/"v28_capture_diagnostics.json").write_text(json.dumps({"cohort":"blind_holdout","counts":dict(Counter(capture_reason(o) for o in obs)),"facilities":[{"facility_id":o["facility"]["facility_id"],"capture_reason":capture_reason(o),"pages":len(o.get("pages",[]))} for o in obs],"published":False},ensure_ascii=False,indent=2),encoding="utf-8")
    shutil.make_archive("v28-capture","zip",root_dir=out)
if __name__=="__main__":main()
