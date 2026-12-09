"""Offline diagnostics only. Does not promote candidates, establish unique jobs or merge captures."""
import json,csv,zipfile,collections as c,pathlib
from muse_audit_v18 import digest,verify_packet,OPEN
from muse_audit_v183 import improve183
from v20_graph import proposals
D=pathlib.Path('/mnt/data'); O=D/'v20_recapture_final'
TIERS={'explicit_target','contextual_target','explicit_option'}
def loadzip(name,prefix):
 with zipfile.ZipFile(D/name) as z:return [json.loads(z.read(n)) for n in z.namelist() if n.startswith(prefix) and n.endswith('.json')]
def frozen_replay(input_name,input_prefix,answer_name,obs):
 ps={p['packet_digest']:p for p in loadzip(input_name,input_prefix)};seen=set();fs={};vs={}
 with zipfile.ZipFile(D/answer_name) as z:
  for name in z.namelist():
   if not name.endswith('.json'):continue
   a=json.loads(z.read(name));d=a['packet_digest'];assert d not in seen;seen.add(d);p=ps[d];verify_packet(p,a);fm={f['facility']['facility_id']:f for f in p['facilities']};assert len(a['results'])==len(fm) and {r['facility_id'] for r in a['results']}==set(fm)
   for r in a['results']:
    fid=r['facility_id'];assert fid not in fs;f=fm[fid];fs[fid]=f;vs[fid]=improve183(f,r,obs[fid])
 assert seen==set(ps);return fs,vs

def overlap(a,b):
 """Same captured citation IDs, same route, role and status support; not one-to-one job pairing."""
 if a.get('kind')!=b.get('kind') or a.get('path')!=b.get('path'):return False
 ja,jb=a['job'],b['job']
 return (ja.get('status') in OPEN and ja.get('status')==jb.get('status') and ja.get('scope_claim')==jb.get('scope_claim') and not ja.get('conflict_refs') and not jb.get('conflict_refs') and bool(set(ja.get('role_refs',[]))&set(jb.get('role_refs',[]))) and bool(set(ja.get('status_refs',[]))&set(jb.get('status_refs',[]))))

def propose(f,v,o):
 return [dict(p,job=v['jobs'][p['job_index']-1]) for p in proposals(f,v,o)]

def main():
 with zipfile.ZipFile(D/'v19-holdout-report.zip') as z:
  obs={o['facility']['facility_id']:o for o in map(json.loads,z.read('capture/observations.jsonl').splitlines())};whole=json.loads(z.read('capture/muse_input.json'));assert whole['packet_digest']==digest(whole['bundles']);frozen={f['facility']['facility_id']:f for n in z.namelist() if n.startswith('audit_batches/audit_') and n.endswith('.json') for f in json.loads(z.read(n))['facilities']}
 # Use actual original inputs and responses, not earlier aggregate CSV.
 fs,base=frozen_replay('Mediscope_v19_Muse_audit.zip','audit_','Mediscope v19 監査結果ZIP.zip',obs)
 rs,second=frozen_replay('Mediscope_v20_Muse_review.zip','review_','Mediscope v20 再監査結果ZIP.zip',obs)
 assert fs==frozen
 assert all({k:v for k,v in f.items() if k!='evidence_graph'}==frozen[fid] for fid,f in rs.items())
 assert len(base)==76 and len(second)==20
 bp={fid for fid,v in base.items() if any(j['tier'] in TIERS for j in v['jobs'])};sp={fid for fid,v in second.items() if any(j['tier'] in TIERS for j in v['jobs'])};rep=bp-set(second)|sp
 queue=[]
 for fid in second:
  if fid in bp:continue
  a=propose(fs[fid],base[fid],obs[fid]);b=propose(rs[fid],second[fid],obs[fid]);pairs=[(x,y) for x in a for y in b if overlap(x,y)]
  if not pairs:continue
  x,y=pairs[0];j=y['job'];queue.append(dict(facility_id=fid,name=fs[fid]['facility']['name'],queue_type='two_reviews_same_role_status_refs_and_graph',status='review_only',url=' | '.join(dict.fromkeys(s['url'] for s in rs[fid]['sources'] if any(r.startswith(s['source_id']+':') for r in j['status_refs']+j['role_refs']))),role_quote=' | '.join(j['evidence'][r] for r in j['role_refs']),status_quote=' | '.join(j['evidence'][r] for r in j['status_refs']),path=' -> '.join(y['path']),reason='Two reviews on same observation support same role/status references and graph route; not independent or unique-job match.'))
 for r in csv.DictReader(open(O/'recapture_jobs.csv',encoding='utf-8-sig')):
  if r['facility_id'] in bp or r['status'] not in OPEN or r['scope'] not in TIERS:continue
  queue.append(dict(facility_id=r['facility_id'],name=r['name'],queue_type='fresh_capture_review',status='review_only',url=r['urls'],role_quote=r['role_quote'],status_quote=r['status_quote'],path='',reason=r['issues']+'; fallback/outside path requires manual semantic validation.'))
 for fid in bp-rep:
  queue.append(dict(facility_id=fid,name=fs[fid]['facility']['name'],queue_type='previous_candidate_not_reproduced',status='review_only',url='',role_quote='',status_quote='',path='',reason='Frozen verifier no longer accepts repeat semantic answer; do not silently carry over as confirmed.'))
 # Compare only after selection. No reference labels used to choose queue.
 refs=list(csv.DictReader(open(D/'Mediscope_v19_independent_review(1)(1).csv',encoding='utf-8-sig')));rd={r['facility_id']:r for r in refs};pos={r['facility_id'] for r in refs if r['reference_status']=='target_open_wording'};neg={r['facility_id'] for r in refs if r['reference_status']=='no_target_open_wording_in_checked_scope'};unknown=set(rd)-pos-neg
 assert len(rd)==100
 qids={r['facility_id'] for r in queue};new=qids-bp
 for r in queue:r['reference_status']=rd[r['facility_id']]['reference_status']
 def met(s):return {'tp':len(s&pos),'fp':len(s&neg),'unknown':len(s&unknown),'recall':len(s&pos)/len(pos),'precision_excluding_unknown':len(s&pos)/len(s&(pos|neg)) if s&(pos|neg) else None}
 summary={'baseline':met(bp),'replacement':met(rep),'new_review_only':met(new),'replacement_plus_review_queue_diagnostic':met(rep|qids),'queue_counts':dict(c.Counter(r['queue_type'] for r in queue)),'limitations':['Review queue is not an improved automatic classifier','Same development data, selected rerun, no new independent accuracy','A previously accepted candidate was not reproduced; retained only as a review item','Two Muse reviews of same observation are not independent gold evidence']}
 (O/'graph_queue_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');
 with (O/'graph_review_queue.csv').open('w',encoding='utf-8-sig',newline='') as file:
  w=csv.DictWriter(file,fieldnames=list(queue[0]));w.writeheader();w.writerows(queue)
 print(json.dumps(summary,ensure_ascii=False,indent=2));print([(r['name'],r['queue_type'],r['reference_status']) for r in queue])
if __name__=='__main__':main()
