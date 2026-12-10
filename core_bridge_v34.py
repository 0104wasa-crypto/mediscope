"""Development candidates only. Never change the frozen V3.3 predictions.
Explicit physician title/child recruitment statement and bounded application tables.
No live requests, no inferred job availability, no publication.
"""
import re,collections
from python_core_v33 import compact,eligible,path,SP,PAIR,ROLE,TRAIN,OTHER,BACKGROUND,blocked_text,ACTIVE,role,employment,row,scope
TITLE=re.compile(r'('+SP+r')(非常勤|常勤)医師(?:募集|採用)?$')
CHILD=re.compile(r'医師募集\(('+SP+r')\)$')
INVITE=re.compile(r'(?:面談|面接)(?:の)?(?:お)?申(?:し)?込(?:み)?(?:を)?(?:ください|下さい|お願いいたします)|ご応募ください|ご応募下さい|履歴書.{0,60}(?:お送りください|ご送付ください)')
BAD=re.compile(r'研修医|専攻医|歯科医師|見学のみ|募集終了|募集休止|応募受付終了|募集停止')

def candidates(f,p):
    if not eligible(p) or not p.get('structure_integrity'):return []
    us=p['units'];out=[]
    # Only a specific specialty+employment parent heading and matching explicit child job heading.
    for i,u in enumerate(us):
        if u['kind']!='heading':continue
        m=TITLE.fullmatch(compact(u['text']));hp=path(u)
        if not m or not hp:continue
        descendants=[]
        for j in range(i+1,len(us)):
            v=us[j];vp=path(v)
            if vp[:len(hp)]!=hp:break
            descendants.append((j,v))
        if not descendants or any(blocked_text(compact(v['text'])) for j,v in descendants):continue
        h=[(j,v) for j,v in descendants if v['kind']=='heading' and len(path(v))==len(hp)+1]
        if len(h)!=1:continue
        j,v=h[0];cm=CHILD.fullmatch(compact(v['text']))
        if not cm or cm.group(1)!=m.group(1):continue
        matches=[k for k,w in descendants if path(w)==path(v) and w['kind']=='text' and role(w['text']) and ACTIVE.search(compact(w['text'])) and not OTHER.search(compact(w['text'])) and not TRAIN.search(compact(w['text']))]
        if not matches:continue
        r=row(p,f,m.group(1),m.group(2),'explicit_parent_title_child_active',[i,j,matches[0]],'active_wording');r['development_only']=True;out.append(r)
    # A complete homogeneous job table with direct application instruction is useful for review,
    # but an undated application instruction does not establish that recruitment remains open.
    tables=collections.defaultdict(list)
    for i,u in enumerate(us):
        if u.get('table_id'):tables[u['table_id']].append((i,u))
    for table in tables.values():
        if [u.get('row_index') for i,u in table]!=list(range(1,len(table)+1)):continue
        if len({path(u) for i,u in table})!=1:continue
        if any(u['kind']!='table_row' or not u.get('structure_integrity') or len(u.get('cells',[]))!=2 or any(c.get('rowspan')!=1 or c.get('colspan')!=1 or c.get('link_only') for c in u['cells']) for i,u in table):continue
        fields=collections.defaultdict(list)
        for i,u in table:
            a,b=[compact(c['text']) for c in u['cells']];fields[a].append((i,b))
        roles=fields.get('募集職種',[]);apps=fields.get('応募方法',[])
        if len(roles)!=1 or len(apps)!=1:continue
        ri,rt=roles[0];ai,at=apps[0];m=PAIR.fullmatch(rt)
        if not m or not role(rt) or OTHER.search(rt) or TRAIN.search(rt) or not INVITE.search(at):continue
        if any(blocked_text(compact(u['text'])) or BAD.search(compact(u['text'])) for _,u in table):continue
        if any(path(u)==path(us[ri]) and blocked_text(compact(u['text'])) for u in us):continue
        r=row(p,f,m.group(1),m.group(2),'same_table_application_instruction',[ri,ai],'requirements_only');r['application_instruction_review']=True;r['development_only']=True;out.append(r)
    return out
