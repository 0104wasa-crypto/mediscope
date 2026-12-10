"""V3.0 frozen 100-facility core validation; no production publication."""
import argparse,json,os,shutil
from pathlib import Path
from collections import Counter
import pilot_v25 as v25
import pilot_v27 as v27
from pilot_v29_external import IntegrityFetcher
from capture_integrity_v292 import diagnostics
from discovery_v27 import capture_reason
from condition_rows_v293 import collect
COHORT=Path("validation/v30_holdout_cohort.json")
def load_rows():
    d=json.loads(COHORT.read_text(encoding="utf-8"));rows=d["facilities"]
    old=[json.loads(Path(f"validation/v{v}_holdout_cohort.json").read_text(encoding="utf-8")) for v in (17,19,25,28)]
    excluded={i for x in old for i in x["excluded_prior_ids"]}|{r["facility_id"] for x in old for r in x["facilities"]}
    old_hosts={v25.live.host(r["website"]) for x in old for r in x["facilities"]}|{h for x in old for h in x.get("excluded_previous_master_hosts",[])}|set(d["excluded_previous_master_hosts"])
    ids={r["facility_id"] for r in rows};hosts={v25.live.host(r["website"]) for r in rows}
    expected={(p,k):13 if (p in ("東京都","神奈川県") and k=="hospital") or (p in ("千葉県","埼玉県") and k=="clinic") else 12 for p in v25.v17.PREFS for k in ("clinic","hospital")}
    if len(rows)!=100 or len(ids)!=100 or len(hosts)!=100 or "" in hosts or ids&excluded or hosts&old_hosts or not excluded<=set(d["excluded_prior_ids"]):raise ValueError("cohort overlap or size")
    if Counter((r["prefecture"],r["facility_type"]) for r in rows)!=expected:raise ValueError("cohort balance")
    return rows
def independent(rows):
    out=Path("v30_independent");v25.v17.independent(rows,out)
    f=out/"independent_instructions.txt";f.write_text(f.read_text(encoding="utf-8").replace("Ver.1.7","Ver.3.0")+"\nV3.0重点：診療科と常勤・非常勤の対応関係を同一求人の明示原文から記録する。勤務曜日・時間帯・給与・通勤時間は今回の必須調査項目ではない。別々の選択肢の全組合せを推測で作らない。診療科や雇用形態が明示されない場合は空欄。施設単位と求人単位の判断は分ける。\n",encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=50);a=p.parse_args()
    rows=load_rows();independent(rows)
    if a.prepare_only:print(json.dumps({"frozen_facilities":len(rows),"live_requests":0,"published":False}));return
    if os.environ.get("V30_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=50:p.error("confirm remaining free allowance")
    v27.install();v25.FetcherV23=IntegrityFetcher;v25.discover.UA="MediscopePilot/1.6";out=Path("v30_capture_report")
    v25.run(v25.discover.api,rows,out,a.minutes)
    obs=[json.loads(line) for line in (out/"observations.jsonl").read_text(encoding="utf-8").splitlines()]
    if len(obs)!=100 or {o["facility"]["facility_id"] for o in obs}!={r["facility_id"] for r in rows}:raise ValueError("observation coverage")
    sp=out/"summary.json";s=json.loads(sp.read_text(encoding="utf-8"));s.update(experiment="3.0-core-holdout",independent_accuracy_verified=False);sp.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"capture_diagnostics.json").write_text(json.dumps({"counts":dict(Counter(capture_reason(o) for o in obs)),"upstream_errors":[diagnostics(o) for o in obs],"published":False},ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"condition_candidates_before_muse.json").write_text(json.dumps(collect(obs),ensure_ascii=False,indent=2),encoding="utf-8")
    shutil.make_archive("v30-capture","zip",root_dir=out)
if __name__=="__main__":main()
