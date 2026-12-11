"""Offline review handoff triage. Never delete a candidate or infer vacancy/absence.
Only move medium-priority URLs to a secondary queue when every nonempty
observed proof is explicitly about nonphysician recruiting and at least one
such proof exists. Blank, general or mixed evidence is not exclusion evidence.
"""
import argparse,collections,csv,hashlib,io,json,re,unicodedata,zipfile
from pathlib import Path
OTHER=re.compile(r'看護(?:師|職員|助手|補助|アシスタント|専門学校)|ナース|准看護|受付事務|医療事務|健診事務|事務(?:員|職|総合職|スタッフ)|経理事務|病院事務|医療カウンセラー|エステティシャン|薬剤師|理学療法士|作業療法士|言語聴覚士|介護(?:職員|職|員|支援専門員|福祉士)|ケアマネージャー|歯科(?:医師|助手|衛生士)|臨床検査技師|放射線技師|医師事務|研修医|専攻医')
PHYS=re.compile(r'医師(?!事務|紹介|一覧)|医員|健診医|専門医|医者|ドクター|physician|doctor',re.I)
HIRING=re.compile(r'募集|採用|求人|常勤|非常勤|中途|職員|応募|働きませんか')

def only_other(q):
    t=unicodedata.normalize('NFKC',q or '').strip()
    # Remove longer non-target terms before looking for a separate physician role.
    return bool(t and OTHER.search(t) and HIRING.search(t) and not PHYS.search(OTHER.sub('',t)))

def review_tier(r):
    if int(r['priority'])>=2:return 'doctor_priority'
    proofs=json.loads(r['proofs'])
    quotes=[p.get('quote',p.get('evidence_quote','')) for p in proofs]
    # Retain even ambiguous or empty proofs. A blank label cannot prove role.
    return 'other_role_secondary' if quotes and all(only_other(q) for q in quotes) else 'general_review'

def read(z,n):return list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig'))))
def write(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def run(source,out):
    out=Path(out);out.mkdir(exist_ok=False)
    with zipfile.ZipFile(source) as z:
        fs=read(z,'v392_live/all_facilities.csv');us=read(z,'v392_live/muse_urls.csv')
        url_fields=next(csv.reader(io.StringIO(z.read('v392_live/muse_urls.csv').decode('utf-8-sig'))))
    if not fs or len(fs)!=len({f['facility_id'] for f in fs}):raise ValueError('duplicate facility')
    if any(r['verified_vacancy']!='False' or r['auto_publish']!='False' or r['recruitment_status']!='要確認' for r in fs+us):raise ValueError('promotion drift')
    by=collections.defaultdict(list)
    ids={f['facility_id'] for f in fs}
    for u in us:
        if u['facility_id'] not in ids:raise ValueError('unknown facility in URL table')
        u['handoff_queue']=review_tier(u);by[u['facility_id']].append(u)
    result=[]
    for f in fs:
        rows=by[f['facility_id']];main=[r for r in rows if r['handoff_queue']!='other_role_secondary'];other=[r for r in rows if r['handoff_queue']=='other_role_secondary']
        if int(f['priority'])>0 and len(rows)!=int(f['candidate_urls']):raise ValueError('facility candidate count drift')
        if main:
            tier='doctor_priority' if any(r['handoff_queue']=='doctor_priority' for r in main) else 'general_review'
        elif other:tier='other_role_secondary'
        elif f['capture_stop_reason']:tier='unresolved'
        else:tier='not_found_in_scope'
        # Keep original classification and priority for audit. Never imply no doctor jobs.
        r=dict(f,handoff_queue=tier,primary_url_count=len(main),secondary_url_count=len(other),primary_review_urls=' | '.join(u['review_url'] for u in main),manual_search_text=' '.join([f['name'],f['address'],'公式 医師 採用']))
        result.append(r)
    order={'doctor_priority':0,'general_review':1,'other_role_secondary':2,'unresolved':3,'not_found_in_scope':4}
    result.sort(key=lambda r:(order[r['handoff_queue']],r['facility_id']))
    us.sort(key=lambda r:(order[r['handoff_queue']],-int(r['priority']),r['facility_id'],r['review_url']))
    for name,rs in [('all_facilities',result),('muse_priority',[r for r in result if r['handoff_queue']=='doctor_priority']),('muse_general',[r for r in result if r['handoff_queue']=='general_review']),('muse_candidates',[r for r in result if r['handoff_queue'] in ('doctor_priority','general_review')]),('muse_secondary',[r for r in result if r['handoff_queue']=='other_role_secondary']),('muse_unresolved',[r for r in result if r['handoff_queue']=='unresolved'])]:write(out/(name+'.csv'),rs,list(result[0]))
    write(out/'muse_all_urls.csv',us,url_fields+['handoff_queue']);write(out/'muse_primary_urls.csv',[r for r in us if r['handoff_queue']!='other_role_secondary'],url_fields+['handoff_queue']);write(out/'other_role_secondary_urls.csv',[r for r in us if r['handoff_queue']=='other_role_secondary'],url_fields+['handoff_queue'])
    s=dict(facilities=len(fs),facility_queues=dict(collections.Counter(r['handoff_queue'] for r in result)),url_queues=dict(collections.Counter(r['handoff_queue'] for r in us)),source_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest(),published=False,live_requests=0,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args();run(a.source,a.out)
