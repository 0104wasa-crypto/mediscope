"""V1.7 frozen, blinded holdout. Reuse V1.6 capture unchanged; no paid AI."""
import argparse, csv, json, os
from collections import Counter
from pathlib import Path
import discover
import hospital_live_review as live
import pilot_v16 as v16
from pilot_v15 import blind_meta, packet_digest, write_json

COHORT=Path("validation/v17_holdout_cohort.json")
PREFS=("東京都","神奈川県","埼玉県","千葉県")
STATES={"recent_positive_candidate":32,"needs_review":32,"no_evidence_in_scope":24,"unknown_or_unavailable":12}
REF_FIELDS=("facility_id","name","address","website","prefecture","facility_type","reference_status","evidence_urls","evidence_quotes","workplace_evidence","reviewed_at","scope_notes")
JOB_FIELDS=("facility_id","reference_job_id","specialty","employment","recruitment_status","workplace","workplace_scope","evidence_url","role_quote","status_quote","specialty_quote","employment_quote","workplace_quote","reviewed_at","notes")
MAX_BUNDLES=36
MAX_PACKET_BYTES=180000

def load_cohort(path=COHORT):
    d=json.loads(Path(path).read_text(encoding="utf-8"))
    rows=d["facilities"];ids={r["facility_id"] for r in rows}
    if len(rows)!=100 or len(ids)!=100 or ids.intersection(d["excluded_prior_ids"]):raise ValueError("frozen cohort IDs")
    if Counter(r["prefecture"] for r in rows)!=dict.fromkeys(PREFS,25):raise ValueError("prefectures")
    if Counter(r["facility_type"] for r in rows)!={"hospital":50,"clinic":50}:raise ValueError("facility types")
    if Counter(r["sampling_stratum"] for r in rows)!=STATES:raise ValueError("strata")
    hosts={live.host(r["website"]) for r in rows}
    if len(hosts)!=100 or "" in hosts:raise ValueError("host overlap")
    return rows

def write_csv(path,fields,rows):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore");w.writeheader();w.writerows(rows)

def independent(rows,out):
    out=Path(out)
    # Do not expose selection strata, capture results, or model predictions.
    # Sort by name instead of selection order, which can reveal strata.
    blind=sorted((blind_meta(r) for r in rows),key=lambda r:(r["prefecture"],r["name"],r["facility_id"]))
    write_csv(out/"independent_review.csv",REF_FIELDS,blind)
    write_csv(out/"independent_jobs.csv",JOB_FIELDS,[])
    (out/"independent_instructions.txt").write_text(Path("validation/v17_independent_instructions.txt").read_text(encoding="utf-8"),encoding="utf-8")
    for n,p in enumerate(PREFS,1):
        write_csv(out/f"region_{n}.csv",REF_FIELDS,[r for r in blind if r["prefecture"]==p])

def make_packet(fac,manifest,bundles):
    return {"schema_version":"1.5","experiment":"1.7","facilities":fac,"capture_manifest":manifest,"bundles":bundles,"packet_digest":packet_digest(bundles)}
def batch_packets(packet,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    byfac={f["facility_id"]:f for f in packet["facilities"]};man={m["facility_id"]:m for m in packet["capture_manifest"]}
    if len(byfac)!=len(packet["facilities"]) or set(byfac)!=set(man):raise ValueError("manifest mismatch")
    bs={fid:[] for fid in byfac}
    for b in packet["bundles"]:bs[b["facility_id"]].append(b)
    if len({b["bundle_id"] for b in packet["bundles"]})!=len(packet["bundles"]):raise ValueError("duplicate bundles")
    index=[]
    def emit(fids):
        if not fids:return
        p=make_packet([byfac[x] for x in fids],[man[x] for x in fids],[b for x in fids for b in bs[x]])
        size=len(json.dumps(p,ensure_ascii=False).encode())
        name=f"packet_{len(index)+1:02d}.json"
        write_json(out/name,p)
        index.append({"filename":name,"packet_digest":p["packet_digest"],"facility_count":len(fids),"bundle_count":len(p["bundles"]),"bytes_compact":size,"oversized_single_facility":len(p["bundles"])>MAX_BUNDLES or size>MAX_PACKET_BYTES})
    for pref in PREFS:
        current=[]
        for fid in sorted((x for x,f in byfac.items() if f["prefecture"]==pref)):
            trial=current+[fid];p=make_packet([byfac[x] for x in trial],[man[x] for x in trial],[b for x in trial for b in bs[x]])
            if current and (len(p["bundles"])>MAX_BUNDLES or len(json.dumps(p,ensure_ascii=False).encode())>MAX_PACKET_BYTES):
                emit(current);current=[fid]
            else:current=trial
        emit(current)
    if sum(x["facility_count"] for x in index)!=len(byfac) or sum(x["bundle_count"] for x in index)!=len(packet["bundles"]):raise ValueError("batch coverage")
    write_json(out/"packet_index.json",index)
    return index

def main():
    p=argparse.ArgumentParser();p.add_argument("--prepare-only",action="store_true");p.add_argument("--minutes",type=int,default=40);p.add_argument("--output",default="v17_report");a=p.parse_args()
    rows=load_cohort();out=Path(a.output);independent(rows,out/"independent")
    if a.prepare_only:
        print(json.dumps({"frozen_facilities":len(rows),"capture":False,"ai_calls":0,"published":False}));return
    if os.environ.get("V17_FREE_CONFIRMED")!="yes" or not 5<=a.minutes<=40:p.error("free allowance confirmation required")
    discover.UA="MediscopePilot/1.6" # same frozen crawler identity and policy
    summary=v16.run(discover.api,rows,out/"capture",a.minutes)
    packet=json.loads((out/"capture/muse_input.json").read_text(encoding="utf-8"))
    if packet_digest(packet["bundles"])!=packet["packet_digest"]:raise ValueError("capture digest")
    idx=batch_packets(packet,out/"muse_batches")
    for stage in ("extract","judge"):
        base=(out/"capture"/f"muse_{stage}.txt").read_text(encoding="utf-8")
        source="各 bundles の要素" if stage=="extract" else "各 bundles の source"
        tail=f"\n{source}を独立に判定。入力packet_digestとbundle_idを維持し、answerに工程のJSONを格納。外部検索なし。未処理を推測で埋めない。出力は次の形式のJSONのみ：\n"+'{"packet_digest":"入力値","results":[{"bundle_id":"入力ID","answer":{"kind":"unknown","kind_ids":[],"jobs":[]}}]}\n'
        (out/f"muse_{stage}.txt").write_text(base+tail,encoding="utf-8")
    summary.update({"experiment":"1.7","muse_batches":len(idx),"oversized_batches":sum(x["oversized_single_facility"] for x in idx)})
    write_json(out/"summary.json",summary);print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
