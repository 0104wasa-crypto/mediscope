"""Organization navigation preflight: one reviewed corporate root, a fresh exact
physician portal link, a fresh directory link, an exact facility card, and at
most one observed physician-job listing. No guessed URLs, form submission,
cross-portal traversal or publication. All output is review-only.
"""
import re,time
from urllib.parse import urlsplit
from python_core_v33 import compact,literal_specialty,blocked_text
from organization_leads_v35 import legal_match,valid_https
from pdf_evidence_v36 import names
MAX_REQUESTS=16
FORM=re.compile(r'/(?:apply|entry|form|login|register|reservation|contact|inquiry|consult)(?:/|\.|$)',re.I)
FILE=re.compile(r'\.(?:pdf|docx?|xlsx?|zip|png|jpe?g|mp4)$',re.I)
JOB_LABEL=re.compile(r'^(?:医師)?(?:現在)?(?:募集中の求人|求人を探す|求人情報|求人一覧|医師求人|医師募集|採用情報)(?:を見る|はこちら)?$')
TERMS_LABEL=re.compile(r'利用規約|サイトのご利用|サイト利用|サイトポリシー|著作権について|利用条件|terms of (?:use|service)|site policy',re.I)
ENGLISH_RESTRICTIONS=re.compile(r'(?:automated (?:access|requests|collection)|scraping|crawling|web crawlers?).{0,100}(?:prohibited|not (?:allowed|permitted)|forbidden)|(?:prohibit|forbid|must not).{0,100}(?:scraping|crawling|automated access)',re.I)
class DeferredReview(Exception):pass

def same_origin(u,root):
    try:
        a,b=urlsplit(u),urlsplit(root)
        return valid_https(u) and a.hostname==b.hostname and not FORM.search(a.path) and not FILE.search(a.path) and len(u)<=1800
    except (TypeError,ValueError):return False

def site_key(u):
    try:
        p=urlsplit(u)
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80,443) or p.query:return None
        return p.hostname.lower().removeprefix('www.'),p.path.rstrip('/') or '/'
    except (ValueError,TypeError):return None

def edges(page,base,clean):
    if len(page.links)>5000:raise DeferredReview('link_limit')
    out=[]
    for href,label in page.links:
        u=clean(base,href)
        if not u:continue
        label=compact(label)
        if len(label)>200:continue
        e=dict(url=u,from_url=base,link_label=label)
        if e not in out:out.append(e)
    return out

def unique_edge(es,predicate):
    rows=[e for e in es if predicate(e)]
    urls={e['url'] for e in rows}
    if len(urls)!=1:raise DeferredReview('missing_or_ambiguous_observed_link')
    return rows[0]

def label_match(label,f):
    s=compact(label)
    pref=compact(f['prefecture'])
    if s.endswith('('+pref+')'):s=s[:-(len(pref)+2)]
    return s in names(f)

def bounded_units(page,f):
    if page.fallback_mode!='none' or not page.structure_integrity or page.structure.truncated:raise DeferredReview('structure_incomplete')
    us=page.structure.units
    ix=[i for i,u in enumerate(us) if u['kind']=='heading' and label_match(u['text'],f)]
    if len(ix)!=1:raise DeferredReview('facility_heading_missing_or_ambiguous')
    i=ix[0];prefix=tuple(h['id'] for h in us[i].get('heading_path',[]))
    if not prefix:raise DeferredReview('facility_heading_boundary_missing')
    selected=[]
    for j in range(i,len(us)):
        u=us[j];hp=tuple(h['id'] for h in u.get('heading_path',[]))
        if hp[:len(prefix)]!=prefix:break
        selected.append(dict(unit_index=j,unit=u))
        if len(selected)>500:raise DeferredReview('facility_section_limit')
    return selected

def contact_support(block,f,phone_parser,address_key):
    text='\n'.join(x['unit']['text'] for x in block)
    phone=re.sub(r'\D','',f.get('phone') or '')
    addr=address_key(f.get('address',''))
    matched_phone=bool(len(phone) in (10,11) and phone in phone_parser(text))
    matched_address=bool(len(addr)>=10 and re.search(r'\d',addr) and re.search(re.escape(addr)+r'(?!\d)',address_key(text)))
    return {'phone':matched_phone,'address':matched_address}

def specialties_from_block(block):
    # Same heading boundary, one explicit 募集科目/募集診療科 field. Preserve
    # only literal known labels. Never infer employment from URL or page filter.
    values=[]
    for i,x in enumerate(block):
        u=x['unit'];t=compact(u['text'])
        if u['kind']=='table_row' and u.get('structure_integrity') and len(u.get('cells',[]))==2 and all(c.get('rowspan')==c.get('colspan')==1 and not c.get('link_only') for c in u['cells']) and compact(u['cells'][0]['text']) in ('募集科目','募集診療科'):
            values.append((compact(u['cells'][1]['text']),[x['unit_index']]))
        elif t in ('募集科目','募集診療科') and i+1<len(block):
            y=block[i+1];v=y['unit']
            if v['kind']=='text' and v.get('heading_path')==u.get('heading_path'):values.append((compact(v['text']),[x['unit_index'],y['unit_index']]))
    if len(values)!=1:return []
    val,indices=values[0]
    if len(val)>300 or any(blocked_text(compact(x['unit']['text'])) for x in block):return []
    parts=re.split(r'[、,・/]',val);sp=[literal_specialty(p) for p in parts]
    if not sp or None in sp or len(set(sp))!=len(sp):return []
    return [dict(specialty=s,employment='',evidence_unit_indices=indices,status='listed_specialty_review',verified_vacancy=False,auto_publish=False) for s in sp]

def preflight(api,f,registry,denied,deadline,locks,*,fetcher,clinic,live,phone_parser,address_key,clock=time.monotonic):
    """Registry grants permission to investigate only via this bounded pilot.
    The original fetcher remains the only network path; do not retry blocked roots.
    """
    report=dict(facility_id=f['facility_id'],organization_id=registry.get('organization_id'),status='manual_review',reason=None,stages=[],specialty_reviews=[],auto_publish=False,verified_vacancy=False,requests=0)
    keys=('organization_source','portal_root','membership_directory')
    if not all(valid_https(registry.get(k,'')) for k in keys) or not registry.get('source_link_label') or not registry.get('review_date') or not legal_match(f['name'],registry.get('legal_name_aliases',[])):
        report['reason']='registry_invalid';return report
    source,portal,directory=(registry[k] for k in keys)
    if not same_origin(directory,portal) or not same_origin(source,source) or not same_origin(portal,portal) or any(live.host(u) in denied for u in (f['website'],source,portal)):
        report['reason']='policy_or_registry_scope';return report
    instances=[]
    class Guarded(fetcher):
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw);instances.append(self)
        def raw(self,url):
            if not same_origin(url,self.root):raise live.Deferred('strict_organization_origin')
            if sum(x.requests for x in instances)>=MAX_REQUESTS or clock()>=deadline:raise live.Deferred('organization_request_budget')
            return super().raw(url)
    def get(g,url,terms_seen):
        if not same_origin(url,g.root) or live.host(url) in denied:raise DeferredReview('strict_organization_origin')
        final,page=g.page(url)
        if not same_origin(final,g.root):raise DeferredReview('unexpected_redirect')
        if clinic.RESTRICTIONS.search(page.all_text) or ENGLISH_RESTRICTIONS.search(page.all_text):g.stop_host(final,'possible_usage_restriction')
        if page.fallback_mode!='none' or not page.structure_integrity or page.structure.truncated:raise DeferredReview('structure_incomplete')
        es=edges(page,final,clinic.clean_link)
        terms={e['url'] for e in es if TERMS_LABEL.search(e['link_label']) and e['url']!=final}
        if len(terms|terms_seen)>2:raise DeferredReview('terms_scope_review')
        for t in sorted(terms-terms_seen):
            if not same_origin(t,g.root):raise DeferredReview('external_terms_manual')
            dest,policy=g.page(t)
            if not same_origin(dest,g.root):raise DeferredReview('terms_redirect')
            if clinic.RESTRICTIONS.search(policy.all_text) or ENGLISH_RESTRICTIONS.search(policy.all_text):g.stop_host(dest,'possible_usage_restriction')
            # A terms page that links a further unknown terms page is unresolved.
            more={e['url'] for e in edges(policy,dest,clinic.clean_link) if TERMS_LABEL.search(e['link_label']) and e['url'] not in (dest,t)}
            if more-(terms|terms_seen):raise DeferredReview('nested_terms_manual')
            terms_seen.add(t)
        return final,page,es
    def stage(name,final,edge=None,**extra):
        report['stages'].append(dict(stage=name,url=final,checked_at=live.now().isoformat(),observed_edge=edge,**extra))
    try:
        with locks.get(source):
            g=Guarded(api,denied,source,deadline);terms=set()
            u,p,es=get(g,source,terms)
            portal_edge=unique_edge(es,lambda e:e['url']==portal and e['link_label']==compact(registry['source_link_label']))
            stage('corporate_source',u,portal_edge,checked_terms=sorted(terms))
        with locks.get(portal):
            g=Guarded(api,denied,portal,deadline);terms=set()
            u,p,es=get(g,portal,terms)
            dir_edge=unique_edge(es,lambda e:e['url']==directory and re.search(r'職場紹介|職場検索|職場案内|施設一覧',e['link_label']))
            stage('physician_portal',u,dir_edge,checked_terms=sorted(terms))
            u,p,es=get(g,directory,terms)
            member=unique_edge(es,lambda e:same_origin(e['url'],portal) and label_match(e['link_label'],f))
            stage('membership_directory',u,member,checked_terms=sorted(terms))
            u,p,es=get(g,member['url'],terms)
            block=bounded_units(p,f)
            ident=contact_support(block,f,phone_parser,address_key)
            backlink=unique_edge(es,lambda e:site_key(e['url']) is not None and site_key(e['url'])==site_key(f['website']) and label_match(e['link_label'],f))
            if not (ident['phone'] or ident['address']):raise DeferredReview('facility_contact_mismatch')
            stage('facility_card',u,backlink,contact_evidence=ident,source_units=block,checked_terms=sorted(terms))
            report['status']='facility_mapping_review_supported'
            # Only one actual, read-only job navigation link from the confirmed facility card.
            jobs=[e for e in es if same_origin(e['url'],portal) and JOB_LABEL.fullmatch(e['link_label']) and e['url'] not in (portal,directory,u)]
            if len({e['url'] for e in jobs})!=1:
                report['reason']='job_list_missing_or_ambiguous';return report
            job=jobs[0];u,p,es=get(g,job['url'],terms)
            block=bounded_units(p,f)
            ident=contact_support(block,f,phone_parser,address_key)
            if not (ident['phone'] or ident['address']):raise DeferredReview('job_list_contact_mismatch')
            stage('target_job_list',u,job,contact_evidence=ident,source_units=block,checked_terms=sorted(terms))
            report['specialty_reviews']=specialties_from_block(block)
            report.update(status='scoped_job_list_review',reason='no_job_level_status_or_employment_promotion')
    except (DeferredReview,live.Deferred,PermissionError,OSError,ValueError,UnicodeError) as e:
        report['reason']=str(e)[:200];report['status']='blocked' if isinstance(e,PermissionError) else 'manual_review'
    finally:
        report['requests']=sum(g.requests for g in instances)
    return report
