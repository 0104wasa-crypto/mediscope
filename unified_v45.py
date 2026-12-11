"""V4.5: conservative discovery scoring and one review-only Muse handoff.
Known portal/registry routes and external links never count as autonomous
facility capture. No vacancy adjudication, master edits or auto publication.
"""
import argparse, collections, csv, gzip, hashlib, io, json, os
from pathlib import Path
from functools import partial
import discover
import hospital_live_review as live
import discovery_review_v39 as dr
import batch_discovery_v41 as batch
from integrated_capture_v41 import capture, public_lead, MAX_BODY
from frontier_review_v44 import contextual, eligible, plan, STOP
from role_review_v43 import Archive, read, write, require, digest, signal, load_records, run as role_run
from pilot_v15 import blind_meta
from pilot_v33 import guarded_api

FIELDS=['facility_id','name','review_url','source_url','link_label','evidence_quote','observed_at','source_sha256','document_sha256','evidence_type','review_tier','scope','captured_document','source_proofs','verified_vacancy','auto_publish']
RANK={'doctor_body':4,'doctor_navigation':3,'general_review':2,'manual_external':1}
def context_rank(source,units):
    doctor=bool(signal({'units':units})['doctor_role_quotes']) or any(dr.classify_text(source,x.get('text',''),x.get('kind','text'),' '.join(h.get('text','') for h in x.get('heading_path',[])))[0]==3 for x in units)
    return lambda u,label: 1450 if contextual(u,label,source,doctor) else 0

def rawcheck(z,path,sha):
    require(bool(path and sha),'missing raw proof')
    with gzip.GzipFile(fileobj=io.BytesIO(z.read(path))) as f:b=f.read(MAX_BODY+1)
    require(len(b)<=MAX_BODY and digest(b)==sha,'raw evidence mismatch')

def merge(report,plan_dir,out,follow=None,portals=None):
    out=Path(out);out.mkdir(exist_ok=False)
    with Archive(report) as z:
        fs=read(z,'all_facilities.csv'); primary=read(z,'muse_primary_urls.csv'); reg=read(z,'registry_routes_all_master.csv')
        secondary=read(z,'secondary_other_role_urls.csv')
    fby={f['facility_id']:f for f in fs}
    require(len(fby)==len(fs) and bool(fs),'facility cohort drift')
    require(all(x['verified_vacancy']=='False' and x['auto_publish']=='False' for x in fs+primary+secondary),'promotion drift')
    rejected={(x['facility_id'],dr.eval_key(x['review_url'])) for x in secondary}
    evidence=[]
    def add(r,u,src,typ,tier,quote='',label='',sha='',docsha='',at='',captured=False,proofs=''):
        fid=r['facility_id'];require(fid in fby,'orphan facility')
        if not public_lead(u) or dr.third_party(u) or not public_lead(src):return
        if typ!='v43_primary' and (fid,dr.eval_key(u)) in rejected:return
        if not dr.same_host(fby[fid]['website'],u) or not dr.same_host(fby[fid]['website'],src):tier='manual_external'
        evidence.append(dict(facility_id=fid,name=fby[fid]['name'],review_url=u,source_url=src,link_label=label,evidence_quote=quote,observed_at=at,source_sha256=sha,document_sha256=docsha,evidence_type=typ,review_tier=tier,scope='external_manual' if tier=='manual_external' else 'facility_site_review',captured_document=captured,source_proofs=proofs,verified_vacancy=False,auto_publish=False))
    for r in primary:
        proofs=json.loads(r['proofs'])
        body=any(int(p['priority'])>=3 and p.get('source_kind') in ('archived_body','inventory_body','pdf_body') and dr.eval_key(p.get('source_url',''))==dr.eval_key(r['review_url']) for p in proofs)
        explicit=r.get('role_review')=='explicit_doctor_role_list'
        tier='doctor_body' if body or explicit else 'doctor_navigation' if int(r['priority'])>=2 else 'general_review'
        add(r,r['review_url'],r['review_url'] if explicit else r['evidence_url'],'v43_primary',tier,r.get('role_evidence') or r['evidence_quote'],sha=r.get('role_evidence_sha256',''),at=r.get('role_evidence_at') or r['observed_at'],captured=r['source_acquisition']=='原文取得済み',proofs=r['proofs'])
    with Archive(plan_dir) as z:
        selected=read(z,'same_host_selected.csv')
        context=read(z,'contextual_new_review_urls.csv')
        external=read(z,'external_observed_review_urls.csv')
        pending=read(z,'same_host_all_pending.csv')
        groups=read(z,'portal_review_tasks.csv')
    for r in context+external:
        require(r['verified_vacancy']=='False' and r['auto_publish']=='False','plan promotion')
        add(r,r['review_url'],r['source_url'],'observed_context' if r in context else 'observed_external','doctor_navigation' if r in context else 'manual_external',label=r['link_label'],sha=r['source_sha256'],at=r['observed_at'],captured=r['already_captured']=='True')
    if follow:
        allowed={(r['facility_id'],r['review_url'],r['source_url']) for r in selected}
        with Archive(follow) as z:
            rs=read(z,'fresh_review_urls.csv')
            for r in rs:
                require((r['facility_id'],r['review_url'],r['archived_source']) in allowed,'unplanned followup')
                require(r['verified_vacancy']=='False' and r['auto_publish']=='False','followup promotion')
                rawcheck(z,r['source_raw_file'],r['source_sha256']);rawcheck(z,r['document_raw_file'],r['document_sha256'])
                require(r['result'] in ('doctor_body_review','fresh_link_and_document_review'),'unexpected followup result')
                add(r,r['actual_url'],r['source_url'],'fresh_followup','doctor_body' if r['result']=='doctor_body_review' and r['doctor_quotes'] else 'doctor_navigation' if r['contextual_link']=='True' or dr.classify_link(r['actual_url'],r['link_label'],r['source_url'])[0]>=2 else 'general_review',r['doctor_quotes'],r['link_label'],r['source_sha256'],r['document_sha256'],r['observed_at'],True)
            follow_all=read(z,'results.csv')
        write(out/'followup_all_results.csv',follow_all,list(follow_all[0]) if follow_all else ['facility_id','result'])
    group_leads=[]
    if portals:
        known={(r['organization_id'],r['portal_url']) for r in reg}
        with Archive(portals) as z:
            portal_plan=read(z,'source_plan.csv')
            require(all((r['organization_id'],r['root']) in known for r in portal_plan),'unknown portal root')
            roots={r['organization_id']:r['root'] for r in portal_plan}
            docs=read(z,'portal_documents.csv')
            source_docs={}
            for d in docs:
                require(d['verified_vacancy']=='False' and d['auto_publish']=='False' and dr.same_host(roots[d['organization_id']],d['review_url']),'portal document scope')
                rawcheck(z,d['raw_file'],d['source_sha256']);source_docs[(d['organization_id'],d['review_url'],d['source_sha256'])]=d
                if d['doctor_body_quotes']:
                    group_leads.append(dict(organization_id=d['organization_id'],review_url=d['review_url'],source_url=d['review_url'],evidence_quote=d['doctor_body_quotes'],source_sha256=d['source_sha256'],observed_at=d['observed_at'],scope='group_body_review',facility_mapping_verified=False,verified_vacancy=False,auto_publish=False))
            for r in read(z,'portal_links.csv'):
                require((r['organization_id'],r['source_url'],r['source_sha256']) in source_docs,'portal source missing')
                require(r['verified_vacancy']=='False' and r['auto_publish']=='False','portal promotion')
                if int(r['priority'])<2 or not eligible(r['review_url'],r['link_label']):continue
                group_leads.append(dict(organization_id=r['organization_id'],review_url=r['review_url'],source_url=r['source_url'],evidence_quote=r['link_label'],source_sha256=r['source_sha256'],observed_at=r['observed_at'],scope='group_link_review',facility_mapping_verified=False,verified_vacancy=False,auto_publish=False))
            members=read(z,'member_literal_evidence.csv')
            errors=read(z,'errors.csv')
        write(out/'portal_member_literal_evidence.csv',members,list(members[0]) if members else ['organization_id','facility_id'])
        write(out/'portal_errors.csv',errors,list(errors[0]) if errors else ['organization_id','reason'])
    best={}
    for r in evidence:
        k=(r['facility_id'],dr.eval_key(r['review_url']))
        score=lambda x:(RANK[x['review_tier']],x['captured_document'],x['observed_at'])
        if k not in best or score(r)>score(best[k]):best[k]=r
    rows=sorted(best.values(),key=lambda r:(r['facility_id'],-RANK[r['review_tier']],r['review_url']))
    by=collections.defaultdict(list)
    for r in rows:by[r['facility_id']].append(r)
    result=[]
    for f in fs:
        rs=by[f['facility_id']]; own=[r for r in rs if r['scope']=='facility_site_review']
        auto=[r for r in own if r['review_tier'] in ('doctor_body','doctor_navigation')]
        queue='doctor_review' if auto else 'general_review' if own else 'external_manual' if rs else f['combined_review_queue']
        result.append(dict(f,v45_review_queue=queue,v45_candidate_count=len(rs),v45_autonomous_doctor_candidate_count=len(auto),v45_review_urls=' | '.join(r['review_url'] for r in rs[:10]),v45_external_count=len(rs)-len(own)))
    write(out/'evidence_rows.csv',evidence,FIELDS);write(out/'muse_review_urls.csv',rows,FIELDS)
    write(out/'all_facilities.csv',result,list(result[0]))
    write(out/'muse_dispatch.csv',[f for f in result if f['v45_candidate_count'] or f['v45_review_queue'] not in ('separate_review','other_role_body_secondary','bounded_no_candidate','no_candidate','low_only')],list(result[0]))
    for name,rs,fields in [('secondary_other_role_urls',secondary,list(secondary[0]) if secondary else ['facility_id','review_url']),('registry_routes_manual',reg,list(reg[0]) if reg else ['facility_id','review_url']),('group_review_tasks',groups,list(groups[0]) if groups else ['organization_id','portal_url']),('pending_routes',pending,list(pending[0]) if pending else ['facility_id','review_url']),('group_review_urls',group_leads,['organization_id','review_url','source_url','evidence_quote','source_sha256','observed_at','scope','facility_mapping_verified','verified_vacancy','auto_publish'])]:
        write(out/(name+'.csv'),rs,fields)
    s=dict(facilities=len(fs),old_primary_urls=len(primary),unique_review_urls=len(rows),facility_site_urls=sum(r['scope']=='facility_site_review' for r in rows),external_manual_urls=sum(r['scope']=='external_manual' for r in rows),tiers=dict(collections.Counter(r['review_tier'] for r in rows)),queues=dict(collections.Counter(f['v45_review_queue'] for f in result)),autonomous_doctor_candidate_facilities=sum(bool(f['v45_autonomous_doctor_candidate_count']) for f in result),group_review_leads=len(group_leads),independent_accuracy_verified=False,published=False)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False),flush=True)
    return s

PREFS=('東京都','神奈川県','埼玉県','千葉県')
SEED='mediscope-v45-blind-20261212'
def exclusions():
    ids=set();hosts=set()
    for p in sorted(Path('validation').glob('*cohort.json'))+ [Path('validation/organization_master_candidates_v42.json'),Path('validation/v14_facilities.json'),Path('validation/v12_pilot_ids.json')]:
        j=json.loads(p.read_text(encoding='utf-8'));rs=j if isinstance(j,list) else j.get('facilities',[])
        if isinstance(j,dict):
            ids.update(j.get('excluded_prior_ids',[]));hosts.update(j.get('excluded_previous_master_hosts',[]))
        for r in rs:
            ids.add(r['facility_id'])
            if r.get('website'):hosts.add(live.host(r['website']))
    for p in (Path('validation/holdout_ids.csv'),Path('validation/dots_truth_100.csv')):
        with p.open(encoding='utf-8-sig',newline='') as f:
            ids.update(r['facility_id'] for r in csv.DictReader(f) if r.get('facility_id'))
    return ids,hosts

def choose(rows,ids,hosts):
    used=set(hosts);chosen=[]
    for pref in PREFS:
        for kind in ('hospital','clinic'):
            rs=[r for r in rows if r['prefecture']==pref and r['facility_type']==kind and r['facility_id'] not in ids and r.get('website') and public_lead(r['website']) and not dr.third_party(r['website']) and live.host(r['website'])]
            rs.sort(key=lambda r:digest((SEED+'|'+r['facility_id']).encode()))
            n=0
            for r in rs:
                h=live.host(r['website'])
                if h in used:continue
                used.add(h);chosen.append(blind_meta(r));n+=1
                if n==25:break
            require(n==25,'insufficient eligible facilities in '+pref+' '+kind)
    require(len({f['facility_id'] for f in chosen})==200,'duplicate holdout')
    return chosen

def prepare(out):
    out=Path(out);out.mkdir(exist_ok=False)
    ids,hosts=exclusions();api=guarded_api(discover.api);rows=[]
    # Existing read-only master endpoint, stable ordering and bounded pages.
    for pref in PREFS:
        for kind in ('hospital','clinic'):
            offset=0
            while True:
                page=api('facilities',{'select':'facility_id,name,address,website,prefecture,facility_type','prefecture':'eq.'+pref,'facility_type':'eq.'+kind,'website_url_valid':'eq.true','order':'facility_id','limit':500,'offset':offset})
                require(isinstance(page,list),'invalid master response')
                rows.extend(page)
                if len(page)<500:break
                offset+=len(page);require(offset<=40000,'master pagination cap')
    require(len({r['facility_id'] for r in rows})==len(rows),'master pagination drift')
    chosen=choose(rows,ids,hosts)
    cohort=dict(seed=SEED,design='25 per prefecture/type; valid master websites only; exclude earlier known IDs and hosts; no recruitment outcomes used',excluded_prior_ids=sorted(ids),excluded_previous_master_hosts=sorted(hosts),facilities=chosen)
    (out/'cohort.json').write_text(json.dumps(cohort,ensure_ascii=False,indent=2),encoding='utf-8')
    write(out/'facilities.csv',chosen,list(chosen[0]))
    (out/'instructions.txt').write_text("""独立調査：添付facilities.csvの200施設のみ、公式サイト・公式法人採用サイト・公式PDFを調べる。現在募集中かは問わず、一般医師の採用ページや直接関連する案内・過去募集も対象。研修医・専攻医のみ、他職種のみ、医師紹介、患者向け案内は対象外。施設の入替禁止。Mediscope出力は見ない。施設単位CSV: facility_id,reference_status（page_found / no_page_in_checked_scope / unknown）,scope_notes,reviewed_at。ページ単位CSV: facility_id,reference_url,page_type,evidence_quote,workplace_evidence,reviewed_at,notes。見つけたページの実URLと根拠原文を記録。法人共通ページは対象施設との関係を区別する。アクセス制限・利用規約遵守。陰性は不存在の証明ではない。""",encoding='utf-8')
    print(json.dumps(dict(holdout_facilities=len(chosen),eligible_master_rows=len(rows),excluded_ids=len(ids),excluded_hosts=len(hosts),cohort_sha256=digest((out/'cohort.json').read_bytes())),ensure_ascii=False))

def fresh(cohort,checkpoint,report,prior_checkpoint):
    require(os.getenv('V45_FREE_CONFIRMED')=='yes','free allowance confirmation required')
    p=Path(cohort);j=json.loads(p.read_text(encoding='utf-8'));rows=j['facilities'];ids,hosts=exclusions()
    require(j['seed']==SEED and len(rows)==200 and len({r['facility_id'] for r in rows})==200 and len({live.host(r['website']) for r in rows})==200,'holdout drift')
    require(not ids.intersection(r['facility_id'] for r in rows) and not hosts.intersection(live.host(r['website']) for r in rows),'holdout overlap')
    require(collections.Counter((r['prefecture'],r['facility_type']) for r in rows)=={(p,k):25 for p in PREFS for k in ('hospital','clinic')},'holdout strata drift')
    with Archive(prior_checkpoint) as z:
        _,records=load_records(z)
    denied={live.host(r['facility']['website']) for r in records.values() if STOP.search(r['result']['reason'])}
    denied.update(live.host(t['url']) for r in records.values() for t in r.get('transport_trace',[]) if t.get('status') in (401,403,429))
    obs=batch.batch(rows,{},checkpoint,minutes=50,cohort_path=p,prior_sha='no_prior_observations',capture_fn=partial(capture,context_rank=context_rank),extra_denied=denied)
    batch.export(obs,report,set(),fresh_label='fresh_200')

if __name__=='__main__':
    p=argparse.ArgumentParser();sp=p.add_subparsers(dest='cmd',required=True)
    q=sp.add_parser('merge');q.add_argument('--report',required=True);q.add_argument('--plan',required=True);q.add_argument('--out',required=True);q.add_argument('--follow');q.add_argument('--portals')
    q=sp.add_parser('prepare');q.add_argument('--out',required=True)
    q=sp.add_parser('fresh');q.add_argument('--cohort',required=True);q.add_argument('--checkpoint',required=True);q.add_argument('--report',required=True);q.add_argument('--prior-checkpoint',required=True)
    a=p.parse_args()
    if a.cmd=='merge':merge(a.report,a.plan,a.out,a.follow,a.portals)
    elif a.cmd=='prepare':prepare(a.out)
    else:fresh(a.cohort,a.checkpoint,a.report,a.prior_checkpoint)
