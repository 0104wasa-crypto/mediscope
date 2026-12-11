"""Separate, opt-in organization source inventory. No cross-host traversal.
The frozen registry is a navigation aid, not proof of authorization. A live
operator must explicitly approve the listed roots; robots, terms, current deny
registry and prior group policy stops remain mandatory. Outputs are group-level
review leads, not confirmed workplace or vacancy assignments.
"""
import argparse,collections,csv,gzip,json,os,time
from pathlib import Path
from urllib.parse import urlsplit
import discover,clinic_discovery as clinic,hospital_live_review as live
import discovery_review_v39 as dr
from pilot_v33 import guarded_api
from integrated_capture_v41 import Transport,scope,kind_of,terminal
from frontier_review_v44 import STOP,eligible,contextual
from frontier_followup_v44 import fresh_edges,current_doctor
from role_review_v43 import Archive,load_records,read,write,require,digest
from organization_review_v42 import key
ROOTS={
'tmg':'https://www.tmg.or.jp/jobs/doctor/recruit/',
'mcp_saitama':'https://www.mcp-saitama.or.jp/recruit/doctor/graduate.php',
'iuhw':'https://www.iuhw.ac.jp/employ/doctor/index.html',
'ncc_central':'https://www.ncc.go.jp/jp/recruit/tsukiji_index.html',
'nho_chibaeast':'https://chiba-east.hosp.go.jp/news/cnt1_bosyuu_isi.html',
'wakasa':'https://recruit.wakasaclinic.com/doctor/',
}
def tasks(rows,records):
    by=collections.defaultdict(list)
    for r in rows:
        require(r['authorized_for_fetch']=='False' and r['verified_vacancy']=='False','registry drift')
        by[r['organization_id']].append(r)
    out=[]
    for g,u in ROOTS.items():
        rs=by[g];require(bool(rs) and all(r['portal_url']==u for r in rs),'root drift')
        prior=any(STOP.search(records[r['facility_id']]['result']['reason']) for r in rs if r['facility_id'] in records)
        out.append(dict(organization_id=g,root=u,member_count=len(rs),member_ids=' | '.join(sorted(r['facility_id'] for r in rs)),status='prior_group_policy_stop_no_retry' if prior else 'operator_approval_and_current_policy_required',authorized_for_fetch=False,verified_vacancy=False,auto_publish=False))
    return out
def literal_members(text,rows):
    t=key(text)
    return [r for r in rows if len(key(r['member_name']))>=5 and key(r['member_name']) in t]
def candidate(source,u,label,doctor):
    if not eligible(u,label):return 0
    lv,_=dr.classify_link(u,label,source)
    return 3 if contextual(u,label,source,doctor) else 2 if lv>=2 else 1 if lv==1 and dr.GENERIC_ENTRY.fullmatch(dr.norm(label)) else 0

def inspect(g,root,members,t,out):
    seen=set();queue=[(100,root,'','')];docs=[];links=[];matches=[];errors=[]
    while queue and len(docs)<8 and time.monotonic()<t.deadline-20:
        queue.sort(key=lambda x:(-x[0],x[1]));score,u,src,lab=queue.pop(0)
        if u in seen:continue
        seen.add(u)
        try:
            v,at,ct,b,txt,p=t.fetch(u,kind_of(u))
            if kind_of(u)=='html':t.terms_check(v,p)
            sha=digest(b);d=out/'raw'/g;d.mkdir(parents=True,exist_ok=True);fp=d/(sha+'.gz');fp.write_bytes(gzip.compress(b,mtime=0))
            seen.add(v)
            quotes=[]
            if kind_of(u)=='html':
                for x in p.structure.units:
                    q=x.get('text','')
                    if dr.classify_text(v,q,x.get('kind','text'),' '.join(h.get('text','') for h in x.get('heading_path',[])))[0]==3:quotes.append(q)
                    for r in literal_members(q,members):
                        matches.append(dict(organization_id=g,facility_id=r['facility_id'],member_name=r['member_name'],review_url=v,observed_at=at,source_sha256=sha,literal_quote=q[:500],same_unit_doctor_wording=bool(dr.physician(q) and dr.HIRING.search(q)),facility_mapping_verified=False,verified_vacancy=False,auto_publish=False))
                for dest,label in fresh_edges(v,txt):
                    rank=candidate(v,dest,label,bool(quotes))
                    # Explicitly named group members in observed recruitment
                    # links are useful leads, but not verified workplaces.
                    ms=literal_members(label,members)
                    if ms and dr.HIRING.search(dr.location(dest)+' '+label):rank=max(rank,2)
                    if not rank:continue
                    same=dr.same_host(root,dest) and scope(root,dest,kind_of(dest),label)
                    links.append(dict(organization_id=g,source_url=v,review_url=dest,link_label=label,observed_at=at,source_sha256=sha,scope='same_source_scope' if same else 'external_or_outside_scope_manual',named_member_ids=' | '.join(r['facility_id'] for r in ms),priority=rank,authorized_for_fetch=False,verified_vacancy=False,auto_publish=False))
                    if same and dest not in seen and not any(x[1]==dest for x in queue):queue.append((rank,dest,v,label))
            elif kind_of(u)=='pdf':
                for pp in p:
                    for q in pp['lines']:
                        if dr.classify_text(v,q)[0]==3:quotes.append(q)
                        for r in literal_members(q,members):
                            matches.append(dict(organization_id=g,facility_id=r['facility_id'],member_name=r['member_name'],review_url=v,observed_at=at,source_sha256=sha,literal_quote=q[:500],same_unit_doctor_wording=bool(dr.physician(q) and dr.HIRING.search(q)),facility_mapping_verified=False,verified_vacancy=False,auto_publish=False))
            docs.append(dict(organization_id=g,review_url=v,observed_at=at,content_type=ct,source_sha256=sha,raw_file=str(fp.relative_to(out)),discovery_source=src,discovery_label=lab,doctor_body_quotes=' | '.join(dict.fromkeys(quotes[:5])),verified_vacancy=False,auto_publish=False))
        except (PermissionError,live.Deferred,ValueError,OSError,UnicodeError) as e:
            errors.append(dict(organization_id=g,url=u,reason=str(e)[:200]))
            if terminal(e):break
        except Exception as e:
            errors.append(dict(organization_id=g,url=u,reason='capture_error:'+type(e).__name__));break
    return docs,links,matches,errors

def main():
    p=argparse.ArgumentParser();p.add_argument('--report',required=True);p.add_argument('--checkpoint',required=True);p.add_argument('--out',required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args()
    out=Path(a.out);out.mkdir(exist_ok=False)
    with Archive(a.report) as z:rr=read(z,'registry_routes_all_master.csv')
    with Archive(a.checkpoint) as z:_,records=load_records(z)
    ts=tasks(rr,records);write(out/'source_plan.csv',ts,list(ts[0]))
    if a.prepare_only:
        print(json.dumps(dict(source_roots=len(ts),mapped_facilities=sum(t['member_count'] for t in ts),requests=0,published=False)));return
    require(os.getenv('V441_PORTALS_CONFIRMED')=='yes' and os.getenv('V44_FREE_CONFIRMED')=='yes','explicit source and free allowance approval required')
    api=guarded_api(discover.api);denied=clinic.denied_hosts(api);deadline=time.monotonic()+12*60
    denied.update(live.host(r['facility']['website']) for r in records.values() if STOP.search(r['result']['reason']))
    denied.update(live.host(t['url']) for r in records.values() for t in r.get('transport_trace',[]) if t.get('status') in (401,403,429))
    denied.add('dr.tokushukai.or.jp')
    discover.UA='MediscopePilot/1.6';docs=[];links=[];matches=[];errors=[];requests=0
    for task in ts:
        g=task['organization_id'];root=task['root']
        if task['status']!='operator_approval_and_current_policy_required' or live.host(root) in denied or time.monotonic()>=deadline-30:
            errors.append(dict(organization_id=g,url=root,reason='prior_policy_or_time_budget_no_retry'));continue
        t=Transport(api,denied,root,deadline)
        ds,ls,ms,es=inspect(g,root,[r for r in rr if r['organization_id']==g],t,out);docs+=ds;links+=ls;matches+=ms;errors+=es;requests+=t.requests
    for n,rs,fields in [('portal_documents',docs,['organization_id','review_url','observed_at','content_type','source_sha256','raw_file','discovery_source','discovery_label','doctor_body_quotes','verified_vacancy','auto_publish']),('portal_links',links,['organization_id','source_url','review_url','link_label','observed_at','source_sha256','scope','named_member_ids','priority','authorized_for_fetch','verified_vacancy','auto_publish']),('member_literal_evidence',matches,['organization_id','facility_id','member_name','review_url','observed_at','source_sha256','literal_quote','same_unit_doctor_wording','facility_mapping_verified','verified_vacancy','auto_publish']),('errors',errors,['organization_id','url','reason'])]:write(out/(n+'.csv'),rs,fields)
    s=dict(source_roots=len(ts),requests=requests,documents=len(docs),links=len(links),member_literal_evidence=len(matches),doctor_same_unit_evidence=sum(x['same_unit_doctor_wording'] for x in matches),errors=len(errors),published=False)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
