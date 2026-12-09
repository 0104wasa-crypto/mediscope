"""Offline V1.8.3 conservative rescue. No reference labels, network or publication.
Use exact recorded link edges from one capture; no merge across dates.
"""
import copy,json,re,zipfile
from muse_audit_v18 import compact,norm,host,digest,anchor_names,stale_asof,CLOSE,NON_EMPLOY,MULTI,verify_packet
from muse_audit_v181 import improve,index,chain,contiguous,CLOSURE_EXTRA

PHYS_HEAD=re.compile(r'^(?:(?:常勤|非常勤)医師|医師(?:\([^)]{1,30}\))?)$')
OTHER_HEAD=re.compile(r'^(?:看護師|看護助手|看護補助者|救急救命士|コメディカル|事務職員|医療事務|その他|薬剤師|理学療法士|歯科医師|研修医|専攻医)(?:\([^)]*\))?$')
ACCEPT=re.compile(r'(?:ご?応募(?:も|が)?可能(?:です)?|ご?応募(?:を)?(?:受け付け|受付)(?:ております|ています|中))')
GROUP_OPEN=re.compile(r'(?:当法人|当グループ)では.{0,50}医師を募集(?:して|行って)(?:います|おります)')
GROUP_RISK=re.compile(r'分院長|配属先未定|勤務地未定|転勤|別施設|他院勤務|派遣|研修医|専攻医')

def text(e):return norm(e['text']).strip()
def bad(t,day):return bool(CLOSE.search(t) or CLOSURE_EXTRA.search(t) or NON_EMPLOY.search(t) or stale_asof(t,day))
def ref(s,e):return s['source_id']+':'+e['id']
def raw_page(obs,p):
    matches=[q for q in obs['pages'] if q['url']==p['url'] and q['checked_at']==p['checked_at']]
    if len(matches)!=1:return None
    q=matches[0]
    if any(q.get(k)!=p.get(k) for k in ('root_url','root_provenance','from_url','requested_url','external_source_edge','identity')):return None
    return q

def edge(obs,parent,child):
    p=raw_page(obs,parent);q=raw_page(obs,child)
    return bool(p and q and q.get('from_url')==p['url'] and any(x['from_url']==p['url'] and x['url']==q.get('requested_url') for x in p.get('observed_links',[])))

def strong_master(f,p,obs):
    c=chain(f,p['page_id']);return bool(c and all(raw_page(obs,q) for q in c) and all(edge(obs,y,x) for x,y in zip(c,c[1:])) and all(q['identity']['whole_page'].get('name') and (q['identity']['whole_page'].get('address') or q['identity']['whole_page'].get('phone')) for q in (c[0],c[-1])))

def external_root(f,p,pages,obs):
    if p.get('root_provenance')!='reviewed_external_link':return None
    roots=[x for x in pages.values() if x['url']==p['root_url'] and not x.get('from_url')]
    if len(roots)!=1:return None
    root=roots[0];e=root.get('external_source_edge') or {};parent=next((q for q in pages.values() if q['url']==e.get('from_url')),None)
    if not parent or not strong_master(f,parent,obs) or not raw_page(obs,root) or e.get('url')!=root.get('requested_url'):return None
    if not any(x['url']==e['url'] and x['from_url']==parent['url'] for x in raw_page(obs,parent).get('observed_links',[])):return None
    if p!=root and not edge(obs,root,p):return None
    if p.get('external_source_edge')!=e:return None
    return root

def role_block(s,i):
    es=s['evidence'];end=i+1
    while end<len(es) and end-i<=45 and not OTHER_HEAD.fullmatch(text(es[end])) and not PHYS_HEAD.fullmatch(text(es[end])):end+=1
    block=es[i:end]
    if end==len(es) or not OTHER_HEAD.fullmatch(text(es[end])) or not contiguous(block+[es[end]]):return []
    return block

def acceptance(f,j,rs,pages,obs):
    if j['status']!='requirements_only' or j['scope_claim']!='explicit_target' or j.get('issues') or not j.get('specialty'):return None
    # Explicit application availability within a bounded general physician section,
    # not a shared contact banner or another profession's form.
    for r in j['role_refs']:
        s,i,e=rs[r];p=pages[s['page_id']]
        if not PHYS_HEAD.fullmatch(text(e)) or not strong_master(f,p,obs):continue
        block=role_block(s,i)
        if not block or any(bad(text(x),s['observation_date']) or GROUP_RISK.search(text(x)) or MULTI.search(text(x)) for x in block):continue
        for x in block:
            t=text(x);xr=ref(s,x)
            if xr not in j['scope_refs'] or not re.match(r'^応募方法\s*[|:：]',t) or not ACCEPT.search(t):continue
            if not any(n in compact(t) for n in anchor_names(f['facility'])) or not p['identity']['whole_page'].get('address'):continue
            # Explicit specialty in the section; avoid taking another role's qualification.
            if not any(j['specialty'] in y['text'] and ref(s,y) in j['field_refs']+j['role_refs'] for y in block):continue
            # Preserve all original refs. The contact proves context, not an explicit workplace.
            return ('contextual_target','job_local_application_acceptance',[r,xr],{'status':'open_wording','workplace':'','scope_claim':'contextual_target','status_refs':[xr]})
    return None

def option(f,j,rs,pages,obs):
    if j['status']!='open_wording' or j['scope_claim']!='explicit_option' or set(j['issues'])!={'scope_different_page'}:return None
    work=j.get('workplace','');sp=compact(j.get('specialty',''));em=compact(j.get('employment',''));addr=compact(f['facility']['address'])
    if not work or not sp or em not in ('常勤','非常勤') or len(addr)<8:return None
    # Match exact master name and address at the beginning of a labeled workplace row.
    names=anchor_names(f['facility']);w=compact(work)
    if not any(re.match(r'^(?:\[[A-Z0-9]+\]|【[A-Z0-9]+】)'+re.escape(n+addr)+r'(?!\d)',w) for n in names):return None
    for wr in j['scope_refs']:
        d,di,de=rs[wr];dp=pages[d['page_id']];root=external_root(f,dp,pages,obs)
        if not root or de['text']!=work:continue
        es=d['evidence'];wi=next((k for k in range(di-1,max(-1,di-10),-1) if compact(es[k]['text'])=='勤務地'),None)
        if wi is None or not all(re.match(r'^(?:\[[A-Z0-9]+\]|【[A-Z0-9]+】)',compact(x['text'])) for x in es[wi+1:di+1]):continue
        # A distinct workplace row corroborates multiple options, not a single assigned location.
        if not any(k!=di and re.match(r'^(?:\[[A-Z0-9]+\]|【[A-Z0-9]+】)',compact(es[k]['text'])) for k in range(wi+1,min(len(es),di+2))):continue
        for rr in j['role_refs']:
            s,ri,revidence=rs[rr]
            if s['source_id']!=d['source_id'] or compact(revidence['text'])!=em+'医師' or not 0<wi-ri<=35:continue
            block=es[ri:di+1]
            if not contiguous(block) or any(bad(text(x),d['observation_date']) or GROUP_RISK.search(text(x)) for x in block):continue
            fields=[ref(d,x) for x in block if compact(x['text'])==sp and ref(d,x) in j['field_refs']]
            if not fields:continue
            for sr in j['status_refs']:
                ss,si,se=rs[sr];p=pages[ss['page_id']]
                if ss['observation_date']!=d['observation_date'] or ss['source_id']==d['source_id'] or external_root(f,p,pages,obs)!=root:continue
                if not GROUP_OPEN.search(text(se)) or bad(text(se),ss['observation_date']) or si<1 or compact(ss['evidence'][si-1]['text'])!='医師' or not contiguous(ss['evidence'][si-1:si+1]):continue
                # Match specialty and employment on the observed corporate root;
                # the legend alone does not establish open status.
                rows=[(r0,s0,e0) for r0 in j['role_refs'] for s0,_,e0 in [rs[r0]] if s0['page_id']==root['page_id'] and compact(e0['text']).rstrip('|')==sp+'医('+em+')']
                if not rows:continue
                return ('explicit_option','linked_group_physician_role_and_location',[wr,ref(d,es[wi]),rr,*fields,sr,ref(ss,ss['evidence'][si-1]),rows[0][0]],{})
    return None

def improve183(f,answer,obs):
    if obs['facility']!=f['facility'] or obs['capture_status']!='observed':raise ValueError('capture facility mismatch')
    out=improve(f,answer);_,pages,rs=index(f)
    for j in out['jobs']:
        j['v183_change']='unchanged'
        if not out['complete'] or j.get('conflict_refs') or j.get('tier') not in ('review','not_open'):continue
        if any(r not in rs for k in ('role_refs','status_refs','scope_refs','field_refs') for r in j.get(k,[])):continue
        # No rescue of a facility-wide closure or any conflicting applicant claim.
        if any(re.search(r'閉院(?:中|しました|しております|となりました)',text(e)) for s in f['sources'] for e in s['evidence']):continue
        result=acceptance(f,j,rs,pages,obs) or option(f,j,rs,pages,obs)
        if not result:continue
        tier,why,refs,updates=result
        j['v183_previous']={k:copy.deepcopy(j[k]) for k in ('tier','status','scope_claim','issues','workplace')}
        j.update(updates);j['tier']=tier;j['v183_change']=why;j['v183_added_refs']=list(dict.fromkeys(refs));j['issues']=[]
        j['evidence'].update({r:rs[r][2]['text'] for r in refs})
    return out

def replay(packetzip,answerzip,capturezip):
    with zipfile.ZipFile(capturezip) as z:
        obs={o['facility']['facility_id']:o for o in map(json.loads,z.read('observations.jsonl').splitlines())}
        raw=json.loads(z.read('muse_input.json')); assert raw['packet_digest']==digest(raw['bundles'])
        originals={b['bundle_id']:b for b in raw['bundles']}
    with zipfile.ZipFile(packetzip) as z,zipfile.ZipFile(answerzip) as a:
        ps={p['packet_digest']:p for n in z.namelist() if n.endswith('.json') for p in [json.loads(z.read(n))]};seen=set();results=[]
        for n in a.namelist():
            if not n.endswith('.json') or n.startswith('__MACOSX/'):continue
            ans=json.loads(a.read(n));d=ans['packet_digest'];p=ps[d]
            if d in seen:raise ValueError('duplicate answer')
            seen.add(d);verify_packet(p,ans)
            for f in p['facilities']:
                for src in f['sources']:
                    b=originals[src['bundle_id']]
                    if b['facility_id']!=f['facility']['facility_id'] or any(src[k]!=b[k] for k in ('url','observation_date','evidence','source_incomplete')):raise ValueError('original source mismatch')
            fmap={f['facility']['facility_id']:f for f in p['facilities']}
            if {x['facility_id'] for x in ans['results']}!=set(fmap):raise ValueError('incomplete facilities')
            for x in ans['results']:
                fid=x['facility_id'];results.append(dict(improve183(fmap[fid],x,obs[fid]),packet_digest=d))
        if seen!=set(ps):raise ValueError('missing answers')
    return results
