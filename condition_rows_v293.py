"""Offline, condition-only evidence. No open-status/workplace promotion."""
import re,json,hashlib,unicodedata
from collections import defaultdict
from urllib.parse import urlsplit
from table_conditions_v292 import certificates as vertical

def n(s):return unicodedata.normalize('NFKC',s).strip()
ROLE=re.compile(r'(?:[一-龯々ぁ-んァ-ヶー・]{0,24}(?:内科|外科|診療科|救急科|放射線科|精神科|眼科|皮膚科|小児科|麻酔科|婦人科|泌尿器科|耳鼻咽喉科|整形外科|病理診断科|リハビリテーション科)|ICU|巡回健診担当医)')
STOP=re.compile(r'研修医|専攻医|修練医|歯科医師|医師事務|医師以外|募集(?:終了|停止|休止|なし)|募集はありません|募集していません|募集しておりません|充足|受付終了')
HEADER=('科目','募集人数','必要資格他','備考')
FIELD=re.compile(r'(資格条件|勤務内容|勤務時間|勤務日|給与|年俸)\s*:\s*(.+)')
BULLET=re.compile(r'・(?:(常勤|非常勤)|毎週[月火水木金土日]曜日\s*当直\((非常勤)\))')
def complete(p):
 return p.get('fallback_mode')=='none' and p.get('structure_integrity') is True and p.get('truncated') is False and p.get('unit_count')==len(p.get('units',[])) and p.get('checked_at') and p.get('url')
def record(p,kind,role,emp,indices,**fields):
 return dict(page_url=p['url'],checked_at=p['checked_at'],kind=kind,role_literal=role,employment_class=emp,source_units=[{'index':i,'text':p['units'][i]['text']} for i in indices],status='condition_only_review',workplace_verified=False,open_status_verified=False,auto_publish=False,**fields)
def horizontal(p):
 if not complete(p):return []
 tables=defaultdict(list)
 for i,u in enumerate(p['units']):
  if u.get('table_id'):tables[u['table_id']].append((i,u))
 out=[]
 for tid,rows in tables.items():
  h=rows[0][1].get('heading_path',[]);heads=[n(x['text']) for x in h];es=[x for x in heads if x in ('常勤医師','非常勤医師')]
  if len(es)!=1 or not any(re.fullmatch(r'募集要項\(医師\)|医師募集要項',x) for x in heads) or any(STOP.search(x) for x in heads):continue
  if any(u.get('kind')!='table_row' or not u.get('structure_integrity') or u.get('heading_path')!=h or len(u.get('cells',[]))!=4 or any(c.get('rowspan')!=1 or c.get('colspan')!=1 for c in u['cells']) for _,u in rows):continue
  if [u['row_index'] for _,u in rows]!=list(range(1,len(rows)+1)):continue
  hi,hu=rows[0];cs=hu['cells']
  if tuple(n(c['text']) for c in cs)!=HEADER or any(c.get('tag')!='th' for c in cs):continue
  ei=next((i for i,u in enumerate(p['units'][:hi]) if u.get('kind')=='heading' and n(u['text'])==es[0] and u.get('heading_path') and u['heading_path'][-1] in h),None)
  if ei is None:continue
  for i,u in rows[1:]:
   c=u['cells'];role=n(c[0]['text']); count=n(c[1]['text'])
   if not ROLE.fullmatch(role) or c[1].get('link_only') or not re.fullmatch(r'若干名|[1-9]\d*名|[1-9]\d*~[1-9]\d*名',count):continue
   if STOP.search(n(u['text'])):continue
   out.append(record(p,'specialty_table_row',c[0]['text'],es[0].removesuffix('医師'),[ei,hi,i],table_id=tid,row_index=u['row_index'],role_label_link_only=bool(c[0].get('link_only')),headcount_literal=c[1]['text'],qualification_literal=c[2]['text'],remarks_literal=c[3]['text']))
 return out

def blocks(p):
 if not complete(p):return []
 out=[];units=p['units']
 for i,u in enumerate(units):
  m=BULLET.fullmatch(n(u['text'])) if u.get('kind')=='text' else None
  if not m:continue
  hp=u.get('heading_path',[]);heads=[n(x['text']) for x in hp]
  if not heads or not re.fullmatch(r'募集要項\([一-龯々ぁ-んァ-ヶー]+医師\)',heads[-1]) or any(STOP.search(x) for x in heads):continue
  hi=next((j for j,v in enumerate(units[:i]) if v.get('kind')=='heading' and v.get('heading_path')==hp and n(v['text'])==heads[-1]),None)
  if hi is None:continue
  fields={};ix={};bad=False
  for j in range(i+1,len(units)):
   v=units[j];t=n(v['text'])
   if v.get('heading_path')!=hp or v.get('kind')!='text' or t.startswith('・'):break
   if STOP.search(t):bad=True;break
   f=FIELD.fullmatch(t)
   if f:
    k=f.group(1)
    if k in fields:bad=True;break
    fields[k]=f.group(2);ix[k]=j
  if bad or not ROLE.fullmatch(fields.get('資格条件','')) or not fields.get('勤務内容') or not fields.get('勤務時間'):continue
  out.append(record(p,'explicit_employment_block',fields['資格条件'],m.group(1) or m.group(2),[hi,i,*ix.values()],fields_literal=fields,employment_literal=u['text']))
 return out

def collect(obs):
 groups={}
 for o in obs:
  for p in o['pages']:
   old=[dict(x,kind='shared_employment_table',auto_publish=False) for x in vertical(p)]
   for r in old+horizontal(p)+blocks(p):
    r=dict(r,facility_id=o['facility']['facility_id'],name=o['facility']['name'])
    url=urlsplit(r['page_url']);signature={k:v for k,v in r.items() if k not in ('page_url','checked_at','table_digest')}
    key=(url.hostname,url.path,url.query,json.dumps(signature,sort_keys=True,ensure_ascii=False))
    if key not in groups:groups[key]=dict(r,observed_urls=[r['page_url']])
    elif r['page_url'] not in groups[key]['observed_urls']:groups[key]['observed_urls'].append(r['page_url'])
 return list(groups.values())
