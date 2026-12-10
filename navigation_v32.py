"""Generic, bounded route discovery. Classification is never vacancy/identity proof.
The opt-in development policy allows only a fresh, direct, HTTPS recruiting
subdomain of a verified master or the previously reviewed exact route registry.
Distinct domains not explicitly reviewed are manual leads only.
"""
import re,unicodedata
from urllib.parse import urlsplit,unquote
from external_policy_v31 import reviewed_route,select_root as reviewed_select
from discovery_v27 import RECRUIT,PHYS,TRAIN,OTHER,NONJOB,FORM
from clinic_discovery import clean_link,valid_link,NOT_HIRING
from hospital_live_review import approved,host
from pilot_v25 import is_form
from pilot_v182 import scope_path

ORG=re.compile(r'^[a-z0-9-]+\.(?:or\.jp|ac\.jp|co\.jp|jp|com|net|org)$')
SUB=r'(?:recruit|recruitment|career|careers|saiyo|saiyou|kyujin|jobs)'
LOW=re.compile(r'インタビュー|体験記|お知らせ|医師紹介|医師一覧|スタッフ紹介|診療案内|国内留学|(?:^|/)(?:interview|experience|profile|news|blog|studyinjapan)(?:/|$)',re.I)
FILE=re.compile(r'\.(?:pdf|xls[xm]?|doc[xm]?|pptx?|zip|jpg|jpeg|png|gif|svg|mp4)$',re.I)
HOSTED=re.compile(r'(?:^|\.)(?:indeed\.com|arwrk\.net|r4510\.jp|medicru\.net|eucalia\.jp|wixsite\.com|wordpress\.com|jimdo\.com|amebaownd\.com|peraichi\.com|google\.com|youtube\.com|iryou21\.jp|kango-roo\.com)$',re.I)
DOCTOR_SECTION=re.compile(r'(?:^|/)(?:doctor[s]?|physician[s]?|ishi)(?:/|[_.-]|$)',re.I)
SPECIALTY=re.compile(r'^(?:[一-龯々ぁ-んァ-ヶー・]{0,30}(?:内科|外科|診療科|救急科|眼科|精神科|皮膚科|小児科|麻酔科|婦人科|泌尿器科|耳鼻咽喉科|放射線科|整形外科|病理診断科|人工透析|緩和ケア|集中治療))(?:医師|専門医|医)?$')
EMP=re.compile(r'^(?:常勤|非常勤|定期非常勤)(?:医師|採用|募集)?$')
def norm(s):return unicodedata.normalize('NFKC',str(s or '')).strip()
def dns_host(u):
    try:
        p=urlsplit(u)
        if p.scheme not in ('https','http') or p.username or p.password or p.port not in (None,80,443):return ''
        h=(p.hostname or '').lower().removeprefix('www.')
        return h if re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+',h) else ''
    except (TypeError,ValueError):return ''
def rank_link(e,base=''):
    u=e.get('url','');label=norm(e.get('link_label'));path=unquote(urlsplit(u).path);txt=label+' '+path
    if FILE.search(path) or FORM.search(txt) or is_form(u,label) or NOT_HIRING.search(label):return 'file_form_or_nonjob',0
    # A mixed hiring gateway remains discoverable, rather than losing an entire
    # physician section because the menu also contains nursing or training.
    if (TRAIN.search(txt) or OTHER.search(txt)) and not PHYS.search(OTHER.sub(' ',TRAIN.sub(' ',txt))):return 'other_role_or_training',0
    if LOW.search(txt) or urlsplit(u).query:return 'background_or_pagination',5
    if PHYS.search(txt) and RECRUIT.search(txt):return 'physician_recruitment',100
    if RECRUIT.search(label) or RECRUIT.search(path):return 'recruitment_gateway',85
    if DOCTOR_SECTION.search(urlsplit(base).path) and DOCTOR_SECTION.search(path) and (SPECIALTY.fullmatch(label) or EMP.fullmatch(label)):return 'physician_section',90
    if PHYS.search(label) or DOCTOR_SECTION.search(path):return 'physician_context',65
    return 'other_context',10

def observed_links(page,base,root,legacy,external=False):
    # Use every actual DOM link with recruiting evidence, plus the previous
    # observed legacy list. No guessed slugs or third-party searches.
    out={}
    for e in legacy:
        if e.get('from_url')==base:out[(e['url'],e.get('link_label',''))]=dict(e)
    for href,label in page.links:
        u=clean_link(base,href);label=norm(label)[:200]
        if not u or u==base or not valid_link(u):continue
        e={'url':u,'from_url':base,'link_label':label,'score':10}
        k,score=rank_link(e,base)
        if not external and dns_host(u)==dns_host(root) and not scope_path(u,root) and not (RECRUIT.search(label) and RECRUIT.search(unquote(urlsplit(u).path))):continue
        if score>=65 or (dns_host(u)!=dns_host(root) and RECRUIT.search(label)):
            out.setdefault((u,label),e)
    ranked=[]
    for e in out.values():
        if not valid_link(e['url']):continue
        k,score=rank_link(e,base)
        if score==0:continue
        if external and not approved(e['url'],root):continue
        ranked.append(dict(e,score=score,rank_kind=k))
    return sorted(ranked,key=lambda e:(-e['score'],e['url'],e.get('link_label','')))[:200]

def traversal(edges,root):
    out={}
    for e in edges:
        if approved(e['url'],root) and e['score']>0 and not FILE.search(unquote(urlsplit(e['url']).path)) and not is_form(e['url'],e.get('link_label','')):
            out.setdefault(e['url'],e)
    return list(out.values())

def classify(f,p,e,base,denied):
    src=p.get('url','');dst=e.get('url','');a,b,m=dns_host(src),dns_host(dst),dns_host(f['website']);label=norm(e.get('link_label'))
    if not a or not b or a==b:return 'not_external'
    if p.get('root_provenance')!='master' or a!=m or e.get('from_url')!=src or e not in p.get('observed_links',[]):return 'non_master_or_unobserved'
    if a in denied or b in denied:return 'denied_host'
    path=unquote(urlsplit(dst).path);txt=label+' '+path
    if HOSTED.search(b):return 'third_party_or_hosted_manual'
    if rank_link(e,src)[1]==0 or LOW.search(txt) or TRAIN.search(txt) or OTHER.search(txt):return 'non_recruitment_or_other_role'
    if not RECRUIT.search(label):return 'unclear_recruitment_link'
    if base.get('official_status')!='verified_name_match' or base.get('status') in ('blocked','error','needs_official_url') or base.get('reason') in ('terms_not_checked','multiple_terms_manual_review','upstream_application_error'):return 'master_identity_or_terms_review'
    whole=p.get('identity',{}).get('whole_page',{})
    if p.get('fallback_mode')!='none' or p.get('structure_integrity') is not True or p.get('truncated') is not False or not p.get('checked_at') or not whole.get('name') or not (whole.get('phone') or whole.get('address')):return 'source_identity_review'
    target=urlsplit(dst)
    if target.scheme=='https' and target.port in (None,443) and not target.query and not HOSTED.search(m) and ORG.fullmatch(m) and re.fullmatch(SUB+r'\.'+re.escape(m),b):
        return 'same_org_recruit_subdomain_candidate'
    return 'distinct_domain_manual_review'

def candidates(f,pages,base,denied):
    rows=[]
    for p in pages:
        for e in p.get('observed_links',[]):
            if dns_host(e['url'])==dns_host(p['url']):continue
            rows.append(dict(facility_id=f['facility_id'],source_url=p['url'],destination_url=e['url'],label=e.get('link_label',''),checked_at=p.get('checked_at'),triage=classify(f,p,e,base,denied),authorized_for_fetch=False))
    return rows

def select_route(f,pages,base,denied,allow_generic=False):
    # Limit one external root per facility. Never chain to a new host.
    # Preserve exact earlier reviewed routes, but prefer a generic verified
    # subdomain route to validate independence from the registry.
    if allow_generic:
        eligible=[]
        for p in pages:
            for e in p.get('observed_links',[]):
                if classify(f,p,e,base,denied)=='same_org_recruit_subdomain_candidate':
                    eligible.append(e)
        if eligible:
            e=sorted(eligible,key=lambda e:(-e['score'],e['url'],e['from_url'],e.get('link_label','')))[0]
            return {k:e[k] for k in ('from_url','url','link_label')},'generic_subdomain_navigation_only'
    e=reviewed_select(f['facility_id'],pages,base,denied)
    return (e,'previous_exact_review_navigation_only') if e else (None,'no_authorized_route')

def can_navigate(f,root,edge,pages,base,denied,allow_generic):
    fresh,mode=select_route(f,pages,base,denied,allow_generic)
    return bool(fresh and fresh==edge and root==fresh['url'])
