"""Frozen V3.3 blind capture, with Python-only prediction. No Muse packets.
Network is confined to the existing guarded V3.2 capture; production DB
is read-only except the existing deny-host safety registry.
"""
import argparse,collections,csv,hashlib,json,os,shutil,time,zipfile
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import pilot_v25 as v25
import pilot_v27 as v27
import pilot_v32 as v32
from pilot_v15 import blind_meta
from discovery_v27 import capture_reason
from capture_integrity_v292 import diagnostics
from python_core_v33 import predict,url_key

COHORT=Path("validation/v33_holdout_cohort.json")
PREFS=("東京都","神奈川県","埼玉県","千葉県")
TIERS=("active_body_identity","active_scope_supported","active_wording","review_inclusive")
def load_rows():
    d=json.loads(COHORT.read_text(encoding="utf-8"));rows=d["facilities"]
    old=[json.loads(Path(f"validation/v{v}_holdout_cohort.json").read_text(encoding="utf-8")) for v in (17,19,25,28,30)]
    excluded={i for doc in old for i in doc["excluded_prior_ids"]}|{r["facility_id"] for doc in old for r in doc["facilities"]}
    oldhosts={v25.live.host(r["website"]) for doc in old for r in doc["facilities"]}|{h for doc in old for h in doc.get("excluded_previous_master_hosts",[])}
    ids={r["facility_id"] for r in rows};hosts={v25.live.host(r["website"]) for r in rows}
    if len(rows)!=40 or len(ids)!=40 or len(hosts)!=40 or "" in hosts or ids&excluded or ids&set(d["excluded_prior_ids"]) or hosts&oldhosts or hosts&set(d["excluded_previous_master_hosts"]) or not excluded<=set(d["excluded_prior_ids"]):raise ValueError("frozen cohort overlap or size")
    if collections.Counter((r["prefecture"],r["facility_type"]) for r in rows)!={(p,k):5 for p in PREFS for k in ("hospital","clinic")}:raise ValueError("cohort balance")
    return rows
def write_json(p,d):
    Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
def independent(rows,out):
    v25.v17.independent(rows,out)
    f=out/"independent_instructions.txt"
    f.write_text(f.read_text(encoding="utf-8").replace("Ver.1.7","Ver.3.3").replace("100施設","40施設")+"\nV3.3：Python判定結果と取得原文は見ない。公式サイト・公式法人採用ページ・公式PDFを独立確認し、診療科・常勤／非常勤の対応を最優先で記録。勤務先の明示と募集継続は別々に確認し、明示されない条件は空欄。給与、曜日、勤務時間は必須ではない。推測による全組合せを作らない。各調査日はJSTで記録。施設単位CSVと求人単位CSVを返し、各施設・各求人の証拠URLと短い原文を保持。募集なしは確認範囲内の意味であり、不存在の証明ではない。\n",encoding="utf-8")
def guarded_api(api):
    def guarded(path,params=None,body=None):
        if body is not None and path!=v25.live.DENIED:raise RuntimeError("non-safety write")
        return api(path,params,body)
    return guarded
def capture_all(api,rows,out,minutes,*,capture=None,deny=None,locks=None,clock=time.monotonic):
    # Injection points enable offline contract tests without touching the network.
    capture=capture or v32.capture;deny=deny or v25.clinic.denied_hosts;locks=locks or v25.HostLocks()
    guarded=guarded_api(api);denied=deny(guarded);deadline=clock()+(minutes-3)*60
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    obs=[]
    with (out/"observations.jsonl").open("w",encoding="utf-8") as f:
        with ThreadPoolExecutor(max_workers=4) as pool:
            def task(row):
                if clock()>=deadline:return v25.skipped(row,"time_budget")
                try:
                    o=capture(guarded,row,denied,deadline,locks)
                    if o["facility"]!=blind_meta(row):raise ValueError("capture facility drift")
                    return o
                except Exception as e:return v25.skipped(row,"capture_error:"+type(e).__name__)
            futures={pool.submit(task,r):r for r in rows}
            for future in as_completed(futures):
                o=future.result();obs.append(o);f.write(json.dumps(o,ensure_ascii=False)+"\n");f.flush()
    validate_observations(rows,obs)
    summary={"experiment":"3.3-python-only-holdout","facilities":len(rows),"capture_counts":dict(collections.Counter(o["capture_status"] for o in obs)),"pages":sum(len(o["pages"]) for o in obs),"capture_reason_counts":dict(collections.Counter(capture_reason(o) for o in obs)),"generic_navigation_roots":sum(o.get("route_mode")=="generic_subdomain_navigation_only" and any(r.get("provenance")=="reviewed_external_link" for r in o.get("roots",[])) for o in obs),"muse_packets":0,"ai_calls":0,"published":False,"independent_accuracy_verified":False}
    write_json(out/"summary.json",summary)
    write_json(out/"capture_diagnostics.json",[{"facility_id":o["facility"]["facility_id"],"reason":capture_reason(o),"integrity":diagnostics(o),"route_mode":o.get("route_mode"),"route_triage":o.get("route_triage",[])} for o in obs])
    print(json.dumps(summary,ensure_ascii=False),flush=True);return obs
def validate_observations(rows,obs):
    by={o["facility"]["facility_id"]:o for o in obs}
    if len(obs)!=len(rows) or len(by)!=len(rows) or set(by)!={r["facility_id"] for r in rows}:raise ValueError("observation coverage")
    for r in rows:
        o=by[r["facility_id"]]
        if o["facility"]!=blind_meta(r):raise ValueError("facility drift")
        urls=[p["url"] for p in o["pages"]]
        if len(urls)!=len(set(urls)):raise ValueError("duplicate capture URL")
def validate_prediction(obs,fs,cs):
    by={o["facility"]["facility_id"]:o for o in obs}
    if len(fs)!=len(obs) or len({f["facility_id"] for f in fs})!=len(obs) or {f["facility_id"] for f in fs}!=set(by):raise ValueError("prediction coverage")
    if len({r["candidate_id"] for r in cs})!=len(cs):raise ValueError("duplicate candidate")
    counts=collections.Counter()
    pages={(o["facility"]["facility_id"],p["url"],p["checked_at"]):p for o in obs for p in o["pages"]}
    for r in cs:
        if r["auto_publish"] is not False or r["verified_vacancy"] is not False:raise ValueError("publication forbidden")
        p=pages.get((r["facility_id"],r["url"],r["checked_at"]))
        if p is None or not r["evidence"] or r["name"]!=by[r["facility_id"]]["facility"]["name"]:raise ValueError("unbound evidence")
        for e in r["evidence"]:
            i=e["unit_index"]
            if not isinstance(i,int) or not 0<=i<len(p["units"]) or e["text"]!=p["units"][i]["text"] or e["heading_path"]!=p["units"][i].get("heading_path",[]):raise ValueError("source drift")
        if r["employment"] not in ("","常勤","非常勤"):raise ValueError("invalid employment")
        counts[r["facility_id"]]+=1
    for f in fs:
        fid=f["facility_id"]
        if f["candidate_count"]!=counts[fid] or f["source_count"]!=len(by[fid]["pages"]):raise ValueError("count drift")
        for k,v in by[fid]["facility"].items():
            if f.get(k)!=v:raise ValueError("prediction metadata drift")
def safe_cell(value):
    if isinstance(value,(dict,list)):return json.dumps(value,ensure_ascii=False)
    if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")):return "'"+value
    return value
def write_csv(path,rows,fields):
    with Path(path).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows({k:safe_cell(v) for k,v in r.items()} for r in rows)
def prediction(obs,out,capture_path):
    fs,cs=predict(obs);validate_prediction(obs,fs,cs)
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    for name,data in (("facilities",fs),("candidates",cs)):
        write_json(out/(name+".json"),data)
        fields=list(data[0]) if data else ["candidate_id","facility_id","url","specialty","employment","status","scope","evidence"]
        write_csv(out/(name+".csv"),data,fields)
    (out/"summary.json").write_text(json.dumps({"facilities":len(fs),"pages":sum(len(o["pages"]) for o in obs),"candidates":len(cs),"counts":{k:sum(r[k] for r in fs) for k in TIERS},"core_pair_candidates":sum(bool(r["specialty"] and r["employment"]) for r in cs),"input_sha256":hashlib.sha256(Path(capture_path).read_bytes()).hexdigest(),"engine_sha256":hashlib.sha256(Path("python_core_v33.py").read_bytes()).hexdigest(),"prediction_sha256":{k:hashlib.sha256((out/(k+".json")).read_bytes()).hexdigest() for k in ("facilities","candidates")},"published":False,"live_requests":0,"ai_calls":0,"muse_calls":0},ensure_ascii=False,indent=2),encoding="utf-8")
    print((out/"summary.json").read_text(),flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=35);a=p.parse_args()
    rows=load_rows();independent(rows,Path("v33_independent"))
    if a.prepare_only:print(json.dumps({"frozen_facilities":len(rows),"live_requests":0,"published":False}));return
    if os.environ.get("V33_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=35:p.error("confirm remaining free allowance")
    v27.install();v32.ALLOW_GENERIC=True;v25.discover.UA="MediscopePilot/1.6"
    out=Path("v33_capture_report");obs=capture_all(v25.discover.api,rows,out,a.minutes)
    shutil.make_archive("v33-capture","zip",root_dir=out)
    prediction(obs,Path("v33_prediction"),Path("v33-capture.zip"))
if __name__=="__main__":main()
