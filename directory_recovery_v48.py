"""Exact operator + facility name + address matching of official directories.
Proposals only; no network, master writes, or authority to bypass a prior stop."""
import argparse,json,re,unicodedata,zipfile
from pathlib import Path
from source_recovery_v48 import safe,key,read,write,need
PREFIX={'jcho':'独立行政法人地域医療機能推進機構','nho':'独立行政法人国立病院機構'}
HOST={'jcho':'jcho.go.jp','nho':'hosp.go.jp'}
def name(s):return re.sub(r'\s+','',unicodedata.normalize('NFKC',s))
def address(s):
    s=name(s).replace('−','-').replace('‐','-').replace('–','-')
    s=re.sub(r'(?<=\d)(?:丁目|番地|番|号)(?=\d)','-',s)
    return re.sub(r'(?<=\d)(?:番地|番|号)$','',s)
def match(facilities,roster):
    out=[];seen=set()
    for r in roster:
        org=r['organization_id'];root=r['official_root'];src=r['source_url']
        need(org in PREFIX and safe(root) and safe(src) and root.startswith('https://') and src.startswith('https://'),'invalid directory')
        need(key(root)[0].endswith('.'+HOST[org]) and (key(src)[0].endswith('.'+HOST[org]) or key(src)[0]==HOST[org]),'organization host drift')
        need(r['reviewed_at'] and r['name'] and r['address'],'missing reviewed evidence')
        hits=[f for f in facilities if f['facility_type']=='hospital' and name(f['name'])==PREFIX[org]+name(r['name']) and address(f['address'])==address(r['address'])]
        if len(hits)!=1:continue
        f=hits[0];fid=f['facility_id'];need(fid not in seen,'duplicate directory match');seen.add(fid)
        current=f['website'];same=current.rstrip('/')==root.rstrip('/')
        out.append(dict(facility_id=fid,name=f['name'],address=f['address'],previous_website=current,proposed_official_root=root,directory_source=src,directory_name=r['name'],directory_address=r['address'],reviewed_at=r['reviewed_at'],match_status='same_root' if same else 'replacement_candidate',policy_status='separate_robots_terms_review_required',authorized_for_fetch=False,auto_update=False,verified_vacancy=False,auto_publish=False))
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--followup',required=True);p.add_argument('--roster',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    with zipfile.ZipFile(a.followup) as z:fs=read(z,'shadow/all_facilities.csv')
    rs=match(fs,json.loads(Path(a.roster).read_text(encoding='utf8'))['members']);out=Path(a.out);out.mkdir(exist_ok=True)
    write(out,'official_directory_proposals.csv',rs,list(rs[0]) if rs else ['facility_id','match_status'])
    print(json.dumps(dict(matched=len(rs),replacement_candidates=sum(r['match_status']=='replacement_candidate' for r in rs),authorized=0),ensure_ascii=False))
