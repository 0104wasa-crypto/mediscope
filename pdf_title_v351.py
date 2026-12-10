"""Offline review of a single-page, explicit physician title and matching role field.
No new network, inferred recruitment status, workplace confirmation or publication.
"""
import re, hashlib, json
from python_core_v33 import compact, SP, employment, TRAIN, OTHER, BACKGROUND, blocked_text, ACTIVE
TITLE=re.compile(r'^('+SP+r')(非常勤|常勤)医師(?:\(当直含む\))?募集要項(?:\(急募\))?$')
FIELD=re.compile(r'^募集職種[:：]('+SP+r')医師(?:\((非常勤|常勤)\))?$')
def extract(d):
    if len(d['pages'])!=1 or d.get('layout_verified') is not False or d.get('auto_publish') is not False:return []
    p=d['pages'][0];lines=p['lines'];texts=[compact(l) for l in lines];whole='\n'.join(texts)
    if TRAIN.search(whole) or OTHER.search(whole) or BACKGROUND.search(whole) or any(blocked_text(t) for t in texts) or len(employment(whole))!=1:return []
    titles=[(i,m) for i,t in enumerate(texts) if (m:=TITLE.fullmatch(t)) and not re.search(r'\S[ \t]{3,}\S',lines[i].strip())]
    fields=[(i,m) for i,t in enumerate(texts) if (m:=FIELD.fullmatch(t))]
    if len(titles)!=1 or len(fields)!=1:return []
    (i,m),(j,n)=titles[0],fields[0];sp,em=m.groups()
    if not i<j or sp!=n.group(1) or (n.group(2) and n.group(2)!=em):return []
    if any(r['specialty']==sp and r['employment']==em for r in d['candidates']):return []
    key=[d['facility_id'],d['url'],d['pdf_sha256'],p['page'],i,j,sp,em]
    return [dict(candidate_id=hashlib.sha256(json.dumps(key,ensure_ascii=False).encode()).hexdigest()[:24],facility_id=d['facility_id'],name=d['candidates'][0]['name'] if d['candidates'] else '',url=d['url'],checked_at=d['checked_at'],specialty=sp,employment=em,status='pdf_active_wording_review' if ACTIVE.search(texts[i]) else 'pdf_requirements_review',scope='workplace_review',source_link=d['source_link'],pdf_sha256=d['pdf_sha256'],page=p['page'],line_index=i,quote=lines[i],condition_evidence=[dict(line_index=k,quote=lines[k]) for k in (i,j)],verified_vacancy=False,auto_publish=False,development_only=True)]
