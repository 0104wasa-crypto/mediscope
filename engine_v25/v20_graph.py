"""Development evidence graph. No network, labels, or vacancy claims.
Repairs only structural path and address matching failures. Independent semantic
review is still needed for every proposed promotion. Never changes baseline.
"""
import re,unicodedata
from urllib.parse import urlsplit
from muse_audit_v18 import compact,host,OPEN,CLOSE,NON_EMPLOY,stale_asof,MULTI
from muse_audit_v181 import index,CLOSURE_EXTRA
from muse_audit_v183 import raw_page

# Normalize only numeric address components. Keep building/room suffixes, city,
# ward and street; never match a prefix of a longer street number.
KANJI=dict(zip('〇一二三四五六七八九',range(10)))
def kanji_number(m):
    s=m[1]
    if '十' in s:
        a,b=s.split('十');n=(KANJI.get(a,1) if a else 1)*10+(KANJI.get(b,0) if b else 0)
    else:n=int(''.join(str(KANJI[c]) for c in s))
    return str(n)+m[2]
def addr(s):
    s=compact(s);s=re.sub(r'([〇一二三四五六七八九十]+)(丁目|番地|番|号)',kanji_number,s)
    s=re.sub(r'[‐‑‒–—―−ーｰ]','-',s);s=re.sub(r'(?<=\d)(?:丁目|番地|番)(?=\d)','-',s);s=re.sub(r'(?<=\d)(?:丁目|番地|番|号)(?!\d)','',s)
    return s

def address_match(master,context):
    a=addr(master)
    if len(a)<10 or not re.search(r'\d',a):return False
    return any(re.search(re.escape(a)+r'(?![\d-])',addr(t)) for t in context)

def graph(f,obs):
    """Observed graph only; same capture and exact requested->observed redirects.
    No path inference, synthetic edges, or external-domain authorization."""
    if f['facility']!=obs['facility'] or obs['capture_status']!='observed':raise ValueError('capture mismatch')
    pages={p['page_id']:p for p in f['page_index']}; urlmap={p['url']:p['page_id'] for p in pages.values()}
    if len(urlmap)!=len(pages):raise ValueError('duplicate URL')
    h=host(f['facility']['website']);root_candidates=[];raw={};edges={}
    for pid,p in pages.items():
        q=raw_page(obs,p)
        if not q:raise ValueError('raw page provenance mismatch')
        if p.get('identity_context',[])!=q.get('identity_context',[]):raise ValueError('identity context mismatch')
        raw[pid]=q
        if p.get('root_provenance')=='master' and host(p['url'])==h and not p.get('from_url') and p.get('requested_url')==f['facility']['website']:
            root_candidates.append(pid)
    if len(root_candidates)!=1:return {},{},[]
    root=root_candidates[0];root_path=urlsplit(f['facility']['website']).path.rstrip('/')
    # Root path limits exclude unrelated branches, while permitting exact
    # observed redirects from / to /index.html; a host is not a workplace.
    def inside(p):
        path=urlsplit(p['url']).path.rstrip('/')
        return p.get('root_provenance')=='master' and host(p['url'])==h and (not root_path or path==root_path or path.startswith(root_path+'/'))
    for ppid,pp in pages.items():
        if not inside(pp):continue
        for cpid,cp in pages.items():
            if ppid==cpid or not inside(cp):continue
            links=[x for x in raw[ppid].get('observed_links',[]) if x.get('from_url')==pp['url'] and x.get('url')==cp.get('requested_url')]
            # A destination fetched elsewhere is not evidence of a redirect
            # from this link unless the requested URL is exactly the same.
            if links:edges[(ppid,cpid)]=[x.get('link_label','') for x in links]
    paths={root:[root]};queue=[root]
    while queue:
        a=queue.pop(0)
        for b in sorted(k[1] for k in edges if k[0]==a):
            if b not in paths:paths[b]=paths[a]+[b];queue.append(b)
    anchors=[]
    for pid in paths:
        p=pages[pid];ident=p.get('identity',{}).get('whole_page',{})
        if ident.get('name') and (ident.get('phone') or ident.get('address') or address_match(f['facility']['address'],p.get('identity_context',[]))):anchors.append(pid)
    return paths,edges,anchors

def proposals(f,verified,obs):
    """Propose evidence-graph repairs for second review, NOT verified candidates."""
    _,pages,refs=index(f);paths,edges,anchors=graph(f,obs);out=[]
    for idx,j in enumerate(verified.get('jobs',[]),1):
        if not verified.get('complete') or j.get('tier')!='review' or j.get('status') not in OPEN or j.get('conflict_refs'):continue
        if any(r not in refs for k in ('role_refs','status_refs','scope_refs','field_refs') for r in j.get(k,[])):continue
        role={refs[r][0]['page_id'] for r in j.get('role_refs',[])};status={refs[r][0]['page_id'] for r in j.get('status_refs',[])};scope={refs[r][0]['page_id'] for r in j.get('scope_refs',[])}
        issue=set(j['issues'])-{'unsupported_specialty','unsupported_employment'}
        if issue=={'identity_chain_unverified'} and j.get('scope_claim')=='contextual_target':
            common=role&status&scope&set(paths)
            # Need independent named address/phone evidence from a connected page;
            # all pages on the recruitment route must name the target.
            for p in sorted(common):
                if anchors and all(pages[k].get('identity',{}).get('whole_page',{}).get('name') for k in paths[p]):
                    out.append({'job_index':idx,'kind':'connected_identity_review','path':paths[p],'anchors':anchors});break
        elif issue=={'role_status_different_pages','scope_different_page'} and j.get('scope_claim')=='explicit_target':
            for a in sorted(status&scope&set(paths)):
                for b in sorted(role&set(paths)):
                    if (a,b) not in edges or a not in anchors or b not in anchors:continue
                    sp=j.get('specialty','');labels=edges[a,b]
                    if not sp or not any(sp in t and re.search('募集|採用|求人',t) for t in labels):continue
                    out.append({'job_index':idx,'kind':'linked_specialty_review','path':paths[b],'anchors':[a,b],'edge':[a,b],'link_labels':labels});break
                else:continue
                break
    return out
