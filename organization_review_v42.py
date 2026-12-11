"""V4.2 reviewed recruitment-route registry and archived-evidence handoff.
All group mappings are navigation review only. No requests, DB writes, confirmed
vacancies, or automatic replacement of the facility master. No reference labels
are read by this program. Source registry is a manually curated development asset.
"""
import argparse,collections,csv,hashlib,json,re,unicodedata
from pathlib import Path
from urllib.parse import urlsplit,unquote
from discovery_review_v39 import safe_url,write_csv
from pilot_v15 import blind_meta

CORP=re.compile(r'^(?:医療法人|社会医療法人|特定医療法人|独立行政法人|国立研究開発法人|公益財団法人|一般財団法人|学校法人|生活協同組合|医療生活協同組合|医療生協|社会福祉法人)')
REG=Path('validation/organization_registry_v42.json')
MASTER=Path('validation/organization_master_candidates_v42.json')
KINDS={'group_membership','group_all_clinics_wording','named_doctor_list','named_doctor_page','successor_doctor_page'}
META=('facility_id','name','address','website','prefecture','facility_type')
TRAIN_PATH=re.compile(r'(?:^|/)(?:clinical[-_]training|initial[-_]training|resident|residency|internship|kenshui|senkoi)(?:/|$)',re.I)
TRAIN_TEXT=re.compile(r'臨床研修(?:医|説明会|採用試験|プログラム)|(?:初期|後期)臨床研修|(?:初期|後期)研修医|専攻医(?:募集|採用|説明会)|研修医(?:募集|採用|説明会)')
GENERAL_EXPLICIT=re.compile(r'指導医|一般医師|勤務医|常勤医師|非常勤医師|医師\s*(?:常勤|非常勤)|(?:常勤|非常勤)\s*医師|医師経験|医師免許取得後.{0,16}年')
AID=re.compile(r'医師修学資金|医師修学支援|医師奨学金|医学生修学資金')
ONBOARD=re.compile(r'採用(?:予定|内定|決定)者(?:専用|向け|の方)|入職(?:予定|内定|決定)者(?:専用|向け|の方)')
ASSIST=re.compile(r'医師事務作業補助|医師事務補助|医師補助者|医師ら?と(?:ともに|共に|協働|連携)|医師(?:、[^。]{0,50})?と(?:ともに|共に|協働|連携)')
BODY={'archived_body','inventory_body'}
LEVEL={1:'要確認（中）',2:'要確認（高）',3:'医師採用関連原文あり'}

def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or ''))).strip()
def key(s):return re.sub(r'\s+','',norm(s)).lower().replace('ヶ','ケ')
def host(s):
    try:return (urlsplit(s or '').hostname or '').lower().removeprefix('www.')
    except ValueError:return ''
def safe_https(u):
    if not isinstance(u,str) or not safe_url(u):return False
    p=urlsplit(u)
    return p.scheme=='https' and not p.query and not p.fragment and p.port in (None,443)
def read_csv(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def read_json(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def write_json(p,x):Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def metadata(f):return {k:f.get(k) or '' for k in META}
def same_metadata(a,b):return metadata(a)==metadata(b)

def match(m,f):
    if f['prefecture']!=m['prefecture']:return ''
    n,q=key(f['name']),key(m['name'])
    if not q or not n.endswith(q):return ''
    prefix=n[:-len(q)]
    if prefix and (not CORP.match(prefix) or len(prefix)>45):return ''
    loc=m.get('location','');h=m.get('host','').lower().removeprefix('www.')
    lm=bool(loc and key(loc) in key(f.get('address')))
    hm=bool(h and h==host(f.get('website')))
    # A supplied location must not conflict, even if a shared domain matches.
    if loc and not lm:return ''
    # If an exact official host is the only additional identity signal, require it.
    if h and not loc and not hm:return ''
    strength='name_location_host' if lm and hm else 'name_location' if lm else 'name_host' if hm else 'name_prefecture_only'
    return strength+('_legal_prefix' if prefix else '')

def routes(reg,master):
    if reg.get('schema_version')!=1:raise ValueError('registry schema')
    if len(master)!=len({f['facility_id'] for f in master}):raise ValueError('duplicate master id')
    result=[];unmatched=[];groups=set()
    for g in reg['groups']:
        gid=g['organization_id']
        if gid in groups or g['route_kind'] not in KINDS or g['authorized_for_fetch'] is not False or g['verified_vacancy'] is not False:raise ValueError('invalid group')
        groups.add(gid)
        for k in ('portal_url','membership_source_url','recruitment_source_url'):
            if not safe_https(g[k]):raise ValueError('invalid registry source')
        if not g.get('reviewed_at') or g.get('source_observation')!='web_page_text':raise ValueError('unreviewed source')
        if g.get('replacement_master_url') and (not safe_https(g['replacement_master_url']) or not safe_https(g['replacement_source_url'])):raise ValueError('invalid proposed root')
        keys=set()
        for m in g['members']:
            mk=(key(m['name']),m['prefecture'])
            if mk in keys:raise ValueError('duplicate roster member')
            keys.add(mk)
            if m.get('route_url') and not safe_https(m['route_url']):raise ValueError('invalid member route')
            matches=[(f,match(m,f)) for f in master]
            matches=[(f,s) for f,s in matches if s]
            if len(matches)!=1:
                unmatched.append(dict(organization_id=gid,member_name=m['name'],prefecture=m['prefecture'],location=m.get('location',''),host=m.get('host',''),membership_source_url=g['membership_source_url'],reason='ambiguous_master_match' if matches else 'no_supported_master_match',candidate_ids=' | '.join(f['facility_id'] for f,s in matches)))
                continue
            f,s=matches[0];u=m.get('route_url') or g['recruitment_source_url']
            result.append(dict(metadata(f),organization_id=gid,organization_name=g['label'],member_name=m['name'],member_location=m.get('location',''),member_host=m.get('host',''),match_strength=s,route_kind=g['route_kind'],review_url=u,portal_url=g['portal_url'],membership_source_url=g['membership_source_url'],recruitment_source_url=g['recruitment_source_url'],reviewed_at=g['reviewed_at'],source_observation=g['source_observation'],notes=g['notes'],replacement_master_url=g.get('replacement_master_url',''),replacement_source_url=g.get('replacement_source_url',''),successor_notice_url=g.get('successor_notice_url',''),successor_notice_observation=g.get('successor_notice_observation',''),facility_mapping_verified=False,authorized_for_fetch=False,verified_vacancy=False,auto_publish=False))
    return sorted(result,key=lambda r:(r['organization_id'],r['facility_id'])),unmatched

def menu(q):
    p=[v.strip() for v in re.split(r'[|│┃｜]',norm(q)) if v.strip()]
    if len(p)<5:return False
    return bool(sum(bool(re.search(r'^(?:HOME|ホーム|トップ|医師(?:の)?紹介|医院案内|病院案内|交通案内|地図[・ ]?アクセス|診療案内|求人案内|採用情報|リンク|順番受付システム)$',v,re.I)) for v in p)>=4 and any(re.fullmatch(r'医師(?:の)?紹介',v) for v in p) and any(re.fullmatch(r'求人案内|採用情報',v) for v in p))
def weak_reason(url,p):
    q=norm(p.get('quote'));path=unquote(urlsplit(url).path)
    if GENERAL_EXPLICIT.search(q):return ''
    if AID.search(q):return '修学資金・キャリア形成制度'
    if ONBOARD.search(q):return '採用決定後の手続き'
    if ASSIST.search(q):return '他職種・医師との協働'
    if TRAIN_PATH.search(path) or TRAIN_TEXT.search(q):return '臨床研修等の文脈'
    return ''

def refine(rows):
    # Imported behavior from the two offline V4.1 proof-level experiments.
    # Keep all original proofs in audit fields; only priority/queue is changed.
    seen=collections.defaultdict(set)
    for r in rows:
        for p in json.loads(r['proofs']):
            if p.get('source_kind') in BODY and menu(p.get('quote','')):seen[(r['facility_id'],norm(p['quote']))].add(p['source_url'])
    primary=[];secondary=[];changes=[]
    for r in rows:
        ps=json.loads(r['proofs']);good=[];bad=[]
        for p in ps:
            k=(r['facility_id'],norm(p.get('quote','')))
            if p.get('source_kind') in BODY and len(seen[k])>=2 and menu(p.get('quote','')):bad.append(p)
            else:good.append(p)
        x=dict(r,original_priority=r['priority'],menu_removed_count=len(bad),priority_review_reason='')
        if bad:
            x['priority_review_reason']='反復共通メニューを本文根拠から除外'
            if not good:
                x.update(handoff_queue='menu_only_secondary',priority='0',classification='共通メニューのみ・別枠確認')
                secondary.append(x);changes.append(x);continue
            best=max(good,key=lambda p:(int(p['priority']),p.get('observed_at','')))
            lv=min(int(r['priority']),int(best['priority']))
            x.update(priority=str(lv),classification=LEVEL[lv],handoff_queue='doctor_priority' if lv>=2 else 'general_review',evidence_url=best['source_url'],evidence_quote=best['quote'],evidence_kind=best['reason'],observed_at=best['observed_at'],proofs=json.dumps(good,ensure_ascii=False))
        tagged=[(p,weak_reason(x['review_url'],p)) for p in good if int(p['priority'])>=2]
        if int(x['priority'])>=2 and tagged and all(reason for p,reason in tagged):
            x.update(priority='1',classification=LEVEL[1],handoff_queue='general_review',priority_review_reason=' | '.join(sorted({reason for p,reason in tagged})))
        primary.append(x)
        if bad or x['priority']!=r['priority']:changes.append(dict(x,original_proofs=r['proofs']))
    return primary,secondary,changes

def enrich(fs,urls,registry_routes):
    if len(fs)!=len({f['facility_id'] for f in fs}):raise ValueError('duplicate report facilities')
    if any(r['verified_vacancy']!='False' or r['auto_publish']!='False' or r['recruitment_status']!='要確認' for r in fs+urls):raise ValueError('publication drift')
    ids={f['facility_id'] for f in fs}
    if any(r['facility_id'] not in ids for r in urls):raise ValueError('orphan URL')
    by=collections.defaultdict(list);regby=collections.defaultdict(list)
    for r in urls:by[r['facility_id']].append(r)
    for r in registry_routes:regby[r['facility_id']].append(r)
    out=[];stale=[]
    for f in fs:
        fid=f['facility_id'];rs=sorted(by[fid],key=lambda r:(-int(r['priority']),r['source_acquisition']!='原文取得済み',r['review_url']))
        rr=[]
        for r in regby[fid]:
            if not same_metadata(r,f):stale.append(dict(facility_id=fid,organization_id=r['organization_id'],reason='master_metadata_drift'));continue
            rr.append(r)
        q=f['handoff_queue']
        if rs:q='doctor_priority' if int(rs[0]['priority'])>=2 else 'general_review'
        elif q in ('doctor_priority','general_review'):q='unresolved'
        direct=[r for r in rr if r['route_kind']!='group_membership' and not r['match_strength'].startswith('name_prefecture_only')]
        review='captured_candidate' if rs else 'registry_doctor_route' if direct else 'registry_portal_review' if rr else 'unresolved' if q=='unresolved' else 'separate_review'
        x=dict(f,original_handoff_queue=f['handoff_queue'],refined_handoff_queue=q,refined_priority=rs[0]['priority'] if rs else '0',refined_primary_url_count=len(rs),refined_primary_urls=' | '.join(r['review_url'] for r in rs),registry_route_count=len(rr),registry_review_urls=' | '.join(sorted({r['review_url'] for r in rr})),registry_portal_urls=' | '.join(sorted({r['portal_url'] for r in rr})),registry_route_kinds=' | '.join(sorted({r['route_kind'] for r in rr})),registry_membership_sources=' | '.join(sorted({r['membership_source_url'] for r in rr})),registry_supported_doctor_route_count=len(direct),review_queue=review,registry_routes_are_manual=True)
        out.append(x)
    return out,stale

def main():
    p=argparse.ArgumentParser();p.add_argument('--prior',required=True);p.add_argument('--out',required=True);p.add_argument('--registry',default=str(REG));p.add_argument('--master',default=str(MASTER));a=p.parse_args()
    src=Path(a.prior);out=Path(a.out);out.mkdir(exist_ok=False)
    reg=read_json(a.registry);m=read_json(a.master);master=m['facilities']
    if m['facility_count']!=len(master):raise ValueError('master count drift')
    rr,unmatched=routes(reg,master)
    fs=read_csv(src/'handoff/all_facilities.csv');us=read_csv(src/'handoff/muse_primary_urls.csv')
    if len(fs)!=200 or len(us)!=721:raise ValueError('expected frozen V4.1 development input')
    primary,secondary,changes=refine(us)
    combined,stale=enrich(fs,primary,rr)
    review=[r for r in combined if r['review_queue']!='separate_review']
    fields=list(combined[0]);uf=list(primary[0]);rf=list(rr[0])
    write_csv(out/'all_facilities_with_routes.csv',combined,fields)
    write_csv(out/'muse_dispatch.csv',review,fields)
    write_csv(out/'muse_registry_only.csv',[r for r in combined if r['review_queue'] in ('registry_doctor_route','registry_portal_review')],fields)
    write_csv(out/'muse_primary_urls.csv',primary,uf)
    write_csv(out/'secondary_menu_urls.csv',secondary,uf)
    write_csv(out/'proof_priority_changes.csv',changes,uf+['original_proofs'])
    write_csv(out/'registry_routes_all_master.csv',rr,rf)
    write_csv(out/'registry_unmatched_members.csv',unmatched,['organization_id','member_name','prefecture','location','host','membership_source_url','reason','candidate_ids'])
    write_csv(out/'registry_stale_matches.csv',stale,['facility_id','organization_id','reason'])
    updates=[r for r in rr if r['replacement_master_url'] and r['website']!=r['replacement_master_url']]
    write_csv(out/'master_url_update_proposals.csv',updates,rf)
    grp=collections.defaultdict(list)
    for r in rr:grp[r['organization_id']].append(r)
    group_rows=[dict(organization_id=k,organization_name=v[0]['organization_name'],portal_url=v[0]['portal_url'],membership_source_url=v[0]['membership_source_url'],mapped_facilities=len({r['facility_id'] for r in v}),facility_ids=' | '.join(r['facility_id'] for r in v),facility_names=' | '.join(r['name'] for r in v),authorized_for_fetch=False,verified_vacancy=False) for k,v in sorted(grp.items())]
    write_csv(out/'organization_review_tasks.csv',group_rows,list(group_rows[0]))
    def metrics(rs):return dict(facilities=len(rs),original_queues=dict(collections.Counter(r['original_handoff_queue'] for r in rs)),refined_queues=dict(collections.Counter(r['refined_handoff_queue'] for r in rs)),review_queues=dict(collections.Counter(r['review_queue'] for r in rs)),registry_linked=sum(int(r['registry_route_count'])>0 for r in rs),registry_only=sum(r['review_queue'] in ('registry_doctor_route','registry_portal_review') for r in rs))
    s=dict(registry_groups=len(reg['groups']),roster_members=sum(len(g['members']) for g in reg['groups']),master_candidate_rows=len(master),mapped_facilities=len({r['facility_id'] for r in rr}),mapped_routes=len(rr),unmatched_roster_members=len(unmatched),master_update_proposals=len(updates),stale_matches=len(stale),old_primary_urls=len(us),new_primary_urls=len(primary),old_high_urls=sum(int(r['priority'])>=2 for r in us),new_high_urls=sum(int(r['priority'])>=2 for r in primary),menu_secondary=len(secondary),total=metrics(combined),development_40=metrics([r for r in combined if r['cohort']=='development_40']),fresh_160=metrics([r for r in combined if r['cohort']=='fresh_160']),new_site_requests=0,registry_curated_after_reference_review=True,independent_accuracy_verified=False,published=False)
    write_json(out/'summary.json',s);print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
