"""Review explicit physician role and application instructions within one intact table.
Application instructions are not evidence that a vacancy remains open.
No network, facility-specific rules, or publication.
"""
import re, collections
from python_core_v33 import compact, eligible, path, PAIR, role, employment, TRAIN, OTHER, BACKGROUND, blocked_text, row
from core_bridge_v34 import INVITE
# Only clearly delimited qualifications and explicit group-application notes.
# The qualification may describe clinical experience, never other employment.
NOTE=re.compile(r'^(?:※グループでの応募も可能|(?:【応募資格】|\[応募資格\])[^\[\]【】]{1,160})$')

def role_pair(t):
    t=compact(t);m=PAIR.match(t)
    if not m or not role(m.group(0)) or OTHER.search(t) or TRAIN.search(t):return None
    suffix=t[m.end():]
    if suffix and not NOTE.fullmatch(suffix):return None
    if suffix and (employment(suffix) or blocked_text(suffix) or re.search(r'募集|勤務先|勤務地|別施設|他院|配属|医師以外',suffix)):return None
    return m.group(1),m.group(2)

def candidates(f,p):
    if not eligible(p) or not p.get('structure_integrity') or p.get('scope_outside_master_path') is not False:return []
    body=p.get('identity',{}).get('body',{})
    if not body.get('name') or not (body.get('phone') or body.get('address')):return []
    units=p['units'];groups=collections.defaultdict(list);out=[]
    # Exclude page-wide contradictions conservatively; no cross-table joins.
    if any(blocked_text(compact(u['text'])) for u in units):return []
    for i,u in enumerate(units):
        if u.get('table_id'):groups[u['table_id']].append((i,u))
    for g in groups.values():
        if [u.get('row_index') for i,u in g]!=list(range(1,len(g)+1)) or len({path(u) for i,u in g})!=1:continue
        if any(u['kind']!='table_row' or not u.get('structure_integrity') or len(u.get('cells',[]))!=2 or any(c.get('rowspan')!=1 or c.get('colspan')!=1 or c.get('link_only') for c in u['cells']) for _,u in g):continue
        fields=collections.defaultdict(list)
        for i,u in g:
            k,v=[compact(c['text']) for c in u['cells']];fields[k].append((i,v))
        rr=fields.get('募集職種',[]);aa=fields.get('応募方法',[])
        if len(rr)!=1 or len(aa)!=1:continue
        ri,rt=rr[0];ai,at=aa[0];pair=role_pair(rt)
        if not pair or not INVITE.search(at) or BACKGROUND.search(at):continue
        if any(TRAIN.search(compact(u['text'])) or OTHER.search(compact(u['text'])) for _,u in g):continue
        # Explicit workplace fields outside the target are not supporting evidence.
        if any(k in fields for k in ('勤務地','勤務先','勤務場所','就業場所')):continue
        # Do not treat selection location or contact address as actual workplace.
        r=row(p,f,*pair,'intact_table_application_review',[ri,ai],'requirements_only')
        r.update(application_instruction_review=True,scope='body_identity_support',actual_workplace_verified=False,development_only=True)
        out.append(r)
    return out
