"""Offline core review export after the frozen V2.5 proof validator.
Separate result sets are not additive unique jobs. No automatic publication.
"""
import argparse,json,hashlib
from pathlib import Path
from integrate_v30 import load_capture,load_packets,integrate
from core_review_v312 import run as literal_run
def main():
    p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--packets',required=True);p.add_argument('--proofs',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    obs=load_capture(a.capture);jobs=json.loads(Path(a.proofs).read_text())
    structural=integrate(obs,load_packets(a.packets),jobs)
    literal=literal_run(a.capture,a.packets,a.proofs)
    direct=[j for j in jobs if j.get('filter_pair_candidate')]
    out=Path(a.out);out.mkdir(parents=True,exist_ok=False)
    results={'structural_condition_reviews':structural,'literal_condition_reviews':literal,'legacy_direct_pair_reviews':direct,'all_parent_reviews':jobs}
    for k,v in results.items():(out/(k+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={'facilities':len(obs),'counts':{k:len(v) for k,v in results.items()},'input_sha256':{k:hashlib.sha256(Path(v).read_bytes()).hexdigest() for k,v in [('capture',a.capture),('packets',a.packets),('proofs',a.proofs)]},'verified_vacancies':0,'published':False,'live_requests':0}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
