"""Offline recruitment-page discovery. All outputs are review leads, not vacancies.
Inputs: previously archived observations, hash-verified private SQLite inventory.
No network, guessed URLs, reference labels, or employer status confirmation.
"""
import argparse, collections, csv, gzip, hashlib, io, json, re, sqlite3, unicodedata, zipfile
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit, unquote

HIRING=re.compile(r'採用|求人|募集|職員公募|働きませんか|勤務希望|ご勤務希望|入職希望|recruit|career|employment|requirements|(?:^|[/_-])jobs?(?:[/_.-]|$)|saiyo[u]?|kyu[u]?jin|bosyu|boshu|(?:^|/)adopt(?:/|$)|(?:^|/)employ(?:/|$)',re.I)
PHYS=re.compile(r'医師(?!事務|紹介|一覧|免許|資格|数|の働き方)|健診医|医員|医局員|医者|常勤医(?!師事務|療)|非常勤医(?!師事務|療)|physician|(?:^|[/ _-])doctors?(?:[/_. -]|$)',re.I)
EMP=re.compile(r'非常勤|常勤')
SP=r'総合診療科|総合内科|消化器内科|循環器内科|呼吸器内科|糖尿病内科|腎臓内科|神経内科|脳神経内科|血液内科|内分泌内科|心療内科|内科|消化器外科|心臓血管外科|呼吸器外科|脳神経外科|整形外科|乳腺外科|外科|小児科|産婦人科|産科|婦人科|皮膚科|美容皮膚科|眼科|麻酔科|放射線科|精神科|リハビリテーション科|救急科|耳鼻咽喉科|泌尿器科|人工透析|透析|健診'
SPECIALTY=re.compile(SP)
PAIR=re.compile(r'^('+SP+r')(?:医師|専門医|医)?[（( ]*(非常勤|常勤)[）) ]*(?:【急募】|\[急募\]|\(急募\))?(?:\(PDF\)|PDF)?$',re.I)
OTHER=re.compile(r'歯科医師|医師事務|医局秘書|看護師|准看護|看護補助|助産師|看護助手|薬剤師|介護職|介護福祉|介護老人保健施設|訪問看護|看護部|リハビリスタッフ|リハ科|総務事務|薬剤科|清掃|送迎|医療秘書|ケアワーカー|医療事務|事務員|事務職|事務スタッフ|クラーク|管理栄養|理学療法士|作業療法士|言語聴覚士|社会福祉士|精神保健福祉士|臨床検査技師|臨床工学技士|救急救命士|放射線技師|運転手|送迎ドライバー|清掃職|研究助手|研修医|専攻医|レジデント|resident|intern|nurs(?:e|ing)|kanngo|yakuzai',re.I)
BACKGROUND=re.compile(r'医師紹介|医師一覧|院長紹介|院長挨拶|院長あいさつ|医師会|YouTube|医師(?:の)?ご紹介|新任.{0,12}医師|担当医|外来担当|診療時間|休診|医師の働き方|働き方改革|職員紹介|医師プロフィール|スタッフ紹介|福利厚生|教育体制|スタッフメッセージ|職場紹介|職場見学|実習・研修・見学|インターンシップ|患者(?:様|さん)?募集|治験|モニター|意見の募集|セミナー|見学会|研修会|ボランティア|インタビュー|(?:^|/)about/doctor(?:s)?(?:/|$)|doctor(?:s)?/(?:department|employment|gender|profile|interview)(?:/|$)',re.I)
ACTION=re.compile(r'(?:^|[/_-])(?:apply|entry|form|login|logout|register|reservation|reserve|contact|inquiry|cart|checkout|admin|wp-admin|wp-login|confirm|submit|send|input)(?:[/_.-]|$)|応募フォーム|応募する|エントリーフォーム|エントリーする|(?:^|/)エントリー(?:/|$)|予約する|問診フォーム|個人情報入力',re.I)
ASSET=re.compile(r'\.(?:css|js|jpg|jpeg|png|gif|svg|webp|ico|woff2?|ttf|zip|mp[34]|xml|gz)$',re.I)
GENERIC_ENTRY=re.compile(r'^(?:採用(?:情報|案内|一覧|ページ)?|求人(?:情報|案内|一覧)?|職員募集|スタッフ募集|募集要項|募集内容|recruit(?:ment)?|careers?|jobs?)(?:[\s\W]*(?:こちら|を見る|はこちら|へ|一覧|詳細を見る|ページへ|recruit(?:ment)?|staff recruitment|careers?))*$',re.I)
THIRD_PARTY={'indeed.com','iryou21.jp','i-kaigo21.jp','m3.com','mynavi.jp','recruit.co.jp','job-medley.com','doda.jp'}
LEVELS={1:'要確認（中）',2:'要確認（高）',3:'医師採用関連原文あり'}

def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or ''))).strip()
def safe_url(u):
    try:
        p=urlsplit(u)
        return bool(p.scheme in ('http','https') and p.hostname and not p.username and not p.password and p.port in (None,80,443) and len(u)<=1800 and not re.search(r'[\x00-\x20\\]',u))
    except (ValueError,TypeError):return False

def url_key(u):
    p=urlsplit(u);return (p.scheme,(p.hostname or '').lower(),p.port or (443 if p.scheme=='https' else 80),re.sub(r'%[a-f0-9]{2}',lambda m:m.group().upper(),p.path or '/',flags=re.I).rstrip('/') or '/',p.query)
def eval_key(u):
    p=urlsplit(u);return ((p.hostname or '').lower().removeprefix('www.'),re.sub(r'%[a-f0-9]{2}',lambda m:m.group().upper(),p.path or '/',flags=re.I).rstrip('/') or '/',p.query)
def third_party(u):
    h=(urlsplit(u).hostname or '').lower();return any(h==x or h.endswith('.'+x) for x in THIRD_PARTY)
def same_host(a,b):return eval_key(a)[0]==eval_key(b)[0]
def location(u):return unquote(urlsplit(u).path)
def eligible(u,label=''):
    return safe_url(u) and not (ACTION.search(location(u)+' '+norm(label)) or ASSET.search(location(u)) or BACKGROUND.search(location(u)))
def physician(t):return bool(PHYS.search(re.sub(r'歯科医師|歯医者|医師事務(?:作業補助者)?|医局秘書','',t)))
def pair_hint(t):
    m=PAIR.fullmatch(norm(t));return (m.group(1),m.group(2)) if m else ('','')

def classify_link(u,label,source):
    """Explicit text or observed path; never infer that a vacancy exists."""
    l=norm(label);p=location(u);s=location(source) if safe_url(source) else ''
    if not eligible(u,l) or BACKGROUND.search(l) or re.search(r'^(?:履歴書|職務経歴書|健康診断書|健康診断証明書|応募用紙|応募申込書|誓約書|医員規則)(?:[（(].*?[）)])?$',l) or re.search(r'医員規則|(?:^|/)(?:resume|health-certificate|hospitalrules)(?:[-_./]|$)',p,re.I):return 0,''
    is_job=bool(HIRING.search(p+' '+l));is_context=bool(HIRING.search(s))
    # An explicit nonphysician role, training position, or profile is not a doctor lead.
    if OTHER.search(l) and not physician(l):return 0,''
    if OTHER.search(p) and not physician(p) and not physician(l):return 0,''
    if physician(l) and (HIRING.search(l) or is_job or (is_context and (pair_hint(l)[0] or re.fullmatch(r'(?:医師|医員|常勤医師|非常勤医師)(?:[（(](?:常勤|非常勤)[）)])?',l)))):return 2,'physician_recruitment_anchor'
    if is_job and physician(p) and not OTHER.search(p):return 2,'physician_recruitment_path'
    if (is_context or is_job) and pair_hint(l)[0]:return 2,'specialty_employment_anchor'
    if is_job and SPECIALTY.search(l) and re.search(r'勤務希望|ご勤務希望|医師|専門医',l):return 2,'clinical_employment_anchor'
    if is_job and (GENERIC_ENTRY.fullmatch(l) or HIRING.search(l) or not l or HIRING.search(p)):
        # Only entry-like recruitment pages or generic labels; not every detail in a jobs directory.
        if not HIRING.search(l) and re.search(r'/(?:\d+|[A-Za-z0-9_-]{5,})/?$',p) and not re.search(r'/(?:recruit(?:ment)?|careers?|jobs?|requirements|employ(?:ment)?|index\.html?)$',p,re.I) and not re.search(r'採用|求人|募集',p):return 0,''
        if re.search(r'募集人員|募集人数|応募書類|選考方法',l) or re.search(r'更新(?:しました|いたしました)',l) and not HIRING.search(p):return 0,''
        if re.search(r'/(?:page|tag|category|author)/\d|/(?:news|information)/\d{4}',p,re.I) and not HIRING.search(l):return 0,''
        if physician(p) and OTHER.search(p):return 0,''
        return 1,'general_recruitment_entry'
    return 0,''

def classify_text(u,text,kind='text',heading_context=''):
    t=norm(text);p=location(u)
    if not eligible(u) or (OTHER.search(p) and not physician(p)) or not t or len(t)>700 or BACKGROUND.search(t) or BACKGROUND.search(heading_context):return 0,''
    # No role joins between separate page sections. General hiring text isn't physician evidence.
    if physician(t) and (HIRING.search(t) or (HIRING.search(p+' '+heading_context) and (EMP.search(t) or kind=='heading' or re.match(r'募集職種\s*[|:：]',t)))):
        if not (OTHER.search(t) and not re.search(r'医師[・、,と及び]|医師.*スタッフ募集|募集職種\s*[|:：]\s*.*医師',t)):return 3,'physician_recruitment_text'
    if kind=='heading' and HIRING.search(t) and not OTHER.search(t) and not (OTHER.search(p) and not physician(p)) and (GENERIC_ENTRY.fullmatch(t) or re.search(r'採用情報|採用案内|募集職種一覧|職員採用',t)):return 1,'general_recruitment_heading'
    return 0,''

class TextHTML(HTMLParser):
    # Extract visible block text and headings, excluding navigation, scripts and form controls.
    SKIP={'script','style','template','noscript','header','footer','nav','aside','form','head'}
    BLOCK={'p','li','div','tr','dt','dd','section','article','h1','h2','h3','h4','h5','h6'}
    VOID={'meta','link','img','br','hr','input','area','base','col','embed','param','source','track','wbr'}
    def __init__(self,text):
        super().__init__(convert_charrefs=True);self.stack=[];self.units=[];self.parts=[];self.head='';self.feed(text);self.close();self.flush()
    def hidden(self):return any(h for _,h in self.stack)
    def flush(self):
        t=norm(' '.join(self.parts));self.parts=[]
        if not t or self.hidden() or len(self.units)>=12000:return
        k='heading' if any(re.fullmatch('h[1-6]',x) for x,h in self.stack) else 'text'
        self.units.append((k,t,self.head))
        if k=='heading':self.head=t
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in self.BLOCK or tag in self.SKIP:self.flush()
        if tag not in self.VOID:self.stack.append((tag,tag in self.SKIP or 'hidden' in a or a.get('aria-hidden')=='true' or bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',a.get('style') or '',re.I))))
    def handle_endtag(self,tag):
        if tag in self.BLOCK or tag in self.SKIP:self.flush()
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:del self.stack[i:];break
    def handle_data(self,data):
        if not self.hidden():self.parts.append(data)

def decode(b):
    char=re.search(br'<meta\b[^>]{0,1024}\bcharset\s*=\s*["\x27]?\s*([\w-]+)',b[:8192],re.I)
    enc=char.group(1).decode('ascii').lower() if char else 'utf-8-sig'
    allowed={'utf-8-sig','utf-8','utf8','shift_jis','shift-jis','sjis','cp932','windows-31j','euc-jp','euc_jp','iso-2022-jp'}
    if enc not in allowed:raise ValueError('unknown charset')
    return b.decode('cp932' if enc in ('shift_jis','shift-jis','sjis','windows-31j') else enc,errors='strict')
def verified_body(r):
    with gzip.GzipFile(fileobj=io.BytesIO(r['body_gzip'])) as fp:b=fp.read(4*1024*1024+1)
    if len(b)>4*1024*1024 or hashlib.sha256(b).hexdigest()!=r['sha256']:raise ValueError('snapshot integrity')
    return b

def build(obs,db=None,pdf_rows=(),org_rows=()):
    facilities={o['facility']['facility_id']:o['facility'] for o in obs}
    if len(facilities)!=len(obs):raise ValueError('duplicate facility')
    candidates={}; captured=collections.defaultdict(dict); stopped={}; issues=[]; source_proofs={}
    def capture(fid,u,kind,at):
        if safe_url(u):
            k=url_key(u);old=captured[fid].get(k)
            if old is None or at>old[1]:captured[fid][k]=(kind,at)
    def add(fid,u,level,reason,source,quote,at,origin,*,sp='',em=''):
        if not level or not eligible(u) or fid not in facilities or not safe_url(source):return
        if level>=2 and re.search(r'歯科大学|歯科クリニック|歯科医院|歯科病院',facilities[fid]['name']) and not re.search(r'(?<!歯科)医師(?!事務|紹介|一覧)|健診医|(?:'+SP+r')(?:医師|専門医)',norm(quote)) and not sp:
            level=1;reason='dental_context_role_uncertain'
        k=(fid,url_key(u));proof=dict(priority=level,reason=reason,source_url=source,quote=norm(quote)[:300],observed_at=at,source_kind=origin)
        if k not in candidates:candidates[k]=dict(facility_id=fid,review_url=u,level=level,proofs=[],specialty_hints=set(),employment_hints=set())
        row=candidates[k];row['level']=max(row['level'],level)
        if proof not in row['proofs']:row['proofs'].append(proof)
        if sp:row['specialty_hints'].add(sp)
        if em:row['employment_hints'].add(em)
    def edge(fid,u,label,source,at,origin):
        if not safe_url(u) or not safe_url(source):return
        level,reason=classify_link(u,label,source);sp,em=pair_hint(label)
        add(fid,u,level,reason,source,label,at,origin,sp=sp,em=em)
    for o in obs:
        f=o['facility'];fid=f['facility_id'];res=o.get('result',{})
        if o['capture_status']!='observed':stopped[fid]=res.get('reason') or o['capture_status']
        for p in o['pages']:
            u=p['url'];at=p['checked_at'];capture(fid,u,'html',at)
            for e in p.get('observed_links',[])+p.get('pdf_links',[]):
                if e.get('from_url')==u:edge(fid,e['url'],e.get('link_label',''),u,at,'archived_anchor')
            for v in p.get('units',[]):
                h=' '.join(x.get('text','') for x in v.get('heading_path',[]));t=v.get('text','')
                level,reason=classify_text(u,t,v.get('kind','text'),h)
                # A body heading of a home page may be a navigation card, not a dedicated job page.
                if level==3 and url_key(u)==url_key(f['website']):level=2;reason='physician_recruitment_home_text'
                add(fid,u,level,reason,u,t,at,'archived_body')
        for d in o.get('pdf_documents',[]):
            u=d['url'];at=d['checked_at'];capture(fid,u,'pdf',at)
            for x in d.get('candidates',[]):
                if x.get('verified_vacancy') is not False or x.get('auto_publish') is not False:raise ValueError('promotion drift')
                add(fid,u,3,'physician_pdf_text',u,x['quote'],at,'archived_pdf_text',sp=x['specialty'],em=x['employment'])
    if db is not None:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('database integrity')
        for fr in db.execute('SELECT * FROM facility ORDER BY id'):
            fid=fr['id'];meta=json.loads(fr['metadata'])
            if fid not in facilities or any(meta.get(k)!=v for k,v in facilities[fid].items()):raise ValueError('facility metadata drift')
            if fr['stop_reason']:stopped[fid]=fr['stop_reason']
        latest=db.execute('SELECT s.* FROM snapshot s JOIN (SELECT fid,url,max(checked_at) at FROM snapshot GROUP BY fid,url) m ON s.fid=m.fid AND s.url=m.url AND s.checked_at=m.at ORDER BY s.fid,s.url').fetchall()
        for r in latest:
            fid=r['fid'];u=r['url'];at=r['checked_at'];b=verified_body(r);source_proofs[(fid,u,at)]=r['sha256']
            kind='html' if r['content_type'] in ('text/html','application/xhtml+xml') else 'pdf' if r['content_type']=='application/pdf' else 'xml'
            capture(fid,u,kind,at)
            if kind!='html':continue
            try:
                for k,t,h in TextHTML(decode(b)).units:
                    lv,reason=classify_text(u,t,k,h)
                    if lv==3 and url_key(u)==url_key(facilities[fid]['website']):lv=2;reason='physician_recruitment_home_text'
                    add(fid,u,lv,reason,u,t,at,'inventory_body')
            except (ValueError,UnicodeError,RecursionError) as e:issues.append(dict(facility_id=fid,url=u,reason='html_decode_or_parse_review'))
        # An edge must point back to a real archived source snapshot, not a guessed URL.
        # Historical edges remain valid evidence of discovery at their observation time.
        actual={(r['fid'],r['url'],r['checked_at']) for r in db.execute('SELECT fid,url,checked_at FROM snapshot')}
        for e in db.execute("SELECT e.*,u.state FROM edge e JOIN url u ON u.fid=e.fid AND u.url=e.url ORDER BY e.fid,e.source,e.url,e.observed_at"):
            if (e['fid'],e['source'],e['observed_at']) not in actual:continue
            if e['state'] in ('interaction_review','non_document_review') or e['kind']=='sitemap':continue
            edge(e['fid'],e['url'],e['label'],e['source'],e['observed_at'],'inventory_anchor')
        for r in db.execute('SELECT * FROM structured'):
            if (r['fid'],r['url'],r['checked_at']) not in source_proofs:continue
            j=json.loads(r['record']);title=j.get('raw_object',{}).get('title','')
            if isinstance(title,str) and physician(norm(title)) and not OTHER.search(title):add(r['fid'],r['url'],2,'physician_jobposting_title',r['url'],title,r['checked_at'],'jsonld_title')
        for r in pdf_rows:
            fid=r['facility_id'];u=r['url'];at=r['checked_at']
            if source_proofs.get((fid,u,at))!=r['snapshot_sha256'] or r.get('verified_vacancy') is not False or r.get('auto_publish') is not False:raise ValueError('PDF proof drift')
            for e in r['evidence']:
                if physician(norm(e['quote'])):add(fid,u,3,'physician_pdf_text',u,e['quote'],at,'inventory_pdf_text',sp=r['specialty'],em=r['employment'])
    for r in org_rows:
        if r['facility_id'] in facilities and r.get('authorized_for_fetch') is False and r.get('verified_vacancy') is False:
            add(r['facility_id'],r['portal_root'],1,'organization_portal_mapping_unverified',r['organization_source'],r['source_link_label'],r['review_date'],'reviewed_organization_lead')
    rows=[];by=collections.defaultdict(list)
    for (fid,k),r in candidates.items():
        f=facilities[fid];u=r['review_url'];proofs=sorted(r['proofs'],key=lambda p:(p['priority'],p['observed_at'],p['reason'],p['source_url'],p['quote']),reverse=True)
        source_state=captured[fid].get(k); lv=r['level']
        # Body evidence stays distinct from link/path evidence even when a page was fetched.
        row=dict(f,review_url=u,classification=LEVELS[lv],priority=lv,source_acquisition='原文取得済み' if source_state else 'URL発見・原文未取得',source_scope='求人媒体リンク（公式情報とは区別）' if third_party(u) else '同一ホスト（施設帰属要確認）' if same_host(u,f['website']) else '外部・法人等（帰属要確認）',evidence_url=proofs[0]['source_url'],evidence_quote=proofs[0]['quote'],evidence_kind=proofs[0]['reason'],specialty_hint=' | '.join(sorted(r['specialty_hints'])),employment_hint=' | '.join(sorted(r['employment_hints'])),observed_at=proofs[0]['observed_at'],latest_discovery_at=max(p['observed_at'] for p in proofs),capture_stop_reason=stopped.get(fid,''),recruitment_status='要確認',verified_vacancy=False,auto_publish=False,proofs=proofs)
        rows.append(row)
        if not third_party(u):by[fid].append(row)
    rows.sort(key=lambda r:(-r['priority'],r['facility_id'],r['review_url']))
    fs=[]
    for fid,f in sorted(facilities.items()):
        rs=sorted(by[fid],key=lambda r:(-r['priority'],r['source_acquisition']!='原文取得済み',r['review_url']))
        p=rs[0]['priority'] if rs else 0
        entries=[r for r in rs if same_host(r['review_url'],f['website']) and HIRING.search(location(r['review_url'])) and not location(r['review_url']).lower().endswith('.pdf') and (r['priority']>=2 or r['evidence_kind'] in ('general_recruitment_entry','general_recruitment_heading'))]
        entries.sort(key=lambda r:(r['source_acquisition']!='原文取得済み',len(location(r['review_url'])),r['review_url']))
        fs.append(dict(f,classification=LEVELS[p] if p else ('調査不能・要確認' if fid in stopped else '確認範囲内で未発見'),priority=p,candidate_urls=len(rs),physician_related_urls=sum(r['priority']>=2 for r in rs),recruitment_entry_url=entries[0]['review_url'] if entries else (rs[0]['review_url'] if rs else ''),review_urls=' | '.join(r['review_url'] for r in rs[:5]),specialty_hint=' | '.join(sorted({v for r in rs for v in r['specialty_hint'].split(' | ') if v})),employment_hint=' | '.join(sorted({v for r in rs for v in r['employment_hint'].split(' | ') if v})),capture_stop_reason=stopped.get(fid,''),recruitment_status='要確認',absence_proven=False,verified_vacancy=False,auto_publish=False))
    return rows,fs,issues

def safe_cell(v):
    if isinstance(v,(list,dict)):v=json.dumps(v,ensure_ascii=False)
    return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v

def write_csv(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows({k:safe_cell(r.get(k,'')) for k in fields} for r in rows)

def main():
    p=argparse.ArgumentParser();p.add_argument('--capture',required=True);p.add_argument('--state');p.add_argument('--inventory-review');p.add_argument('--out',required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    with zipfile.ZipFile(a.capture) as z:
        obs=[json.loads(l) for l in z.read('observations.jsonl').splitlines()];org=json.loads(z.read('organization_review_leads.json')) if 'organization_review_leads.json' in z.namelist() else []
    pdf=[];db=None
    if a.state:
        db=sqlite3.connect(Path(a.state).resolve().as_uri()+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
    if a.inventory_review:
        with zipfile.ZipFile(a.inventory_review) as z:
            s=json.loads(z.read('v383_review/summary.json'))
            if not a.state or s['state_sha256']!=hashlib.sha256(Path(a.state).read_bytes()).hexdigest():raise ValueError('review checkpoint mismatch')
            pdf=json.loads(z.read('v383_review/pdf_condition_reviews.json'))
    try:rows,fs,issues=build(obs,db,pdf,org)
    finally:
        if db:db.close()
    fields=list(fs[0]);rf=list(rows[0]) if rows else ['facility_id','review_url','classification','priority','proofs']
    for name,rs in [('muse_facilities',[r for r in fs if r['priority']]),('muse_facilities_high',[r for r in fs if r['priority']>=2]),('all_facilities',fs),('muse_unresolved_facilities',[r for r in fs if not r['priority'] and r['capture_stop_reason']]),('review_stopped_all',[r for r in fs if r['capture_stop_reason']])]:write_csv(out/(name+'.csv'),rs,fields)
    write_csv(out/'muse_urls.csv',[r for r in rows if not third_party(r['review_url'])],rf)
    write_csv(out/'job_board_links_separate.csv',[r for r in rows if third_party(r['review_url'])],rf)
    (out/'url_evidence.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'issues.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding='utf-8')
    summary=dict(facilities=len(fs),candidate_facilities=sum(bool(r['priority']) for r in fs),high_facilities=sum(r['priority']>=2 for r in fs),url_candidates=sum(not third_party(r['review_url']) for r in rows),third_party_links=sum(third_party(r['review_url']) for r in rows),facility_classifications=dict(collections.Counter(r['classification'] for r in fs)),url_classifications=dict(collections.Counter(r['classification'] for r in rows if not third_party(r['review_url']))),stopped_facilities=sum(bool(r['capture_stop_reason']) for r in fs),live_requests=0,ai_calls=0,published=False)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
