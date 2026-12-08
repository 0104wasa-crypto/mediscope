"""Offline scope refinement, no network, no publication. Prior strict predictions preserved."""
import argparse, copy, hashlib, json, re, unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

OPEN={'open_wording','conditional_open'}
CLOSE=r'募集.{0,12}(?:終了|休止|停止|締切|締め切|していません|しておりません|行っておりません|ありません|なし)|受付終了|充足'
OPEN_TEXT=r'募集中|募集(?:を)?(?:行って)?(?:しています|しております|いたします|します)|随時募集|応募可能'
ROLE=r'医師|医員|ドクター|(?:内科|外科|皮膚科|形成外科|麻酔科|精神科|泌尿器科|小児科|眼科|産婦人科|耳鼻咽喉科|整形外科)(?:専門)?医'
EXCL=r'歯科医師|研修医|専攻医|医師事務|医師補助|医師の指示'
SCOPE_RISK=r'別施設|関連施設|法人内|グループ内|派遣先|配属先未定|勤務地未定|転勤先|他院勤務'
PATH_JOB=r'recruit|saiyo|boshu|jobs|career|profession|employment|rec[_-]|採用|求人|募集'
def norm(s):return unicodedata.normalize('NFKC',s or '')
def compact(s):return re.sub(r'\s+','',norm(s))
def names(b):
    n=norm(b['facility_name']); out={compact(n)}; parts=n.split()
    if len(parts)>1 and re.search('法人|大学|組合|機構',parts[0]):out.add(compact(parts[-1]))
    for pre in ('独立行政法人国立病院機構','独立行政法人地域医療機能推進機構'):
        if compact(n).startswith(pre):out.add(compact(n)[len(pre):])
    return sorted((x for x in out if len(x)>=4),key=len,reverse=True)
def addr(s):
    s=compact(s);s=re.sub(r'[‐‑‒–—―−ーｰ]','-',s);s=re.sub(r'(?<=\d)(?:丁目|番地|番)(?=\d)','-',s);s=re.sub(r'(?<=\d)号(?=\D|$)','',s)
    return re.sub(r'([0-9]+)階',r'\1F',s)
def host(url):return (urlsplit(url).hostname or '').lower().removeprefix('www.')
def refs(b,rs):
    ev=b['evidence']; out=[]
    for r in rs:
        i=r['index']
        if type(i) is not int or not 0<=i<len(ev) or ev[i]['text']!=r['quote']:raise ValueError('reference mismatch')
        out.append(i)
    return sorted(set(out))
def text(b,ids):return '\n'.join(b['evidence'][i]['text'] for i in ids)
def evidence(b,ids):return [b['evidence'][i]['id'] for i in sorted(set(ids))]
def contiguous(b,a,z):
    ev=b['evidence'][a:z+1]
    return b.get('source_order_verified') and all(type(e.get('source_index')) is int for e in ev) and all(y['source_index']==x['source_index']+1 for x,y in zip(ev,ev[1:])) and not any(e.get('unit_kind')=='heading' for e in ev[1:])
def phys(s):return bool(re.search(ROLE,re.sub(EXCL,'',norm(s))))
def opening(b,j,ri,si):
    s=norm(text(b,si)); role=text(b,ri)
    if j['status'] in OPEN:return j['status'],si
    if j['status']!='unknown' or 'open_wording_not_supported' not in j['issues'] or re.search(CLOSE,s) or re.search(r'20\d{2}[年./-]|令和\s*\d+年|応募期限|応募締切',s):return j['status'],si
    if phys(role) and re.search(r'募集をしております',s):return 'open_wording',si
    if phys(role) and re.search(r'医師を募集することにいたしました',s) and re.search(r'応募される方.{0,80}(?:履歴書|職務経歴書)',s):return 'open_wording',si
    return j['status'],si

def classify(b,j):
    ri=refs(b,j['role_evidence']);si=refs(b,j['status_evidence']);wi=refs(b,j['workplace_evidence']);refs(b,j['field_evidence'])
    state,si=opening(b,j,ri,si);nms=names(b);ev=b['evidence'];ctx=b.get('scope_context',{});identity=ctx.get('identity',{});whole=identity.get('whole_page',{});body=identity.get('body',{})
    def result(t,ids):return {'tier':t,'status':state,'evidence_ids':evidence(b,ids),'verified_vacancy':False}
    if j['attribution']=='other_facility':return result('other_facility',wi)
    if state not in OPEN:return result('not_open',si)
    if j['attribution']=='target_candidate' and j['status'] in OPEN:return result('existing_strict',ri+si+wi)
    # Exact labeled workplace address (full building included); not a contact address.
    for i in wi:
        q=norm(ev[i]['text']);m=re.fullmatch(r'\s*(?:勤務地|勤務先|勤務場所|就業場所)\s*[|:：]\s*(.+)',q)
        if m and len(addr(b['facility_address']))>=10 and addr(m[1])==addr(b['facility_address']) and whole.get('name') and (whole.get('address') or body.get('address')):
            return result('direct_workplace_address',ri+si+[i])
    # A named recruiting subject may span adjacent units. Do not override a different explicit workplace.
    labeled=any(re.match(r'^\s*(?:勤務地|勤務先|勤務場所|就業場所)\s*[|:：]',norm(ev[i]['text'])) for i in wi)
    for i in ([] if labeled else sorted(set(ri+si+wi))):
        for z in range(i,min(i+3,len(ev))):
            if not contiguous(b,i,z):continue
            ids=list(range(i,z+1));s=compact(text(b,ids));m=next((re.match(r'^(?:このたび、)?'+re.escape(n)+r'(?:では|は|において)、?(.+)$',s) for n in nms if re.match(r'^(?:このたび、)?'+re.escape(n)+r'(?:では|は|において)',s)),None)
            if m and phys(m[1]) and re.search(OPEN_TEXT,m[1]) and not re.search(CLOSE+'|'+SCOPE_RISK+r'|(?:病院|クリニック|診療所|医院)|[。！？].+\S',m[1]) and set(ids)&set(si):return result('named_recruiter',ids+ri)
    # Group offers are not single-facility allocations. Exact name in an explicit hiring sentence.
    for i in sorted(set(wi+si)):
        s=compact(ev[i]['text'])
        m=re.search(r'クリニック[（(]([^()（）]+)[）)]で勤務できる(.+)',s)
        if m and any(n in re.split(r'[・、,]',m[1]) for n in nms) and phys(m[2]) and re.search(OPEN_TEXT,m[2]) and not re.search(CLOSE,m[2]):return result('explicit_group_option',ri+si+[i])
    # Named multi-site job header and workplace row both agree; no name-only group match.
    for i in wi:
        s=compact(ev[i]['text']);m=re.fullmatch(r'(.+?)(?:勤務)',s)
        if not m:continue
        listed=re.split(r'[、,・]',m[1]);matches=[n for n in nms if n in listed]
        if len(listed)<2 or not matches:continue
        for k in wi:
            row=compact(ev[k]['text'])
            if not (re.match(r'^勤務地[|:：]',row) and all(t in row for t in listed) and 0<k-i<=15):continue
            specialty=compact(j.get('specialty'));local=[h for h in range(i+1,k) if re.match(r'^募集科目[|:：]',compact(ev[h]['text'])) and specialty and specialty in compact(ev[h]['text'])]
            if local and any(i-12<=h<i for h in ri):return result('explicit_group_option',ri+si+[i,k]+local)
    # Department subject immediately followed by a current recruitment sentence. Not a generic footer.
    for i in ([] if labeled else wi):
        q=compact(ev[i]['text']);m=next((re.match(re.escape(n)+r'の([^、。]{2,16}科)(?:では|は)、',q) for n in nms if re.match(re.escape(n)+r'の([^、。]{2,16}科)(?:では|は)、',q)),None)
        if not m or compact(j.get('specialty'))!=m[1] or re.search(SCOPE_RISK,q):continue
        k=i+1
        if k in si and k<len(ev) and contiguous(b,i,k):
            s=compact(ev[k]['text'])
            if phys(s) and re.search(OPEN_TEXT,s) and not re.search(CLOSE+'|'+SCOPE_RISK,s) and ('当科' in s or m[1] in s):return result('named_department',ri+[i,k])
    # Page evidence is weaker than explicit job-local scope. Never promote to strict.
    same=host(b['master_website'])==host(b['url']) and ctx.get('root_provenance')=='master'
    rootpath=urlsplit(b['master_website']).path.rstrip('/')
    path=urlsplit(b['url']).path
    if same and (not rootpath or path.startswith(rootpath+'/') or path==rootpath) and re.search(PATH_JOB,path,re.I) and not wi and not j.get('workplace') and whole.get('name') and whole.get('address') and not re.search(SCOPE_RISK,text(b,ri+si)):
        return result('page_identity_review',ri+si)
    return result('unresolved',ri+si+wi)

def run(packet,report):
    digest=hashlib.sha256(json.dumps(packet['bundles'],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if packet['packet_digest']!=digest or report['packet_digest']!=digest:raise ValueError('packet mismatch')
    bs={b['bundle_id']:b for b in packet['bundles']};rs=report['records']
    if len(bs)!=len(packet['bundles']) or len(rs)!=len(bs) or {r['bundle_id'] for r in rs}!=set(bs):raise ValueError('bundle mismatch')
    out=copy.deepcopy(report);counts=Counter();fac={}
    for r in out['records']:
        b=bs[r['bundle_id']]
        if r['facility_id']!=b['facility_id']:raise ValueError('facility mismatch')
        for j in r.get('section',{}).get('jobs',[]):
            result=classify(b,j);j['v161_scope']=result;counts[result['tier']]+=1;fac.setdefault(b['facility_id'],set()).add(result['tier'])
    direct={'existing_strict','direct_workplace_address','named_recruiter','named_department'}
    for f in out['facilities']:
        tiers=fac.get(f['facility_id'],set());f['v161_tiers']=sorted(tiers)
        f['v161_direct_candidate']=bool(tiers&direct);f['v161_option_candidate']=bool(tiers&{'explicit_group_option'});f['v161_page_review']=bool(tiers&{'page_identity_review'})
    out['v161_counts']=dict(counts);out['v161_version']='1.6.1';out['published']=False;out['independent_accuracy_verified']=False
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--packet',required=True);p.add_argument('--report',required=True);p.add_argument('--out',required=True);a=p.parse_args();load=lambda f:json.loads(Path(f).read_text(encoding='utf-8-sig'));out=run(load(a.packet),load(a.report));Path(a.out).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(out['v161_counts'],ensure_ascii=False))
