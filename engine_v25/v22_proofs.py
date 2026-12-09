"""Conservative, offline evidence certificates; no automatic vacancy verification.
No facility-specific allowlist or reference labels. Same observation only.
"""
import re
from muse_audit_v18 import compact,OPEN,CLOSE,NON_EMPLOY,stale_asof,ROLE,anchor_names
from muse_audit_v181 import CLOSURE_EXTRA
from v20_graph import graph
from v21_axes import literal_option

# Explicit assignment risk is distinct from generic corporate benefits.
ASSIGN=re.compile(r'就業場所.{0,40}(?:すべての施設|全施設|変更|法人内)|(?:配属|勤務地|勤務先|就業場所).{0,40}(?:未定|複数|各院|別施設|他院|いずれか|全院|各施設)|当法人の各クリニック|他院勤務|転勤あり|派遣先|分院長')
FAC_CLOSE=re.compile(r'閉院(?:中|しました|しております|となりました)|廃院(?:しました|しております)|病院.{0,10}閉鎖')
ROLE_CLOSE=re.compile(r'(?:医師|医員|ドクター).{0,35}(?:募集.{0,12}(?:停止|終了|休止|していません|しておりません|行っておりません)|充足)')
OPEN_CLAUSE=re.compile(r'募集(?:して|行って|を行って)(?:います|おります)|募集中|募集いたします|募集を行います|随時募集')
OTHER=re.compile(r'研修医|専攻医|歯科医師|医師事務|看護師|准看護師|医療事務|薬剤師|患者募集|介護士|理学療法士')
EMP=re.compile(r'定期非常勤|非常勤|(?<!非)常勤|正社員|正職員|パート・アルバイト|パート|アルバイト')

def evidence_index(f,obs):
    raw={p['url']:p for p in obs['pages']};out={}
    for s in f['sources']:
        p=raw[s['url']]
        for e in s['evidence']:
            i=e['source_index'];u=p['units'][i] if isinstance(i,int) and 0<=i<len(p['units']) else None
            # Exact text and kind in the actual capture; no guessed offsets.
            if u and u['text']==e['text'] and u['kind']==e['unit_kind']:
                out[s['source_id']+':'+e['id']]=(s,e,p)
    return out

def risk_on_page(p):
    t=[compact(u['text']) for u in p['units']]
    return any(ASSIGN.search(x) or ROLE_CLOSE.search(x) or FAC_CLOSE.search(x) for x in t)

def same_review(j,old,path,idx):
    if old['round_id']!='v19' or old['facility_id']!=j['facility_id'] or old['status_claim']!=j['status_claim'] or old['scope_claim']!=j['scope_claim'] or old['conflict_refs'] or old['status_grade']!='open_evidence_supported':return False
    if not any(p['kind']=='connected_identity_review' and p['path']==path for p in old['graph_proposals']):return False
    for k in ('role_refs','status_refs','scope_refs'):
        common=set(j[k])&set(old[k])&set(idx)
        if not common:return False
        if not any(j['citations'][r]==old['citations'][r] for r in common):return False
    return True

def scope_certificate(j,older,f,obs,idx):
    if j['round_id']!='v20_repeat' or j['display']!='open_evidence_scope_review' or j['scope_claim']!='contextual_target' or j['status_grade']!='open_evidence_supported' or set(j['scope_issues'])!={'identity_chain_unverified'} or j['conflict_refs'] or f.get('official_status')!='verified_name_match':return None
    if any(FAC_CLOSE.search(compact(u['text'])) or ROLE_CLOSE.search(compact(u['text'])) for p in obs['pages'] for u in p['units']):return None
    paths,edges,anchors=graph(f,obs)
    for g in j['graph_proposals']:
        if g['kind']!='connected_identity_review':continue
        path=g['path'];pid=path[-1]
        if paths.get(pid)!=path or pid not in anchors or len(path)<2:continue
        if not any(same_review(j,o,path,idx) for o in older):continue
        pages={p['page_id']:p for p in f['page_index']}
        if not all(pages[x]['identity']['whole_page'].get('name') for x in path):continue
        if any((a,b) not in edges for a,b in zip(path,path[1:])):continue
        rr={r for r in j['role_refs'] if r in idx and idx[r][0]['page_id']==pid};sr={r for r in j['status_refs'] if r in idx and idx[r][0]['page_id']==pid};sc={r for r in j['scope_refs'] if r in idx and idx[r][0]['page_id']==pid}
        if not (rr and sr and sc):continue
        proof=rr|sr|sc
        p=idx[next(iter(proof))][2]
        if p.get('truncated') or p.get('fallback_mode','none')!='none' or p.get('scope_outside_master_path') or risk_on_page(p):continue
        if any(idx[r][0].get('source_order_verified') is False or idx[r][0].get('fallback_mode','none')!='none' for r in proof):continue
        if len({idx[r][0]['observation_date'] for r in proof})!=1:continue
        if not any(OPEN_CLAUSE.search(compact(idx[r][1]['text'])) and not stale_asof(idx[r][1]['text'],idx[r][0]['observation_date']) and not CLOSE.search(idx[r][1]['text']) and not CLOSURE_EXTRA.search(idx[r][1]['text']) for r in sr):continue
        if not any(ROLE.search(idx[r][1]['text']) and not OTHER.search(idx[r][1]['text']) for r in rr):continue
        return {'kind':'corroborated_contextual_scope','path':path,'anchor_page':pid,'anchor_identity':pages[pid]['identity']['whole_page'],'anchor_context':pages[pid]['identity_context'],'proof_refs':sorted(proof),'proof_quotes':{r:idx[r][1]['text'] for r in sorted(proof)},'url':p['url'],'same_capture_two_reviews':True,'verified_vacancy':False,'auto_publish':False}
    return None

def employment_values(text):
    return {m.group() for m in EMP.finditer(compact(text))}

def pair_certificate(j,idx):
    # Only a single explicit pair; never distribute one field over multiple options.
    if j['status_grade']!='open_evidence_supported' or j['conflict_refs'] or j['option_issues'] or len(j['specialty_options'])!=1 or len(j['employment_options'])!=1:return None
    sp,em=j['specialty_options'][0],j['employment_options'][0];sv=compact(sp['value']);ev=compact(em['value'])
    if not sv or ev not in {'常勤','非常勤','定期非常勤','正社員','正職員','パート','アルバイト','パート・アルバイト'} or OTHER.search(sv):return None
    def safe(r):
        if r not in idx:return False
        s,e,p=idx[r];t=compact(e['text'])
        return (not p.get('truncated') and not p.get('scope_outside_master_path') and p.get('fallback_mode','none')=='none' and s.get('source_order_verified') is not False and s.get('fallback_mode','none')=='none' and not OTHER.search(t) and not CLOSE.search(t) and not NON_EMPLOY.search(t) and not CLOSURE_EXTRA.search(t) and not stale_asof(t,s['observation_date']))
    for a in sorted(set(sp['refs'])&set(em['refs'])):
        if not safe(a):continue
        s,e,p=idx[a];t=compact(e['text'])
        if employment_values(t)!={ev} or not literal_option(em['value'],e['text'],'employment'):continue
        # Explicit physician-role phrase or one clearly labeled single-role record.
        direct=re.search(r'(?<![一-龯ぁ-んァ-ヶ])'+re.escape(sv)+r'(?:の|外来・勤務)?(?:医師|医)?(?:募集|募集中)?[（(]?'+re.escape(ev),t) or re.search(re.escape(ev)+r'(?:医師募集|医師|募集)[（(]?'+re.escape(sv)+r'(?=専門医|医師|医|[)）]|$)',t)
        labelled=('職種:医師' in t) and ('雇用形態:'+ev in t) and bool(re.search(r'募集科目:'+re.escape(sv)+r'(?=[(]|$)',t))
        if ROLE.search(t) and (direct or labelled):return {'kind':'explicit_single_phrase','specialty':sp['value'],'employment':em['value'],'refs':[a],'quotes':[e['text']],'url':s['url'],'unique_job_verified':False}
    # One continuous captured table-row run, one physician role, one employment
    # row, no conflicting role, no distinct employment values or inferred combinations.
    for a in sp['refs']:
        for b in em['refs']:
            if not safe(a) or not safe(b) or a==b:continue
            sa,ea,pa=idx[a];sb,eb,pb=idx[b]
            if sa['source_id']!=sb['source_id'] or pa['url']!=pb['url'] or sa['observation_date']!=sb['observation_date']:continue
            if ea['unit_kind']!='table_row' or eb['unit_kind']!='table_row':continue
            u=pa['units'];i,k=ea['source_index'],eb['source_index'];lo=min(i,k);hi=max(i,k)
            if hi-lo>8 or any(x['kind']!='table_row' for x in u[lo:hi+1]):continue
            while lo>0 and u[lo-1]['kind']=='table_row':lo-=1
            while hi+1<len(u) and u[hi+1]['kind']=='table_row':hi+=1
            block=u[lo:hi+1];labels=[compact(x['text']).split('|',1)[0] for x in block]
            roles=[x for x,l in zip(block,labels) if l in ('職種','募集職種','募集科目','診療科','募集診療科')];ems=[x for x,l in zip(block,labels) if l in ('雇用形態','勤務形態')]
            if len(roles)!=1 or len(ems)!=1 or '|' not in ea['text'] or '|' not in eb['text']:continue
            if roles[0]['text']!=ea['text'] or ems[0]['text']!=eb['text']:continue
            rv=compact(ea['text']).split('|',1)[1];mv=compact(eb['text']).split('|',1)[1]
            if rv not in {sv+'医師',sv+'医','医師('+sv+')',sv+'専門医'} or mv!=ev:continue
            # Block is locally ordered and exact; role/employment rows alone do not establish vacancy.
            return {'kind':'single_physician_table_pair','specialty':sp['value'],'employment':em['value'],'refs':[a,b],'quotes':[ea['text'],eb['text']],'url':sa['url'],'unique_job_verified':False}
    return None


def linked_scope_certificate(j,older,f,obs,idx,pair):
    """Corroborate an explicitly named facility's parent-to-posting link.
    Require its own current role/condition phrase, not a generic hiring index.
    A multi-site warning is not discarded; concrete assignment language vetoes.
    """
    if not pair or j['round_id']!='v20_repeat' or j['display']!='open_evidence_scope_review' or j['scope_claim']!='explicit_target' or j['status_grade']!='open_evidence_supported' or j['conflict_refs'] or f.get('official_status')!='verified_name_match':return None
    if not set(j['scope_issues']) or not set(j['scope_issues'])<={'scope_different_page','possible_multi_site_scope'}:return None
    if any(FAC_CLOSE.search(compact(u['text'])) or ROLE_CLOSE.search(compact(u['text'])) for p in obs['pages'] for u in p['units']):return None
    paths,edges,anchors=graph(f,obs);pages={p['page_id']:p for p in f['page_index']};names=anchor_names(f['facility'])
    for old in older:
        if old['round_id']!='v19' or old['facility_id']!=j['facility_id'] or old['scope_claim']!=j['scope_claim'] or old['status_claim']!=j['status_claim'] or old['conflict_refs']:continue
        if not all(any(r in idx and j['citations'][r]==old['citations'][r] for r in set(j[k])&set(old[k])) for k in ('role_refs','status_refs','scope_refs')):continue
        for g in old['graph_proposals']:
            if g['kind']!='linked_specialty_review':continue
            a,b=g['edge'];path=g['path']
            if paths.get(b)!=path or (a,b) not in edges or a not in anchors or b not in anchors or not all(pages[x]['identity']['whole_page'].get('name') for x in path):continue
            if not any(pair['specialty'] in label and re.search('募集|採用|求人',label) for label in edges[a,b]):continue
            if any(r not in idx or idx[r][0]['page_id']!=b for r in pair['refs']):continue
            # Explicit employer in the parent recruitment text, not the footer.
            parent=[r for r in j['scope_refs'] if r in idx and idx[r][0]['page_id']==a and any(n+'では' in compact(idx[r][1]['text']) or n+'にて' in compact(idx[r][1]['text']) for n in names)]
            parent_status=[r for r in j['status_refs'] if r in idx and idx[r][0]['page_id']==a and OPEN_CLAUSE.search(compact(idx[r][1]['text']))]
            local=[r for r in j['status_refs'] if r in idx and idx[r][0]['page_id']==b and re.search(re.escape(compact(pair['specialty']))+r'(?:の)?'+re.escape(compact(pair['employment']))+r'医師を募集(?:して|いたして)(?:います|おります)',compact(idx[r][1]['text']))]
            if not parent or not parent_status or not local:continue
            chosen=parent+parent_status+local+pair['refs'];raw=[idx[r][2] for r in chosen]
            if any(p.get('truncated') or p.get('fallback_mode','none')!='none' or p.get('scope_outside_master_path') or risk_on_page(p) for p in raw):continue
            if len({idx[r][0]['observation_date'] for r in chosen})!=1:continue
            if any(idx[r][0].get('source_order_verified') is False or idx[r][0].get('fallback_mode','none')!='none' for r in chosen):continue
            # The parent and child references are checked in original raw order.
            if not any(idx[x][0]['source_id']==idx[y][0]['source_id'] and 0<=idx[y][1]['source_index']-idx[x][1]['source_index']<=2 for x in parent for y in parent_status):continue
            if any(stale_asof(idx[r][1]['text'],idx[r][0]['observation_date']) or CLOSE.search(idx[r][1]['text']) or CLOSURE_EXTRA.search(idx[r][1]['text']) for r in parent_status+local):continue
            chosen=sorted(set(chosen));return {'kind':'corroborated_named_linked_posting','path':path,'anchor_page':b,'anchor_identity':pages[b]['identity']['whole_page'],'anchor_context':pages[b]['identity_context'],'proof_refs':chosen,'proof_quotes':{r:idx[r][1]['text'] for r in chosen},'url':pages[b]['url'],'same_capture_two_reviews':True,'verified_vacancy':False,'auto_publish':False}
    return None
