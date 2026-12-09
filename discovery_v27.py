"""Physician-first observed-link ranking for V2.7 experimental capture.
No HTTP, guessed URLs, access-control changes or job classification here.
"""
import re
import unicodedata
from urllib.parse import urlsplit, unquote

RECRUIT = re.compile(r'採用|求人|募集|リクルート|recruit|career|jobs?|employment|saiyo|kyujin|boshu', re.I)
PHYS = re.compile(r'(?<!歯科)医師|(?:眼科|内科|外科|精神科|小児科|皮膚科|産婦人科|麻酔科|放射線科|整形外科|救急科|耳鼻咽喉科|泌尿器科)医|常勤医|非常勤医|医員|医局|(?:^|[/_.\-\s])(?:doctors?|physicians?|ophthalmologists?|clinicians?|ishi)(?:$|[/_.\-\s])', re.I)
TRAIN = re.compile(r'研修医|専攻医|初期研修|後期研修|臨床研修|residen(?:t|cy)|internship|kenshui|senkoi', re.I)
OTHER = re.compile(r'歯科医師|看護師|看護職|看護部|看護助手|診療助手|医療事務|医師事務|視能訓練士|薬剤師|介護職|理学療法士|作業療法士|臨床検査技師|放射線技師|栄養士|clerical|clerk|nurs(?:e|ing)|pharmacist|assistant|technician|orthoptist|dentist', re.I)
NONJOB = re.compile(r'医師紹介|医師一覧|担当医表|診療担当|外来担当|診療案内|診療科紹介|スタッフ紹介|doctor[-_]?intro|doctor[-_]?profile|staff[-_]?profile|診療予約|患者様|患者さん|お見舞い|医療機関の方', re.I)
FORM = re.compile(r'応募フォーム|応募する|エントリーフォーム|問い合わせフォーム|お問い合わせフォーム|予約フォーム|問診フォーム|個人情報入力|ログイン|会員登録|(?:^|/)(?:apply|entry|form|contact|login|register|reservation)(?:/|\.|$)', re.I)
GATE = re.compile(r'^(?:法人|グループ|職員|スタッフ|中途|キャリア)?(?:採用情報|採用案内|採用サイト|求人情報|募集要項|職員募集|採用|求人|募集)(?:はこちら)?$',re.I)
GATE_PATH = re.compile(r'(?:^|/)(?:recruit(?:ment)?|career|jobs?|saiyo|kyujin|boshu)(?:/(?:index(?:\.[a-z0-9]+)?|list|guideline|requirements))?/?$',re.I)

def norm(s):
    return unicodedata.normalize('NFKC',unquote(str(s or ''))).strip()

def kind(url,label,parent):
    path=norm(urlsplit(url).path); lab=norm(label); par=norm(urlsplit(parent).path)
    if FORM.search(lab+' '+path) or NONJOB.search(lab+' '+path): return 'excluded'
    physician=bool(PHYS.search(OTHER.sub(' ',TRAIN.sub(' ',lab+' '+path))))
    if physician and (RECRUIT.search(lab+' '+path) or RECRUIT.search(par)):
        if (OTHER.search(lab) or TRAIN.search(lab)) and not PHYS.search(OTHER.sub(' ',TRAIN.sub(' ',lab))): return 'other'
        return 'physician'
    if OTHER.search(lab+' '+path) or TRAIN.search(lab+' '+path): return 'other'
    if GATE.fullmatch(lab) or GATE_PATH.search(path) or re.search(r'(?:法人|グループ).*(?:採用|求人|募集)',lab): return 'gateway'
    return 'legacy'

def rerank(page,base,master,legacy,*,clean,valid,approved,is_form,host):
    """Only add observed, same-host recruitment links. Never authorize external fetch."""
    out={}
    for item in legacy:
        u=item['url']; label=item.get('link_label','')
        if is_form(u,label): continue
        k=kind(u,label,base)
        if k=='excluded': continue
        score={'physician':100,'gateway':65,'other':1}.get(k,item['score'])
        out[u]={**item,'score':score}
    if host(base)!=host(master): return sorted(out.values(),key=lambda x:(-x['score'],x['url']))
    for href,label in page.links:
        u=clean(base,href); label=norm(label)
        if not u or u==base or not valid(u) or host(u)!=host(master) or not approved(u,master) or is_form(u,label): continue
        k=kind(u,label,base)
        if k not in ('physician','gateway'): continue
        item={'url':u,'from_url':base,'link_label':label[:200],'score':100 if k=='physician' else 65}
        if u not in out or item['score']>out[u]['score']: out[u]=item
    return sorted(out.values(),key=lambda x:(-x['score'],x['url']))

def capture_reason(o):
    """Separate capture availability from job absence."""
    r=o.get('result') or {}; reason=str(r.get('reason') or o.get('capture_status') or '')
    text=reason.lower(); status=r.get('status'); pages=o.get('pages') or []
    if status=='blocked' or re.search(r'denied|robots_disallow|http (401|403|429)|restriction|robots_slow|robots_fractional',text): return 'policy_blocked'
    if 'budget' in text or any('budget' in str(l.get('reason','')) for l in r.get('manual_leads',[])): return 'budget_limited'
    if 'master_changed' in text or 'attribution_uncertain' in text or r.get('official_status')=='missing_url': return 'identity_or_master_review'
    if not pages: return 'no_parsed_source'
    if any(l.get('reason')=='page_limit_manual_only' for l in r.get('manual_leads',[])): return 'page_limit'
    return 'observed_scope_only'
