"""V1.8.1 offline overlay. Never reads independent reference during prediction.
Repairs only named v18 blockers, preserves all other judgments. No network.
"""
import argparse, copy, json, re, zipfile
from pathlib import Path
from urllib.parse import urlsplit
from muse_audit_v18 import (verify_packet, verify_facility, contextual_path, anchor_names,
    compact, norm, host, digest, loadz, OPEN, CLOSE, MULTI, NON_EMPLOY, stale_asof)

NAME_PREFIX=re.compile(r'^(?:公立|国立|市立|県立|都立|(?:社会医療法人|特定医療法人|医療法人)(?:社団|財団)?[^\s]{1,30})$')
# Conditional future closing, not an assertion that the quota is filled.
FUTURE=re.compile(r'(?:定員|採用者|採用予定人数)(?:に達し|が?決定し?|が?決まり)次第[、,]?\s*(?:今回の)?募集(?:は|を)?\s*締め?切(?:らせていただきます|ります|いたします|します)(?:ので[、,]?ご了承ください)?[。.]?')
CLOSURE_EXTRA=re.compile(r'閉院(?:中|しました|しております)|募集(?:は|を)?(?:既に|すでに)?終了|募集(?:は|を)?締め?切(?:りました|っております|とさせていただきました)|募集(?:を)?しておりません|受付(?:は|を)?終了|定員に達(?:しました|しています|しております|している)|充足済|募集停止|募集休止')
PRESENT=re.compile(r'(?:現在|ただいま|只今).{0,45}募集(?:を)?(?:行って|して)?(?:います|おります)|募集中')
NOTICE=re.compile(r'^現在[、,]?下記の(常勤|非常勤)医師の募集(?:を)?(?:行って|して)?(?:います|おります)[。.]?$')
LOCATION=re.compile(r'^勤務地\s*[|:：]\s*(.+)$')

def index(f):
    sources={s['source_id']:s for s in f['sources']}; pages={p['page_id']:p for p in f['page_index']}
    refs={f'{sid}:{e["id"]}':(s,i,e) for sid,s in sources.items() for i,e in enumerate(s['evidence'])}
    if len(refs)!=sum(len(s['evidence']) for s in sources.values()):raise ValueError('duplicate evidence')
    return sources,pages,refs

def chain(f,pid):
    """Exact recorded path to master. Root and page must match facility name."""
    pages={p['page_id']:p for p in f['page_index']}; urls={p['url']:p for p in pages.values()}; master=f['facility']['website']; h=host(master); rootpath=urlsplit(master).path.rstrip('/')
    if f.get('official_status')!='verified_name_match' or not h:return []
    p=pages[pid]; out=[]; seen=set()
    while p:
        u=urlsplit(p['url']); path=u.path.rstrip('/')
        if p['page_id'] in seen or host(p['url'])!=h or p.get('root_provenance')!='master' or (rootpath and path!=rootpath and not path.startswith(rootpath+'/')) or not p.get('identity',{}).get('whole_page',{}).get('name'):return []
        seen.add(p['page_id']);out.append(p)
        if not p.get('from_url'):
            if path!=rootpath or u.query!=urlsplit(master).query:return []
            return out
        p=urls.get(p['from_url'])
    return []

def strong(f,pid):
    c=chain(f,pid)
    return bool(c and all(p['identity']['whole_page'].get('address') and p['identity']['whole_page'].get('phone') for p in (c[0],c[-1])))

def full_name_in_context(f,p):
    n=compact(f['facility']['name'])
    return any(n in compact(t) for t in p.get('identity_context',[]))

def anchored_alias(f,work,pid):
    n=compact(f['facility']['name']);w=compact(work); c=chain(f,pid)
    return bool(len(w)>=4 and w.endswith(('病院','クリニック','診療所','医院','医療センター')) and n.endswith(w) and NAME_PREFIX.fullmatch(n[:-len(w)]) and c and strong(f,pid) and all(full_name_in_context(f,p) for p in (c[0],c[-1])))

def address(s):
    s=compact(s);s=re.sub(r'^[〒]?\d{3}-\d{4}','',s);s=re.sub(r'^[^都道府県]{1,4}[都道府県]','',s);s=re.sub(r'[‐‑‒–—―−ー]','-',s);s=re.sub(r'(?<=\d)(?:丁目|番地|番)(?=\d)','-',s);s=re.sub(r'(?<=\d)号$','',s)
    return s

def literal_location(f,work,t,pid):
    m=LOCATION.fullmatch(norm(t))
    if not m:return False
    val=compact(m[1]);w=compact(work);match=re.fullmatch(re.escape(w)+r'\(([^()]+)\)',val)
    a=address(f['facility'].get('address',''))
    return bool(match and len(a)>=8 and a==address(match[1]) and strong(f,pid) and (w in anchor_names(f['facility']) or anchored_alias(f,work,pid)))

def no_conflict(s):
    return not (CLOSE.search(norm(s)) or CLOSURE_EXTRA.search(norm(s)) or NON_EMPLOY.search(norm(s)))

def contiguous(es):
    return all(type(e.get('source_index')) is int for e in es) and all(y['source_index']==x['source_index']+1 for x,y in zip(es,es[1:]))

def alias_subject(f,j,rs):
    # Alias is not automatically a workplace: require a named recruiting subject and same-page role/open evidence.
    for r in j['scope_refs']:
        s,i,e=rs[r];w=compact(j['workplace']);t=compact(e['text'])
        if not anchored_alias(f,j['workplace'],s['page_id']):continue
        if not re.match(r'^[◆■●・]*'+re.escape(w)+r'(?:では|は)、?',t) or not re.search(r'募集(?:を)?(?:行って|して)?(?:います|おります|します)',t) or MULTI.search(t) or not no_conflict(t):continue
        rr=[rs[q] for q in j['role_refs'] if rs[q][0]['source_id']==s['source_id']];st=[rs[q] for q in j['status_refs'] if rs[q][0]['source_id']==s['source_id']]
        if not (rr and st and any(abs(k-i)<=24 for _,k,_ in rr) and any(abs(k-i)<=24 and PRESENT.search(norm(x['text'])) for _,k,x in st)):continue
        for _,ri,revidence in rr:
            if not re.search(r'医師|医員|専門医|ドクター',re.sub(r'歯科医師|研修医師?|専攻医|医師事務|医師補助','',norm(revidence['text']))):continue
            for _,si,se in st:
                if not (ri<=si<=ri+8 and re.search(r'随時募集|募集中|募集(?:を)?(?:して|行って)?(?:います|おります)',norm(se['text']))):continue
                local=s['evidence'][ri:si+1]
                if contiguous(local) and all(no_conflict(x['text']) for x in local):
                    return [r,f'{s["source_id"]}:{revidence["id"]}',f'{s["source_id"]}:{se["id"]}']
    return []

def cross_page(f,j,rs,pages):
    # Explicit notice list + exact specialty/employment/location row on sibling detail page.
    sp=compact(j['specialty']);em=compact(j['employment']);w=j['workplace']
    if not sp or em not in {'常勤','非常勤'} or not w:return []
    for sr in j['status_refs']:
        s,i,e=rs[sr];m=NOTICE.fullmatch(norm(e['text']))
        if not m or m[1]!=em or not strong(f,s['page_id']):continue
        es=s['evidence']; tail=[]; ended=False
        for k in range(i+1,min(i+21,len(es))):
            if not contiguous(es[i:k+1]):break
            t=compact(es[k]['text'])
            if re.fullmatch(r'詳細は(?:リクルート|採用)(?:ページ|ぺージ)をご覧ください[。.]?',t):
                if tail and any(compact(x['text']).lstrip('・●■')==sp for x in tail):ended=True;break
                tail=[];break
            if not re.fullmatch(r'[・●■][^。|:]{1,30}',t):tail=[];break
            tail.append(es[k])
        else:tail=[]
        if not ended or not tail or not any(compact(x['text']).lstrip('・●■')==sp for x in tail):continue
        # Both notices and detail need same captured recruitment parent (or direct parent/child).
        for wr in j['scope_refs']:
            d,di,de=rs[wr];p=pages[s['page_id']];q=pages[d['page_id']]
            if s['page_id']==d['page_id'] or not literal_location(f,w,de['text'],d['page_id']):continue
            linked=(p.get('from_url')==q.get('from_url') and p.get('from_url') or p.get('from_url')==q['url'] or q.get('from_url')==p['url'])
            # Notice on index itself may be parent. Details must come from a physician recruitment link.
            if not linked or not re.search(r'医師.{0,10}(?:採用|募集|求人)',norm(q.get('link_label',''))):continue
            pre=d['evidence'][max(0,di-2):di+1]
            if len(pre)!=3 or not contiguous(pre):continue
            if compact(pre[0]['text'])!=sp+'('+em+')' or not re.fullmatch(r'診療科\s*[|:：]\s*'+re.escape(sp),norm(pre[1]['text'])):continue
            if any(CLOSURE_EXTRA.search(norm(x['text'])) for x in d['evidence'][max(0,di-2):di+4]):continue
            # Confirm both specialty and role citation on notice and detail, not a different specialty.
            rlist=[f'{s["source_id"]}:{x["id"]}' for x in tail if compact(x['text']).lstrip('・●■')==sp]
            hr=f'{d["source_id"]}:{pre[0]["id"]}'
            if not set(rlist)&set(j['role_refs']) or hr not in j['role_refs']+j['field_refs']:continue
            return [sr,*rlist,hr,f'{d["source_id"]}:{pre[1]["id"]}',wr]
    return []

def conditional(f,j,rs):
    if j['status']!='conditional_open' or j['scope_claim']!='contextual_target':return []
    st=[rs[r] for r in j['status_refs']]; stripped=[FUTURE.sub('',norm(e['text'])) for _,_,e in st]
    if not any(FUTURE.search(norm(e['text'])) for _,_,e in st) or any(CLOSE.search(t) or CLOSURE_EXTRA.search(t) for t in stripped):return []
    if not any(PRESENT.search(norm(e['text'])) for _,_,e in st):return []
    pages={s['page_id'] for s,_,_ in st}; roles={rs[r][0]['page_id'] for r in j['role_refs']}; scopes={rs[r][0]['page_id'] for r in j['scope_refs']}
    if len(pages)!=1 or not pages<=roles&scopes:return []
    if not any(contextual_path(f,s,set(j['identity_page_ids'])) for s,_,_ in st):return []
    # Do not infer actual capacity. Role status and future clause must be nearby in original order.
    if len({s['source_id'] for s,_,_ in st})!=1:return []
    es=st[0][0]['evidence'];ii=[i for _,i,_ in st];
    if max(ii)-min(ii)>12 or not contiguous(es[min(ii):max(ii)+1]):return []
    if any(CLOSE.search(FUTURE.sub('',norm(x['text']))) or CLOSURE_EXTRA.search(FUTURE.sub('',norm(x['text']))) for x in es[min(ii):max(ii)+1]):return []
    return j['status_refs']

def weak_identity(f,j,rs,pages):
    # Deliberately never accepted: title/name/municipality/path without independent address or phone.
    n=compact(f['facility']['name']);a=norm(f['facility'].get('address',''));municipality=re.search(r'(?:都|道|府|県)([^0-9]{2,15}?[市区町村])',a)
    if not municipality:return False
    city=municipality[1];pids={rs[r][0]['page_id'] for r in j['role_refs']} & {rs[r][0]['page_id'] for r in j['status_refs']} & {rs[r][0]['page_id'] for r in j['scope_refs']}
    for pid in pids:
        c=chain(f,pid)
        if c and c[0]['page_id'] in j['identity_page_ids'] and c[-1]['page_id'] in j['identity_page_ids'] and all(any(n in compact(t) and city in norm(t) for t in p.get('identity_context',[])) for p in (c[0],c[-1])):return True
    return False

def improve(f,answer):
    base=verify_facility(f,answer);out=copy.deepcopy(base);_,pages,rs=index(f)
    for j in out['jobs']:
        j['v181_change']='unchanged';j['v181_added_refs']=[]
        if not out['complete'] or j.get('tier')!='review' or j.get('status') not in OPEN or j.get('conflict_refs'):continue
        blockers=set(j.get('issues',[]))-{'unsupported_specialty','unsupported_employment'}
        if not blockers:continue
        # References are already checked by v18. Never use unreviewed evidence or a guessed field.
        if any(r not in rs for k in ('role_refs','status_refs','scope_refs','field_refs') for r in j.get(k,[])):continue
        if any(stale_asof(rs[r][2]['text'],rs[r][0]['observation_date']) for r in j['status_refs']):continue
        proof=[];new=None;reason=None
        if blockers=={'explicit_name_unverified'} and j['scope_claim']=='explicit_target':
            proof=alias_subject(f,j,rs);new='explicit_target';reason='anchored_alias_named_subject'
        elif blockers=={'explicit_name_unverified','scope_different_page'} and j['scope_claim']=='explicit_target':
            proof=cross_page(f,j,rs,pages);new='explicit_target';reason='matched_notice_detail'
        elif blockers=={'possible_closure_in_status_evidence'}:
            proof=conditional(f,j,rs);new='contextual_target';reason='future_conditional_not_closed'
        elif blockers=={'identity_chain_unverified'} and j['scope_claim']=='contextual_target' and weak_identity(f,j,rs,pages):
            j['v181_change']='name_location_chain_review_only';continue
        if not proof:continue
        j['v18_tier']=j['tier'];j['v18_issues']=j['issues'];j['issues']=[i for i in j['issues'] if i not in blockers];j['tier']=new;j['v181_change']=reason;j['v181_added_refs']=proof
        for r in proof:j['evidence'][r]=rs[r][2]['text']
    return out

def replay(packetzip,answerzip):
    with zipfile.ZipFile(packetzip) as p, zipfile.ZipFile(answerzip) as a:
        ps=[loadz(p,n) for n in p.namelist() if re.search(r'(?:^|/)audit_\d+\.json$',n)];bydig={x['packet_digest']:x for x in ps};seen=set();old=[];new=[]
        if len(bydig)!=len(ps):raise ValueError('duplicate packet')
        for n in a.namelist():
            if not n.endswith('.json') or n.startswith('__MACOSX/'):continue
            x=loadz(a,n);key=x['packet_digest']
            if key in seen or key not in bydig:raise ValueError('answer mismatch')
            seen.add(key);packet=bydig[key];baseline=verify_packet(packet,x);old.extend(baseline);fmap={f['facility']['facility_id']:f for f in packet['facilities']}
            if {y['facility_id'] for y in x['results']}!=set(fmap):raise ValueError('missing facility')
            new.extend(improve(fmap[y['facility_id']],y) for y in x['results'])
        if seen!=set(bydig):raise ValueError('missing packets')
    if len({x['facility_id'] for x in new})!=len(new):raise ValueError('duplicate facilities')
    return old,new
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--packets',required=True);p.add_argument('--answers',required=True);p.add_argument('--out',required=True);a=p.parse_args();old,new=replay(a.packets,a.answers);Path(a.out).write_text(json.dumps(new,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'facilities':len(new),'changed_jobs':sum(j['v181_change']!='unchanged' for f in new for j in f['jobs'])},ensure_ascii=False))
