"""Development-only table condition certificates; no inference of open status or workplace."""
import re, unicodedata, hashlib, json
from collections import defaultdict

def norm(s): return unicodedata.normalize('NFKC',s).strip()
ROLE={'職種','募集職種','募集科目','募集診療科'}
EMP={'雇用形態','勤務形態'}
ITEM=re.compile(r'(?P<specialty>[一-龯々ぁ-んァ-ヶー・]{0,24}(?:内科|外科|診療科|救急科|放射線科|精神科|眼科|皮膚科|小児科|麻酔科|婦人科|泌尿器科|耳鼻咽喉科|整形外科|病理診断科))医師(?:\([^()]{1,40}\))?')
EMPLOY=re.compile(r'(常勤|非常勤)(?:\((?:契約職員|正職員|正社員|パート|嘱託|契約社員)\))?')
EXCLUDE=re.compile(r'研修医|専攻医|修練医|歯科医師|医師事務|医師補助|募集終了|募集停止|募集休止|充足|締切|募集していません|募集しておりません|募集はありません')
PHYS_HEADING=re.compile(r'(?:常勤|非常勤)?医師(?:募集|採用|求人)?')
def certificates(page):
    if page.get('fallback_mode')!='none' or not page.get('structure_integrity') or page.get('truncated') or page.get('unit_count')!=len(page.get('units',[])) or not page.get('checked_at') or not page.get('url'):return []
    groups=defaultdict(list)
    for index,u in enumerate(page['units']):
        if u.get('table_id'):groups[u['table_id']].append((index,u))
    result=[]
    for tid,rows in groups.items():
        headings=rows[0][1].get('heading_path',[])
        names=[norm(h['text']) for h in headings]
        if not any(PHYS_HEADING.fullmatch(h) for h in names) or not any(re.search(r'採用|募集|求人',h) for h in names):continue
        if EXCLUDE.search(' '.join(names)):continue
        if any(u.get('kind')!='table_row' or not u.get('structure_integrity') or u.get('heading_path')!=headings or len(u.get('cells',[]))!=2 or any(c.get('rowspan')!=1 or c.get('colspan')!=1 for c in u['cells']) for _,u in rows):continue
        if [u['row_index'] for _,u in rows]!=list(range(1,len(rows)+1)):continue
        if any(EXCLUDE.search(norm(u['text'])) for _,u in rows):continue
        by_role=[(i,u) for i,u in rows if norm(u['cells'][0]['text']) in ROLE]
        by_emp=[(i,u) for i,u in rows if norm(u['cells'][0]['text']) in EMP]
        if len(by_role)!=1 or len(by_emp)!=1:continue
        ri,ru=by_role[0];ei,eu=by_emp[0]
        if ru['cells'][1].get('link_only') or eu['cells'][1].get('link_only'):continue
        role=norm(ru['cells'][1]['text']); emp=norm(eu['cells'][1]['text']); m=EMPLOY.fullmatch(emp)
        if not m or any(h.startswith(('常勤','非常勤')) and PHYS_HEADING.fullmatch(h) and not h.startswith(m.group(1)) for h in names):continue
        items=[x.strip() for x in re.split(r'\s+・|^・|[／/、\n]+',role) if x.strip()]
        matches=[ITEM.fullmatch(x) for x in items]
        if not matches or not all(matches) or len(set(items))!=len(items):continue
        digest=hashlib.sha256(json.dumps([page['url'],page['checked_at'],tid,rows],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        for item,match in zip(items,matches):
            result.append(dict(page_url=page['url'],checked_at=page['checked_at'],table_id=tid,table_digest=digest,role_unit_index=ri,employment_unit_index=ei,role_quote=ru['cells'][1]['text'],employment_quote=eu['cells'][1]['text'],role_literal=item,specialty_literal=match.group('specialty'),employment_literal=emp,employment_class=m.group(1),status='condition_only_review',workplace_verified=False,open_status_verified=False))
    return result
def observation_certificates(observations):
    return [dict(facility_id=o['facility']['facility_id'],name=o['facility']['name'],**c) for o in observations for p in o['pages'] for c in certificates(p)]
