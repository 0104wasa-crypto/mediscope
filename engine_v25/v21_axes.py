"""Independent evidence axes, not a new semantic oracle. Offline, no reference labels.
Never expand multi-valued fields into a Cartesian product, never merge observations.
"""
import re
from muse_audit_v18 import OPEN,ROLE,CLOSE,NON_EMPLOY,MULTI,stale_asof,compact,anchor_names,contextual_path
from muse_audit_v181 import index,CLOSURE_EXTRA,FUTURE
from v20_graph import proposals
TARGET={'explicit_target','contextual_target','explicit_option'}
STATUS_BLOCK={'invalid_job_evidence','role_status_different_pages','conflicting_evidence','possible_closure_in_status_evidence','possible_historical_status','possible_nonemployment','possible_excluded_role'}
SCOPE_BLOCK={'invalid_job_evidence','explicit_name_unverified','scope_different_page','possible_multi_site_scope','contextual_with_explicit_workplace','identity_chain_unverified','unsupported_workplace'}
EXCLUDED=re.compile(r'研修医師?|専攻医|歯科医師|医師事務(?:作業)?補助|医師補助')

def literal_option(value,text,field):
    # "常勤" is not independently supported by the substring in "非常勤".
    if field=='employment' and value.startswith('常勤'):
        return bool(re.search(r'(?<!非)'+re.escape(value),text))
    return value in text

def options(j,field,refs,reviewed):
    """Literal source support, not a validated specialty/employment mapping."""
    key=field+'_options';out=[];issues=[];seen=set()
    if key not in j:
        val=j.get(field,''); raw=[{'value':val,'refs':j.get('field_refs',[])+j.get('role_refs',[])}] if val else []
    else:raw=j[key]
    if not isinstance(raw,list):return [],['invalid_option_list']
    for x in raw:
        if not isinstance(x,dict):issues.append('invalid_option');continue
        val=x.get('value');rr=x.get('refs')
        if not isinstance(val,str) or not val.strip() or not isinstance(rr,list) or not rr or any(not isinstance(r,str) or r not in refs or refs[r][0]['source_id'] not in reviewed for r in rr):issues.append('invalid_option');continue
        support=[r for r in dict.fromkeys(rr) if literal_option(val,refs[r][2]['text'],field)]
        if not support:issues.append('unsupported_option');continue
        if val in seen:issues.append('duplicate_option');continue
        seen.add(val);out.append({'value':val,'refs':support,'evidence_urls':list(dict.fromkeys(refs[r][0]['url'] for r in support))})
    return out,issues

def classify(f,answer,verified,obs,round_id):
    sources,pages,refs=index(f);reviewed=set(answer['reviewed_source_ids']);complete=verified['complete'];out=[]
    if len(answer['jobs'])!=len(verified['jobs']):raise ValueError('job count mismatch')
    prop={}
    for p in proposals(f,verified,obs):prop.setdefault(p['job_index'],[]).append(p)
    for i,(raw,j) in enumerate(zip(answer['jobs'],verified['jobs']),1):
        issues=set(j['issues']);bad='invalid_job_evidence' in issues
        def cited(*fields):return list(dict.fromkeys(r for k in fields for r in j.get(k,[]))) if not bad else []
        def texts(rr):return [refs[r][2]['text'] for r in rr]
        def flagged(rr,key):return any(refs[r][0].get(key,False) for r in rr)
        rr=cited('role_refs');sr=cited('status_refs');sc=cited('scope_refs');claim=j.get('status','unknown');scope=j.get('scope_claim','unknown');tier=j['tier'];blocks=set(issues)&STATUS_BLOCK
        # A reference-ID check does not establish that the physician role is semantically correct.
        role_text='\n'.join(texts(rr));role_present=bool(ROLE.search(EXCLUDED.sub('',role_text)))
        if not role_present:blocks.add('physician_role_not_supported')
        if not complete:blocks.add('incomplete_review')
        if j.get('conflict_refs'):blocks.add('conflicting_evidence')
        if claim in OPEN:
            st='\n'.join(texts(sr));st=FUTURE.sub('',st) if claim=='conditional_open' else st
            if CLOSE.search(st) or CLOSURE_EXTRA.search(st):blocks.add('closure_warning')
            if NON_EMPLOY.search(role_text+'\n'+st):blocks.add('nonemployment_warning')
            if any(stale_asof(refs[r][2]['text'],refs[r][0]['observation_date']) for r in sr):blocks.add('historical_warning')
        # Legacy verified rescues remain auditable, but fallback text is not ordered evidence.
        fallback=any(refs[r][0].get('fallback_mode','none')!='none' or refs[r][0].get('source_order_verified') is False for r in rr+sr)
        if fallback:blocks.add('fallback_unordered')
        status_grade=('open_evidence_supported' if not blocks else 'open_claim_review') if claim in OPEN else ('non_open_claim' if claim!='unknown' and not bad else 'unknown')
        scope_issues=set(issues)&SCOPE_BLOCK
        if not complete:scope_issues.add('incomplete_review')
        if flagged(rr+sc,'scope_outside_master_path'):scope_issues.add('outside_master_path')
        if any(refs[r][0].get('fallback_mode','none')!='none' for r in rr+sc):scope_issues.add('fallback_scope')
        if scope in TARGET and claim in OPEN and tier in TARGET and not scope_issues:scope_grade='legacy_scope_supported'
        elif scope in TARGET and prop.get(i):scope_grade='observed_graph_review'
        elif scope in TARGET:scope_grade='target_claim_review'
        elif scope=='other_facility':scope_grade='other_facility_claim'
        else:scope_grade='unknown'
        # Do not silently reinterpret non-open scope. Preserve citations and raw claims independently.
        sp,si=options(raw,'specialty',refs,reviewed) if not bad else ([],['invalid_job_evidence'])
        em,ei=options(raw,'employment',refs,reviewed) if not bad else ([],['invalid_job_evidence'])
        relation=raw.get('option_relation','not_reported')
        if relation not in {'single','unknown','explicitly_all_combinations','not_reported'}:relation='unknown';si.append('invalid_relation')
        # Even "explicitly_all_combinations" is only a model claim without explicit pairing proof.
        # Preserve literal compound strings without inventing separate categories.
        single_pair=bool(len(sp)==len(em)==1 and relation=='single' and not si and not ei)
        # Only a same-evidence single pair qualifies for a filter candidate, never a proven pairing.
        single_pair=single_pair and bool(set(sp[0]['refs'])&set(em[0]['refs'])) if single_pair else False
        condition_grade='same_evidence_single_pair_candidate' if single_pair else 'relation_unverified' if sp or em else 'conditions_unstated_or_unverified'
        if len(sp)>1 or len(em)>1 or relation in {'unknown','explicitly_all_combinations'}:condition_grade='relation_unverified'
        display='review'
        if claim not in OPEN:display='non_open_or_unknown'
        elif scope=='other_facility':display='other_facility'
        elif status_grade=='open_evidence_supported' and scope_grade=='legacy_scope_supported' and tier in TARGET:display='legacy_supported_candidate'
        elif status_grade=='open_evidence_supported':display='open_evidence_scope_review'
        elif role_present and not bad:display='open_claim_review'
        out.append(dict(round_id=round_id,facility_id=f['facility']['facility_id'],record_id=f'{round_id}:{f["facility"]["facility_id"]}:j{i}',legacy_tier=tier,legacy_issues=sorted(issues),status_claim=claim,status_grade=status_grade,status_issues=sorted(blocks),scope_claim=scope,scope_grade=scope_grade,scope_issues=sorted(scope_issues),graph_proposals=prop.get(i,[]),specialty_options=sp,employment_options=em,option_relation_claim=relation,condition_grade=condition_grade,option_issues=si+ei,display=display,role_refs=rr,status_refs=sr,scope_refs=sc,conflict_refs=j.get('conflict_refs',[]),citations={r:{'url':refs[r][0]['url'],'observation_date':refs[r][0]['observation_date'],'text':refs[r][2]['text']} for r in cited('role_refs','status_refs','scope_refs','field_refs','conflict_refs')+list(dict.fromkeys(r for x in sp+em for r in x['refs']))},workplace_literal=j.get('workplace',''),verified_vacancy=False,unique_job_verified=False))
    return out
