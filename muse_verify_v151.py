"""Offline, conservative V1.5.1 verification overlay. No network or AI calls."""
import argparse, copy, hashlib, json, re, unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

OPEN={'open_wording','conditional_open'}
WORK=r'(?:勤務地|勤務先|勤務場所|就業場所|配属先|募集施設|配属予定先)'
JP_PHYS=r'(?:医師|ドクター|医員|診察医|読影医|産婦人科医|婦人科医|麻酔科医|内科医|外科医|小児科医|精神科医|皮膚科医|眼科医|耳鼻咽喉科医|整形外科医|放射線科医)'
EXCLUDE=r'歯科医師|研修医師?|初期研修|専攻医|医師事務|医師補助|ドクター補助|医師の指示|医師免許|physician assistants?|doctor(?:al|ate)|dental physicians?|dentists?|residents?|medical students?'
EN_PHYS=r'\b(?:physicians?|medical doctors?|doctors?|urologists?|internists?|anesthesiologists?|anaesthesiologists?|obstetrician[-– ]gynecologists?|OB/GYNs?)\b'
JP_OPEN=r'募集中|募集(?:を行って)?(?:しています|しております|いたします|します)|随時募集|随時受付|応募可能|応募をお待ち'
JP_CLOSE=r'募集.{0,12}(?:終了|休止|停止|締切|締め切|していません|しておりません|行っておりません|ありません|なし)|受付終了|充足|定員に達|採用予定なし'
EN_CLOSE=r'\b(?:not recruiting|no vacancies|no longer recruiting|applications? (?:are )?closed|positions? (?:are )?filled)\b'
DETAIL=r'給与|報酬|年俸|処遇|業務内容|勤務時間|勤務条件|応募資格|応募条件|募集人員|募集人数|応募方法|勤務曜日|労働時間|就業時間|雇用形態|employment type|job description|salary|working days'

def norm(s):return unicodedata.normalize('NFKC',s or '').strip()
def compact(s):return re.sub(r'[\s・()（）]','',norm(s))
def address(s):return re.sub(r'[-‐‑‒–—―−ーｰ]','-',re.sub(r'(?<=\d)(?:丁目|番地|番|号)(?=\d)','-',compact(s)))
def refs(raw,byid,key,required=False):
    ids=raw.get(key)
    if not isinstance(ids,list) or (required and not ids) or any(not isinstance(i,str) or i not in byid for i in ids) or len(set(ids))!=len(ids):raise ValueError(key)
    return [byid[i] for i in ids]
def joined(rs):return '\n'.join(x['quote'] for x in rs)
def target_names(s):
    n=compact(s); names={n};parts=norm(s).split()
    if len(parts)>1 and re.search(r'法人|大学|組合|機構',parts[0]):names.add(compact(parts[-1]))
    for prefix in ('独立行政法人国立病院機構','独立行政法人地域医療機能推進機構'):
        if n.startswith(prefix):names.add(n[len(prefix):])
    return {x for x in names if len(x)>=4}
def labeled_target(b,named,work):
    if not named or not work:return False
    names=target_names(b['facility_name']);a=address(b.get('facility_address',''))
    for q in work:
        s=q['quote'];m=re.match(r'^\s*'+WORK+r'\s*[|｜:：]\s*(.+)$',s)
        if not m:continue
        val=m.group(1);v=compact(val);n=compact(named)
        if named not in val or re.search(r'または|もしくは|いずれか|[、／/]\s*[^\d]|\bor\b|別施設|複数施設',val,re.I):continue
        for t in names:
            if n==t and v==t:return True
            # Do not accept a name prefix without the matching full master address.
            if v.startswith(t) and (n==t or n.startswith(t)) and len(a)>=10 and re.search(r'\d',a) and a in address(val):
                # Keep the boundary between the street number and a building/floor.
                name_match=re.match(r'\s*'.join(map(re.escape,t)),norm(val))
                if not name_match:continue
                rest=re.sub(r'^\s*〒?\d{3}-\d{4}\s*','',norm(val)[name_match.end():]).strip()
                rest=re.sub(r'[-‐‑‒–—―−ーｰ]','-',re.sub(r'(?<=\d)(?:丁目|番地|番|号)(?=\d)','-',rest))
                if re.match(r'\s*'.join(map(re.escape,a))+r'(?![\d-]|\s*-\s*\d)',rest):return True
    return False

def prior_asof(text,observed):
    # Explicit recruitment as-of only; no dates in biography, founding history, or unrelated rows.
    for line in re.split(r'\n|\s*\|\s*',norm(text)):
        if not re.search(r'募集|応募|採用',line):continue
        if re.search(r'看護師|医療事務|薬剤師|研修医|専攻医|歯科医師',line) and not re.search(JP_PHYS,re.sub(EXCLUDE,'',line,flags=re.I)):continue
        for m in re.finditer(r'(20\d{2}|令和\s*\d+)年\s*(?:(\d{1,2})月\s*(?:(\d{1,2})日)?)?\s*(?:現在|時点)',line):
            y=m[1];y=2018+int(re.search(r'\d+',y)[0]) if y.startswith('令和') else int(y)
            mo=int(m[2] or 12);d=int(m[3] or 1)
            try:when=date(y,mo,d)
            except ValueError:continue
            if m[3] and when<observed or m[2] and not m[3] and (y,mo)<(observed.year,observed.month) or not m[2] and y<observed.year:return True
    return False

def medical_role(role,st):
    clean=re.sub(EXCLUDE,'',norm(role),flags=re.I)
    if re.search(JP_PHYS,clean) or re.search(EN_PHYS,clean,re.I):return True
    # Clinical specialty board certification explicitly required for a job, not staff profiles.
    if re.search(r'(?:応募条件|応募資格|必須|募集対象)',role) and re.search(r'(?:放射線診断|内科|外科|麻酔科|精神科|小児科|消化器|循環器|腎臓|救急科|整形外科)専門医',role):return True
    # Doctor license referenced in the cited pay/qualification and actual clinical role in role quotes.
    return bool(re.search(r'外来|読影|病棟管理|診察',role) and re.search(r'(?:医師免許取得|医師免許を有|医師免許必須)',st) and re.search(r'給与|応募条件|応募資格',st))

def english_open(role,st,specialty):
    s=norm(st);r=norm(role)
    if re.search(EN_CLOSE,s,re.I):return False
    if not re.search(r'\b(?:recruiting|recruit|inviting applications|looking for)\b',s,re.I):return False
    # Same role evidence in the recruitment wording, not another specialty on the same page.
    for pat in (r'obstetrician[-– ]gynecologists?|OB/GYNs?',r'urologists?',r'internists?',r'ana?esthesiologists?'):
        if re.search(pat,r,re.I) and re.search(pat,s,re.I):return True
    if specialty and re.search(r'\[(?:Urgent|Ongoing)\]',s,re.I) and specialty.casefold() in s.casefold() and re.search(EN_PHYS,r,re.I):return True
    return bool(re.search(r'Director of Internal Medicine',r,re.I) and re.search(r'looking for a physician to serve as Director of Internal Medicine',s,re.I))

def recover(b,raw,byid):
    role=refs(raw,byid,'role_ids',True);st=refs(raw,byid,'status_ids',raw.get('status')!='unknown') or role
    fields=refs(raw,byid,'field_ids');work=refs(raw,byid,'workplace_ids')
    r,s=joined(role),joined(st)
    if not medical_role(r,s):return None
    status=raw.get('status');issues=[]
    if status not in {'open_wording','requirements_only','unknown','historical'}:return None
    if status=='open_wording' and (re.search(JP_CLOSE,norm(s)) or re.search(EN_CLOSE,s,re.I) or not (re.search(JP_OPEN,norm(s)) or english_open(r,s,raw.get('specialty')))):
        status='unknown';issues.append('open_wording_not_supported')
    if status=='requirements_only' and not re.search(DETAIL,s,re.I):status='unknown';issues.append('requirements_not_supported')
    if status=='historical' and not prior_asof(s,date.fromisoformat(b['observation_date'])):status='unknown';issues.append('historical_date_not_supported')
    if status=='open_wording' and prior_asof(s,date.fromisoformat(b['observation_date'])):status='historical'
    j={'role':'physician','role_evidence':role,'status':status,'status_evidence':st,'field_evidence':fields,'workplace_evidence':work,'attribution':'unknown','attribution_is_candidate':True,'issues':issues,'verified_vacancy':False}
    for k in ('specialty','employment','workplace'):
        v=raw.get(k) or None;support=work if k=='workplace' else fields+role
        if v is not None and (not isinstance(v,str) or len(v)>250 or not any(v in x['quote'] for x in support)):
            j['issues'].append('unsupported_'+k);v=None
        j[k]=v
    return j

def improve(packet,answers,baseline):
    digest=hashlib.sha256(json.dumps(packet['bundles'],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if any(x.get('packet_digest')!=digest for x in (packet,answers,baseline)):raise ValueError('packet mismatch')
    bundles={b['bundle_id']:b for b in packet['bundles']};raw={r['bundle_id']:r['answer'] for r in answers['results']};old={r['bundle_id']:r for r in baseline['records']}
    if len(bundles)!=len(packet['bundles']) or len(raw)!=len(answers['results']) or len(old)!=len(baseline['records']) or set(bundles)!=set(old) or not set(raw)<=set(bundles):raise ValueError('bundle mismatch')
    out=copy.deepcopy(baseline);changes=Counter()
    for rec in out['records']:
        bid=rec['bundle_id'];b=bundles[bid];sec=rec.get('section');ans=raw.get(bid)
        if not sec or not isinstance(ans,dict):continue
        byid={e['id']:{'index':i,'quote':e['text']} for i,e in enumerate(b['evidence'])}
        if len(byid)!=len(b['evidence']):raise ValueError('duplicate source IDs')
        # Baseline jobs are matched by exact role/status reference sets, not array position.
        existing=list(sec['jobs']);used=set();new=[]
        for j in existing:
            for k in ('role_evidence','status_evidence','field_evidence','workplace_evidence'):
                if any(type(e.get('index')) is not int or not 0<=e['index']<len(b['evidence']) or e['quote']!=b['evidence'][e['index']]['text'] for e in j[k]):raise ValueError('baseline evidence mismatch')
        for a in ans.get('jobs',[]):
            try:
                rr=refs(a,byid,'role_ids',True);ss=refs(a,byid,'status_ids',a.get('status')!='unknown') or rr
            except (ValueError,AttributeError):continue
            key=lambda rs:tuple(sorted(x['index'] for x in rs))
            match=next((i for i,j in enumerate(existing) if i not in used and key(j['role_evidence'])==key(rr) and key(j['status_evidence'])==key(ss)),None)
            if match is not None:j=existing[match];used.add(match)
            elif 'physician_evidence_missing' in sec['issues'] and not re.search(r'医師|ドクター|医員|診察医|読影医',re.sub(r'歯科医師|研修医師?|初期研修|専攻医|医師事務|医師補助|ドクター補助|医師の指示','',joined(rr))):
                try:j=recover(b,a,byid)
                except ValueError:j=None
                if j is None:continue
                sec['issues'].remove('physician_evidence_missing');changes['role_recovered']+=1
            else:continue
            st=joined(j['status_evidence']);obs=date.fromisoformat(b['observation_date'])
            if prior_asof(st,obs) and (a.get('status')=='historical' or j['status']=='open_wording'):
                if j['status']!='historical':changes['historical_date_recovered']+=1
                j['status']='historical';j['issues']=[x for x in j['issues'] if x!='historical_date_not_supported']
            if a.get('status')=='requirements_only' and j['status']=='unknown' and 'requirements_not_supported' in j['issues'] and re.search(DETAIL,st,re.I):
                j['status']='requirements_only';j['issues'].remove('requirements_not_supported');changes['requirements_recovered']+=1
            if j['attribution']=='unknown' and labeled_target(b,j.get('workplace'),j['workplace_evidence']):
                j['attribution']='target_candidate';changes['explicit_name_address_recovered']+=1
            new.append(j)
        new.extend(j for i,j in enumerate(existing) if i not in used);sec['jobs']=new
        if new:sec['kind']='jobs'
    for f in out['facilities']:
        rs=[r for r in out['records'] if r['facility_id']==f['facility_id']];jobs=[j for r in rs for j in r.get('section',{}).get('jobs',[])]
        n=sum(j['status'] in OPEN and j['attribution']=='target_candidate' for j in jobs)
        f['candidate_records']=n
        # Do not turn a previously unresolved facility into a negative simply due to this repair.
        if n:f['prediction']='target_open_candidate'
        elif any(j['status']=='unknown' or j['issues'] or (j['status'] in OPEN and j['attribution'] not in ('target_candidate','other_facility')) for j in jobs) or any(r.get('error') or r.get('section',{}).get('issues') or r.get('section',{}).get('kind')=='unknown' for r in rs):
            f['prediction']='unresolved';f['unresolved']=True
    out['summary']['predictions']=dict(Counter(f['prediction'] for f in out['facilities']))
    out['version']='1.5.1';out['changes']=dict(changes);out['independent_accuracy_verified']=False;out['published']=False
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--packet',required=True);p.add_argument('--answers',required=True);p.add_argument('--baseline',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    load=lambda f:json.loads(Path(f).read_text(encoding='utf-8-sig'))
    out=improve(load(a.packet),load(a.answers),load(a.baseline));Path(a.out).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'changes':out['changes'],'summary':out['summary']},ensure_ascii=False))
if __name__=='__main__':main()
