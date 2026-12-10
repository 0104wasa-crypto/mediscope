"""Offline physician recruitment review engine. Never certifies a live vacancy.
No Muse, reference labels, network, third-party packages or facility-specific rules.
"""
import re, json, zipfile, hashlib, unicodedata, argparse, collections, csv
from urllib.parse import urlsplit, unquote
from pathlib import Path

def norm(t):return re.sub(r'\s+', ' ',unicodedata.normalize('NFKC',str(t or '')).replace('\u200b','')).strip()
def compact(t):return norm(t).replace(' ','')
# Clinical vocabulary, not inferred from facility names or URL slugs.
SPECIALTIES='総合診療科 総合診療 総合内科 一般内科 循環器内科 消化器内科 呼吸器内科 糖尿病・内分泌内科 糖尿病内科 内分泌内科 腎臓内科 膠原病・リウマチ内科 膠原病内科 血液内科 腫瘍内科 肝臓内科 神経内科 脳神経内科 老年内科 感染症内科 心療内科 内科 消化器外科 心臓血管外科 心臓外科 血管外科 呼吸器外科 脳神経外科 脳外科 整形外科 形成外科 乳腺外科 小児外科 頭頸部外科 頭頸部腫瘍内科 外科 精神科 皮膚科 小児科 産婦人科 産科 婦人科 泌尿器科 耳鼻咽喉科 耳鼻科 眼科 麻酔科 救急診療科 救急科 救急医療 放射線科 放射線治療科 放射線診断科 病理診断科 病理科 リハビリテーション科 リハビリ科 人工透析 透析 緩和ケア 集中治療 ICU 健診 訪問診療 在宅診療'.split()
SP='(?:'+ '|'.join(map(re.escape,sorted(SPECIALTIES,key=len,reverse=True)))+')'
SP_LABEL=re.compile(r'^('+SP+r'(?:\([^()]{1,24}\))?)(?:医師|専門医|医)?$')
ROLE=re.compile(r'(?<!歯科)(?:医師|医員|専任医|常勤医|非常勤医|'+SP+r'(?:医師|専門医|医))')
SPEC_ROLE=re.compile(r'('+SP+r'(?:\([^()]{1,24}\))?)(?:医師|専門医|医)(?!師事務|事務|補助)')
EMP=re.compile(r'非常勤|常勤')
OTHER=re.compile(r'歯科医師|医師事務|医師補助|看護師|看護職|看護助手|看護補助|薬剤師|医療事務|受付スタッフ|理学療法士|作業療法士|言語聴覚士|臨床工学技士|臨床検査技師|放射線技師|介護職|栄養士')
TRAIN=re.compile(r'研修医|専攻医|修練医|レジデント|フェロー|初期研修|後期研修|臨床研修|研修プログラム')
BACKGROUND=re.compile(r'医師紹介|医師一覧|担当医表|スタッフ紹介|医師インタビュー|先輩.*の声|体験記|診療科紹介|外来担当|医師プロフィール|講演会|セミナー|イベント|(?:^|/)(?:interview|profile|blog|news)(?:/|$)',re.I)
RECRUIT=re.compile(r'採用|求人|募集|リクルート|recruit|career|saiyo|saiyou|kyujin|job',re.I)
ACTIVE=re.compile(r'募集中|募集(?:を)?(?:して|行って)(?:おります|います)|募集いたします|募集します|随時募集|応募受付中|応募(?:を)?(?:随時)?受け付け(?:ております|ています|中)|応募(?:を)?お待ちしております|ご応募(?:も)?歓迎しております|採用(?:は|を)?随時行っております|急募')
CLOSE=re.compile(r'募集(?:を|は)?(?:終了|停止|休止|締切|締め切|中止)|募集(?:は|を)?(?:ありません|していません|しておりません|行っていません|行っておりません|なし)|(?:現在|ただいま).{0,20}募集.{0,20}(?:ありません|おりません)|充足|採用予定なし|受付終了')
HIST=re.compile(r'(?:20\d{2}|令和\s*\d+|平成\s*\d+)[年/.-].{0,24}現在|募集終了|過去の募集|採用実績|採用しました|採用されました')
DEADLINE=re.compile(r'募集期間|応募期間|受付期間|応募期限|募集期限|締切|締め切')
FORM=re.compile(r'(?:^|/)(?:apply|entry|form|login|register|reservation|contact)(?:/|\.|$)|応募フォーム|応募する|入力フォーム',re.I)
ROLE_FIELD={'職種','募集職種','募集資格','募集科目','募集診療科','診療科','募集対象','資格条件'}
EMP_FIELD={'雇用形態','勤務形態','身分','職員区分','勤務区分'}
STATUS_FIELD={'募集状況','採用状況','募集内容','募集要項'}
EMP_LABEL=re.compile(r'^(非常勤|常勤)(?:医師|職員|\([^()]{1,30}\))?(?:募集|採用)?$')
PAIR=re.compile(r'('+SP+r'(?:\([^()]{1,24}\))?)(?:医師|専門医|医)?\((非常勤|常勤)(?:医師|職員|契約職員)?(?:[、,](?:若干名|[1-9]\d*名))?\)')
EMP_PREFIX=re.compile(r'(非常勤|常勤)(?:の)?('+SP+r')(?:医師|専門医|医)(?!師事務|事務|補助)')

def host(u):return (urlsplit(u).hostname or '').lower().removeprefix('www.')
def url_key(u):
 p=urlsplit(u);return (host(u),p.path.rstrip('/') or '/',p.query)
def employment(t):return set(EMP.findall(compact(t)))
def role(t):
 t=compact(t);return bool(ROLE.search(OTHER.sub('',TRAIN.sub('',t)))) and not re.search(r'医師(?:以外|ではない|事務|補助)',t)
def specialties(t):return sorted({m.group(1) for m in SPEC_ROLE.finditer(compact(t))})
def literal_specialty(t):
 m=SP_LABEL.fullmatch(compact(t));return m.group(1) if m else None

def eligible(p):
 return (p.get('fallback_mode')=='none' and p.get('truncated') is False and p.get('unit_count')==len(p.get('units',[])) and not FORM.search(unquote(urlsplit(p['url']).path)) and not BACKGROUND.search(unquote(urlsplit(p['url']).path)))
def path(u):return tuple(h['id'] for h in u.get('heading_path',[]))
def headtexts(u):return [compact(h['text']) for h in u.get('heading_path',[])]
def role_heading(u):
 hs=headtexts(u)
 for h in reversed(hs):
  if BACKGROUND.search(h) or TRAIN.search(h) or (OTHER.search(h) and not role(h)):return False
  if role(h):return True
 return False

CONDITIONAL=re.compile(r'随時(?:\((?:採用者|採用候補者)が決定し次第終了\)|\(募集人数に達した時点で終了\))?|(?:定員|募集人数)に達し(?:た時点|次第)で?終了|充足し次第終了|採用者が決定し次第終了')
PERIOD_FIELD=re.compile(r'^[○〇●・※]?(?:募集期間|応募期間|受付期間|応募期限|募集期限|応募締め切り|応募締切|締切)$')
OLD_UPDATE=re.compile(r'(?:lastupdate[:：]?|最終更新[:：]?|更新日[:：]?|掲載日[:：]?)(20\d{2})',re.I)
def blocked_text(t):
 # A conditional endpoint is not a completed closure.
 t=CONDITIONAL.sub('',t)
 return bool(CLOSE.search(t) or HIST.search(t) or (DEADLINE.search(t) and re.search(r'20\d{2}|令和\d+年|平成\d+年|\d{1,2}月\d{1,2}日',t)))
def deadline_conditional(u,nxt=None):
 if u.get('kind')=='table_row' and len(u.get('cells',[]))==2 and u.get('structure_integrity') and all(c.get('rowspan')==c.get('colspan')==1 and not c.get('link_only') for c in u['cells']):
  k,v=(compact(c['text']) for c in u['cells']);return bool(PERIOD_FIELD.fullmatch(k) and CONDITIONAL.fullmatch(v))
 if nxt and path(u)==path(nxt) and PERIOD_FIELD.fullmatch(compact(u['text'])):
  return bool(CONDITIONAL.fullmatch(compact(nxt['text']).split('試用期間')[0]) or re.match(r'随時\((?:採用者が決定し次第終了|募集人数に達した時点で終了)\)',compact(nxt['text'])))
 return False
def section_conflict(units,i):
 hp=path(units[i]);return any(path(u)==hp and blocked_text(compact(u['text'])) for u in units)
def scope(p):
 b=p.get('identity',{}).get('body',{});w=p.get('identity',{}).get('whole_page',{})
 if b.get('name') and (b.get('phone') or b.get('address')) and not p.get('scope_outside_master_path'):return 'body_identity_support'
 if w.get('name') and (w.get('phone') or w.get('address')) and not p.get('scope_outside_master_path'):return 'same_site_identity_review'
 return 'workplace_review'

def row(p,f,sp,em,kind,indices,status,conflict=False):
 indices=sorted(set(indices));u=p['units'];sc=scope(p)
 if p.get('scope_outside_master_path'):
  # The entire corporate page may mention a target in navigation. Use only
  # the exact named workplace in the bounded record or a physician heading.
  full=compact(f['name']);parts=norm(f['name']).split(); names={full}
  if len(parts)>1 and len(compact(parts[-1]))>=4:names.add(compact(parts[-1]))
  context=[compact(u[i]['text']) for i in indices]+[h for i in indices for h in headtexts(u[i]) if role(h)]
  if kind=='bounded_explicit_list_card' or any(n in t for n in names for t in context):sc='explicit_target_text_review'
  else:sc='workplace_review'
 if conflict:status='conflicting_or_dated_review'
 if not p.get('structure_integrity') and status=='active_wording':status='source_limited_review'
 grade='active_wording_review' if status=='active_wording' else 'requirements_review'
 if status=='active_wording' and sc=='body_identity_support':grade='active_body_identity_review'
 evidence=[{'unit_index':i,'text':u[i]['text'],'heading_path':u[i].get('heading_path',[])} for i in indices]
 key=[f['facility_id'],p['url'],p['checked_at'],sp,em,kind,indices]
 return {'candidate_id':hashlib.sha256(json.dumps(key,ensure_ascii=False).encode()).hexdigest()[:24],'facility_id':f['facility_id'],'name':f['name'],'url':p['url'],'checked_at':p['checked_at'],'specialty':sp,'employment':em,'kind':kind,'status':status,'scope':sc,'tier':grade,'evidence':evidence,'page_structure_integrity':bool(p.get('structure_integrity')),'verified_vacancy':False,'auto_publish':False}

def extract_page(f,p):
 if not eligible(p):return []
 units=p['units'];out=[];groups=collections.defaultdict(list)
 for i,u in enumerate(units):groups[path(u)].append((i,u))
 hiring=bool(p.get('recruitment_context') or p.get('recruitment_record_observed') or RECRUIT.search(urlsplit(p['url']).path))
 # Direct statement: role and status must be explicit, no generic heading alone.
 for i,u in enumerate(units):
  t=compact(u['text']);hs=headtexts(u)
  if not t or len(t)>4000 or BACKGROUND.search(t) or any(BACKGROUND.search(h) for h in hs):continue
  if TRAIN.search(t) or OTHER.search(t):continue
  if not role(t) or not (ACTIVE.search(t) or hiring) or re.search(r'ご参照|ご覧ください|募集ページへのリンク',t):continue
  status='active_wording' if ACTIVE.search(t) and not OTHER.search(t) else 'requirements_only'
  # Nonactive role mention must be an explicitly labelled job or physician heading.
  if status=='requirements_only' and not (RECRUIT.search(t) and not re.search(r'医師免許|医師資格|応募書類|採用時に|採用実績',t) and (u['kind']=='heading' or len(t)<120)):continue
  # A title alone is not positive unless explicitly "募集中" or "急募".
  if status=='active_wording' and not (u['kind'] in ('heading','text','table_row')):continue
  pairs=[]
  if not OTHER.search(t):
   for m in PAIR.finditer(t):
    if role(t) and (len(employment(t))==1 or role(m.group(0))):pairs.append((m.group(1),m.group(2)))
   for m in EMP_PREFIX.finditer(t):pairs.append((m.group(2),m.group(1)))
  specs=specialties(t);es=employment(t)
  # List inherited employment only for explicitly bounded homogeneous role sequences.
  for m in re.finditer(r'(非常勤|常勤)の?((?:'+SP+r'(?:医師|医))(?:[、,](?:'+SP+r'(?:医師|医)))+)(?=と(?:非常勤|常勤)|を募集|募集中)',t):
   for part in re.split('[、,]',m.group(2)):
    ss=specialties(part)
    if len(ss)==1:pairs.append((ss[0],m.group(1)))
  if pairs:
   for sp,em in sorted(set(pairs)):out.append(row(p,f,sp,em,'same_unit_pair',[i],status,section_conflict(units,i)))
  else:
   # Retain uncertain and partial fields instead of cross-joining alternatives.
   sp=specs[0] if len(specs)==1 else '';em=next(iter(es)) if len(es)==1 and not sp else ''
   out.append(row(p,f,sp,em,'physician_wording',[i],status,section_conflict(units,i)))
 # A direct intact statement can survive a malformed unrelated table,
 # but structural inference must stop for incomplete page structure.
 if not p.get('structure_integrity'):return out
 # Explicit current specialty list; never inherit employment from a page banner.
 for hp,g in groups.items():
  for i,u in g:
   h=headtexts(u);sp=literal_specialty(u['text'])
   if u['kind']!='text' or not sp or not any(re.fullmatch(r'(?:現在)?募集中の(?:診療科|募集科目)',x) for x in h) or any(TRAIN.search(x) or OTHER.search(x) or BACKGROUND.search(x) for x in h):continue
   hi=[j for j,v in enumerate(units[:i]) if v['kind']=='heading' and compact(v['text']) in h and re.fullmatch(r'(?:現在)?募集中の(?:診療科|募集科目)',compact(v['text'])) and path(v)==hp[:len(path(v))]]
   if hi:out.append(row(p,f,sp,'','explicit_active_specialty_list',[hi[-1],i],'active_wording',section_conflict(units,i)))
 # Explicit employment heading and homogeneous role list, not general banners.
 for hp,g in groups.items():
  hs=headtexts(g[0][1])
  if len(hs)<3 or hs[-1] not in ('対象職種','募集職種','募集診療科','募集科目') or hs[-2] not in ('募集対象','募集要項','募集職種','募集診療科'):continue
  m=re.fullmatch(r'(?:【[^】]{1,60}】|\[[^\]]{1,60}\])?(非常勤|常勤)医師(?:募集|採用)',hs[-3])
  if not m:continue
  if any(TRAIN.search(h) or CLOSE.search(h) or OTHER.search(h) for h in hs):continue
  parent=hp[:-2];anc=[i for i,u in enumerate(units) if path(u)==parent and u['kind']=='heading' and compact(u['text'])==hs[-3]]
  lst=[i for i,u in g if u['kind']=='heading' and compact(u['text'])==hs[-1]]
  items=[(i,u) for i,u in g if u['kind']!='heading']
  if len(anc)!=1 or len(lst)!=1 or not items or any(u['kind']!='text' or not re.fullmatch(r'(?:若手)?'+SP+r'(?:医師|医|専門医)',compact(u['text'])) for i,u in items):continue
  if len({compact(u['text']) for i,u in items})!=len(items):continue
  # The parent recruitment section must contain explicit active wording;
  # a title alone remains requirements-only. Do not inherit from other sections.
  active=[i for i,u in enumerate(units) if path(u)==parent and u['kind']=='text' and ACTIVE.search(compact(u['text'])) and not OTHER.search(compact(u['text'])) and not TRAIN.search(compact(u['text'])) and not blocked_text(compact(u['text']))]
  conflict=any(blocked_text(compact(u['text'])) for i,u in enumerate(units) if path(u) in (parent,hp))
  for i,u in items:out.append(row(p,f,compact(u['text']),m.group(1),'explicit_employment_heading_role_list',[anc[0],lst[0],i]+active[:2],'active_wording' if active else 'requirements_only',conflict))
 # A contiguous physician-specific section with a unique specialty and employment
 # field/heading can support a pair. Ignore unrelated sections and tables.
 for hp,g in groups.items():
  if not hp or not hiring:continue
  if any(OTHER.search(compact(u['text'])) and not role(compact(u['text'])) for i,u in g):continue
  if len({u.get('table_id') for i,u in g if u.get('table_id')})>1:continue
  first=g[0][1];hs=headtexts(first)
  if not role_heading(first) or any(FORM.search(h) or re.search(r'エントリー|見学申込|応募はこちら',h) for h in hs):continue
  if any(BACKGROUND.search(h) or TRAIN.search(h) for h in hs):continue
  anchors=[(i,u) for i,u in g if u['kind']=='heading' and role(u['text']) and not OTHER.search(u['text'])]
  if not anchors:
   anchors=[(i,u) for i,u in enumerate(units[:g[0][0]]) if u['kind']=='heading' and path(u)==hp[:len(path(u))] and role(u['text']) and not OTHER.search(u['text']) and not TRAIN.search(u['text'])]
  if not anchors:continue
  ai,au=anchors[-1];at=compact(au['text']);spvals=[(s,ai) for s in specialties(at)] if not re.search(r'病院|クリニック|医院|診療所|ファミリー',at) else [];ev=[(e,ai) for e in employment(at)];active=[];conflict=bool(OLD_UPDATE.search(at) and int(OLD_UPDATE.search(at).group(1))<int(p['checked_at'][:4]))
  for i,u in g:
   t=compact(u['text']);conflict|=blocked_text(t)
   if len(t)<1000 and ACTIVE.search(t) and not OTHER.search(t) and not TRAIN.search(t) and not re.search(r'ご参照|ご覧ください|採用実績|過去',t):active.append(i)
   if deadline_conditional(u,units[i+1] if i+1<len(units) else None):
    active.append(i)
    if u['kind']!='table_row':active.append(i+1)
   if u['kind']=='table_row' and u.get('structure_integrity') and len(u.get('cells',[]))==2 and all(c.get('rowspan')==c.get('colspan')==1 and not c.get('link_only') for c in u['cells']):
    k,v=map(lambda c:compact(c['text']),u['cells'])
    if k in ROLE_FIELD:
     s=literal_specialty(v)
     if s:spvals.append((s,i))
    if k in EMP_FIELD and EMP_LABEL.fullmatch(v):ev.append((next(iter(employment(v))),i))
   elif u['kind']=='text' and len(t)<60:
    m=PAIR.fullmatch(t)
    if m:spvals.append((m.group(1),i));ev.append((m.group(2),i))
  ss={s for s,i in spvals};ee={e for e,i in ev}
  # Require a field or concrete physician-job wording, never a bare physician profile.
  if not active and not (spvals or ev or RECRUIT.search(at)):continue
  sp=next(iter(ss)) if len(ss)==1 else '';em=next(iter(ee)) if len(ee)==1 else ''
  if not (sp or em or active):continue
  idx=[ai]+[i for s,i in spvals if s==sp]+[i for e,i in ev if e==em]+active[:3]
  out.append(row(p,f,sp,em,'bounded_physician_section',idx,'active_wording' if active else 'requirements_only',conflict))
 # Explicit list cards: role, workplace, exact status and two option labels.
 # Require a repeated identical boundary pattern, not an arbitrary adjacent pair.
 for hp,g in groups.items():
  if len(g)<10 or not hiring:continue
  cards=[]
  for j in range(len(g)-4):
   chunk=g[j:j+5];ix=[i for i,u in chunk];ts=[compact(u['text']) for i,u in chunk]
   if ix!=list(range(ix[0],ix[0]+5)) or any(u['kind']!='text' for i,u in chunk):continue
   title,work,status,career,emp=ts
   if not re.fullmatch(r'(?:既卒|新卒|中途)?[^()]{1,40}\((?:既卒|新卒|中途)[:：][^()]{1,80}\)',title):continue
   if not re.fullmatch(r'(?:募集中|募集終了|募集停止|募集休止)',status) or career not in ('既卒','新卒','中途') or emp not in ('正職員','パート','常勤','非常勤','契約職員'):continue
   if not work or work not in title:continue
   cards.append((ix,ts))
  if len(cards)<2:continue
  for ix,ts in cards:
   title,work,status,career,emp=ts
   if not role(title) or OTHER.search(title) or TRAIN.search(title) or status!='募集中':continue
   # Only the named facility, not another branch or generic corporate employer.
   name=compact(f['name']);workkey=compact(work)
   if len(workkey)<4 or not name.endswith(workkey):continue
   specs=specialties(title.split('(')[0]);es=employment(title)
   if emp in ('常勤','非常勤'):es.add(emp)
   out.append(row(p,f,specs[0] if len(specs)==1 else '',next(iter(es)) if len(es)==1 else '', 'bounded_explicit_list_card',ix,'active_wording'))
 return out

def load_capture(filename):
 with zipfile.ZipFile(filename) as z:
  names=[n for n in z.namelist() if n.endswith('observations.jsonl')]
  if len(names)!=1:raise ValueError('ambiguous observations')
  return [json.loads(x) for x in z.read(names[0]).splitlines()]
def predict(obs):
 allrows=[];fs=[]
 for o in obs:
  f=o['facility'];c=[]
  for p in o['pages']:c.extend(extract_page(f,p))
  # Deduplicate same page and fields, retaining strongest evidence and alternate records.
  best={};order={'active_body_identity_review':3,'active_wording_review':2,'requirements_review':1}
  for r in c:
   k=(url_key(r['url']),r['specialty'],r['employment'],r['status'])
   if k not in best or order[r['tier']]>order[best[k]['tier']]:best[k]=r
  c=list(best.values());allrows.extend(c)
  fs.append(dict(f,source_count=len(o['pages']),active_body_identity=any(r['tier']=='active_body_identity_review' for r in c),active_wording=any(r['status']=='active_wording' for r in c),active_scope_supported=any(r['status']=='active_wording' and r['scope']!='workplace_review' for r in c),review_inclusive=bool(c),candidate_count=len(c),capture_status=o['capture_status']))
 return fs,allrows

def main():
 a=argparse.ArgumentParser();a.add_argument('--capture',required=True);a.add_argument('--out',required=True);a=a.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=False);obs=load_capture(a.capture);fs,rs=predict(obs)
 for name,data in [('facilities',fs),('candidates',rs)]:
  (out/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
  if data:
   with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in data)
 (out/'summary.json').write_text(json.dumps({'facilities':len(fs),'pages':sum(len(o['pages']) for o in obs),'candidates':len(rs),'counts':{k:sum(r[k] for r in fs) for k in ('active_body_identity','active_scope_supported','active_wording','review_inclusive')},'core_pair_candidates':sum(bool(r['specialty'] and r['employment']) for r in rs),'input_sha256':hashlib.sha256(Path(a.capture).read_bytes()).hexdigest(),'published':False,'live_requests':0,'ai_calls':0},ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
