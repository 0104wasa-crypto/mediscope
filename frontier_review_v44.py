"""V4.4 targeted discovery frontier and portal worklist.

Only actually observed links from hash-verified archived documents. Contextual
links are review leads, not physician vacancies or verified workplace. A
separate live follow-up must re-establish identity and every navigation edge
from the current official root. No cross-host crawling or policy-stop retries.
"""
import argparse,collections,csv,gzip,hashlib,json,re,time
from pathlib import Path
from urllib.parse import urlsplit,unquote
import discovery_review_v39 as dr
from integrated_capture_v41 import public_lead,scope,kind_of,Transport,terminal
from site_inventory_v38 import canonical,HTML,MAX_BODY
from identity_recovery_v391 import identity_evidence
from role_review_v43 import Archive,load_records,read,write,require,digest

DETAIL=re.compile(r'募集要項|求人要項|採用要項|募集条件|求人条件|採用条件|勤務条件|医師求人|医師募集|募集詳細')
SPECIALTY_PATH=re.compile(r'(?:^|[/_-])(?:nephrology|cardiology|gastroenterology|internalmedicine|internal[-_]medicine|surgery|dermatology|pediatrics|anesthesiology|radiology|ophthalmology|urology|psychiatry|neurology|orthopedics|obstetrics|gynecology|dialysis|doctor[0-9]+)(?:[/_.-]|$)',re.I)
OTHER_LINK=re.compile(r'看護職員|介護(?:支援|職|のお仕事)|ケアマネ|ケアプラン|医療マネジメント職|臨床工学|病院事務|調理師|診療情報管理|医療情報システム|看護職|medical[-_]engineering|nurs(?:e|ing)|care[-_]staff|care[-_]manager|officework|(?:^|/)recruit/(?:office|me|msw|zimu)(?:/|$)|受験申込書|ハラスメント|個人情報保護|privacy[-_]policy|accessibility[-_]policy|通所リハビリ',re.I)
FORM=re.compile(r'(?:^|[/_-])(?:mailform|mail[-_]form|application[-_]form|entry[-_]form|contact[-_]form)(?:[/_.-]|$)',re.I)
STOP=re.compile(r'prior_policy|denied|blocked|robots|restriction|terms|HTTP\s*(?:401|403|429)|https_downgrade',re.I)
FOLLOW_REASONS={'bounded_frontier_remaining','request_or_time_budget','raw_storage_budget','bounded_scope_observed'}

def eligible(u,label):
    return bool(public_lead(u) and not dr.third_party(u) and dr.eligible(u) and not dr.ACTION.search(dr.norm(label)) and not FORM.search(dr.location(u)) and not OTHER_LINK.search(dr.location(u)+' '+dr.norm(label)) and not re.search(r'履歴書|応募用紙|応募申込書|健康診断書|誓約書|申請書',label))

def contextual(u,label,source,source_doctor):
    if not eligible(u,label) or not source_doctor:return False
    l=dr.norm(label);p=dr.location(u)
    if dr.OTHER.search(l+' '+p) or dr.BACKGROUND.search(p):return False
    if DETAIL.search(l) and (dr.physician(l) or dr.physician(p) or SPECIALTY_PATH.search(p)):return True
    return bool(dr.HIRING.search(p) and SPECIALTY_PATH.search(p) and not re.search(r'医師紹介|職員紹介|患者募集',l))

def source_doctor(row):
    if not row or row.get('role_review')=='other_role_body_secondary':return False
    if row.get('role_review')=='explicit_doctor_role_list':return True
    if int(row['priority'])<2:return False
    ps=json.loads(row['proofs'])
    if any(int(p['priority'])>=3 and p.get('source_kind') in ('archived_body','inventory_body') and p.get('source_url')==row['review_url'] for p in ps):return True
    # A literal doctor-recruitment anchor into a captured doctor path is
    # a navigation context, not proof of a current vacancy.
    return bool(row.get('source_acquisition')=='原文取得済み' and dr.HIRING.search(dr.location(row['review_url'])) and dr.physician(dr.location(row['review_url'])) and any(int(p['priority'])>=2 and dr.physician(dr.norm(p.get('quote',''))) and dr.HIRING.search(dr.norm(p.get('quote',''))) for p in ps))

def snapshot(z,m,r,page):
    ss=[s for s in r['snapshots'] if s['url']==page['url'] and s['checked_at']==page['checked_at']]
    require(len(ss)==1,'snapshot provenance')
    s=ss[0];b=z.read(s['raw_file']);require(digest(b)==m['files'][s['raw_file']],'compressed snapshot hash')
    # Limit decompression to the original capture bound.
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(b)) as fp:raw=fp.read(MAX_BODY+1)
    require(len(raw)<=MAX_BODY and len(raw)==s['bytes'] and digest(raw)==s['sha256'],'snapshot hash')
    return s

def edges(p):
    for e in p.get('observed_links',[]):
        if e.get('from_url')==p['url'] and e.get('url') and public_lead(e['url']):
            yield e

def paths(r):
    """Archive is only a proposed route. Exact current links are required live."""
    ps={p['url']:p for p in r['pages'] if p.get('source_kind','html')=='html'}
    roots=[p['url'] for p in ps.values() if p.get('stage')=='root']
    if len(roots)!=1:return {}
    root=roots[0];out={root:[root]};q=collections.deque([root])
    while q:
        u=q.popleft()
        if len(out[u])>=3:continue
        for e in edges(ps[u]):
            v=e['url'];l=e.get('link_label','')
            if v in ps and v not in out and scope(r['facility']['website'],v,'html',l) and eligible(v,l):
                out[v]=out[u]+[v];q.append(v)
    return out

def plan(report,checkpoint,out):
    out=Path(out);out.mkdir(exist_ok=False)
    with Archive(report) as z:
        fs=read(z,'all_facilities.csv');us=read(z,'muse_primary_urls.csv');rr=read(z,'registry_routes_all_master.csv')
    ids={f['facility_id'] for f in fs};require(len(ids)==len(fs),'duplicate facilities')
    fby={f['facility_id']:f for f in fs}
    primary={(u['facility_id'],u['review_url']):u for u in us}
    known={(u['facility_id'],dr.eval_key(u['review_url'])) for u in us}
    context={};pending={};external={};verified=set()
    with Archive(checkpoint) as z:
        m,records=load_records(z);require(set(records)==ids,'cohort drift')
        for fid,r in records.items():
            f=fby[fid];require(all((r['facility'].get(k) or '')==f[k] for k in ('name','address','website','prefecture','facility_type')),'metadata drift')
            require(r['verified_vacancy'] is False and r['auto_publish'] is False,'promotion drift')
        stopped={dr.eval_key(r['facility']['website'])[0] for r in records.values() if STOP.search(r['result']['reason'])}
        # Also honor denials observed on any actual request host.
        stopped.update(dr.eval_key(t['url'])[0] for r in records.values() for t in r.get('transport_trace',[]) if t.get('status') in (401,403,429))
        for fid,r in records.items():
            root=r['facility']['website'];host=dr.eval_key(root)[0];pmap=paths(r)
            seen={dr.eval_key(s['url']) for s in r['snapshots']}
            failed={dr.eval_key(t['url']) for t in r.get('transport_trace',[]) if t.get('status')!=200 and t.get('kind')!='robots'}
            for p in r['pages']:
                if p.get('source_kind','html')!='html':continue
                source=p['url'];doc=source_doctor(primary.get((fid,source)))
                for e in edges(p):
                    u=e['url'];l=e.get('link_label','');k=(fid,dr.eval_key(u))
                    if dr.eval_key(u)==dr.eval_key(source) or not eligible(u,l):continue
                    lv,reason=dr.classify_link(u,l,source)
                    c=contextual(u,l,source,doc)
                    if not lv and not c:continue
                    if not c and lv==1 and not dr.GENERIC_ENTRY.fullmatch(dr.norm(l)) and not dr.HIRING.search(l):continue
                    if not c and lv==1 and dr.OTHER.search(l+' '+dr.location(u)):continue
                    sk=(fid,source,p['checked_at'])
                    if sk not in verified:snapshot(z,m,r,p);verified.add(sk)
                    row=dict(facility_id=fid,name=fby[fid]['name'],website=root,review_url=u,source_url=source,link_label=l,observed_at=p['checked_at'],source_sha256=next(s['sha256'] for s in r['snapshots'] if s['url']==source and s['checked_at']==p['checked_at']),reason='doctor_page_detail_link' if c else reason,score=150 if c else 120 if lv>=2 else 70,existing_primary=k in known,already_captured=dr.eval_key(u) in seen,authorized_for_fetch=False,verified_vacancy=False,auto_publish=False)
                    def keep(d,x):
                        old=d.get(k)
                        if old is None or (x['score'],x['source_url'],x['review_url'])>(old['score'],old['source_url'],old['review_url']):d[k]=x
                    if c and k not in known:keep(context,row)
                    if not dr.same_host(root,u):
                        if not dr.same_host(root,source):continue
                        keep(external,row);continue
                    # Only live candidate sites with known supported identity and
                    # no policy stop, prior failed target, forms or unseen chain.
                    if host in stopped or r['result']['reason'] not in FOLLOW_REASONS or r.get('identity_strength')!='name_contact' or source not in pmap or dr.eval_key(u) in seen|failed or not scope(root,u,kind_of(u),l):continue
                    if u in pmap[source]:continue
                    if lv<2 and not c and not dr.GENERIC_ENTRY.fullmatch(dr.norm(l)):continue
                    keep(pending,dict(row,proposed_chain=json.dumps(pmap[source]+[u],ensure_ascii=False),route_status='fresh_root_and_edge_revalidation_required'))
    # One shared portal task per exact registry organization/portal, not per facility.
    groups=collections.defaultdict(list)
    for r in rr:
        require(r['authorized_for_fetch']=='False' and r['verified_vacancy']=='False','registry promotion drift')
        groups[(r['organization_id'],r['portal_url'])].append(r)
    portals=[]
    for (gid,u),rs in sorted(groups.items()):
        portals.append(dict(organization_id=gid,organization_name=rs[0]['organization_name'],portal_url=u,membership_source_url=rs[0]['membership_source_url'],recruitment_source_url=rs[0]['recruitment_source_url'],mapped_facilities=len({r['facility_id'] for r in rs}),mapped_facility_ids=' | '.join(sorted({r['facility_id'] for r in rs})),cohort_facilities=sum(r['facility_id'] in ids for r in rs),route_status='prior_policy_stop_manual_only' if dr.eval_key(u)[0] in stopped or dr.eval_key(u)[0]=='dr.tokushukai.or.jp' else 'separate_source_policy_and_scope_review_required',authorized_for_fetch=False,verified_vacancy=False))
    # Bound follow-up to 3 paths per facility; retain all remaining leads.
    rank=lambda r:(-r['score'],r['facility_id'],r['review_url'])
    pending=sorted(pending.values(),key=rank);selected=[];counts=collections.Counter()
    for r in pending:
        if counts[r['facility_id']]<3:selected.append(r);counts[r['facility_id']]+=1
    context=sorted(context.values(),key=rank);external=sorted(external.values(),key=rank)
    base=['facility_id','name','website','review_url','source_url','link_label','observed_at','source_sha256','reason','score','existing_primary','already_captured','authorized_for_fetch','verified_vacancy','auto_publish']
    for name,rows,fields in [('contextual_new_review_urls',context,base),('same_host_all_pending',pending,base+['proposed_chain','route_status']),('same_host_selected',selected,base+['proposed_chain','route_status']),('external_observed_review_urls',external,base),('portal_review_tasks',portals,list(portals[0]) if portals else ['organization_id','portal_url'])]:
        write(out/(name+'.csv'),rows,fields)
    s=dict(facilities=len(fs),verified_source_pages=len(verified),contextual_new_urls=len(context),contextual_new_facilities=len({r['facility_id'] for r in context}),same_host_pending_urls=len(pending),selected_urls=len(selected),selected_facilities=len(counts),external_observed_urls=len(external),external_observed_facilities=len({r['facility_id'] for r in external}),portal_tasks=len(portals),registry_mapped_facilities=len({r['facility_id'] for r in rr}),prior_stop_hosts=len(stopped),new_requests=0,published=False,reference_labels_used=False)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False));return s

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--report',required=True);p.add_argument('--checkpoint',required=True);p.add_argument('--out',required=True);a=p.parse_args();plan(a.report,a.checkpoint,a.out)
