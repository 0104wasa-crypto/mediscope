"""Offline, two-stage V4.5 discovery evaluation. Never accesses websites.

Phase A: independent reference is frozen before candidate inspection.
Phase B: review unmatched candidate URLs; absence from a reference search is
NOT proof of a false positive. No vacancy status or automatic publication.
"""
import argparse,csv,collections,hashlib,io,json,re,zipfile
from pathlib import Path,PurePosixPath
from urllib.parse import urlsplit

POS={'page_found','doctor_recruitment_page_found'}
NEG={'no_page_in_checked_scope','no_doctor_page_in_checked_scope'}
TYPES={'doctor_page':'positive','official_pdf':'positive','general_entry':'entry','organization_entry':'entry','excluded':'negative','unknown':'unknown'}
TIERS={'doctor_body','doctor_navigation','general_review','manual_external'}
PREFS=('東京都','神奈川県','埼玉県','千葉県')

def need(x,msg):
    if not x:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def urlkey(u):
    p=urlsplit(u)
    need(p.scheme in ('http','https') and p.hostname and not p.username and not p.password,'invalid HTTP URL')
    port=p.port
    host=p.hostname.lower().removeprefix('www.')
    if port not in (None,80 if p.scheme=='http' else 443):host+=':'+str(port)
    return (host,re.sub(r'%[a-f0-9]{2}',lambda m:m.group().upper(),p.path or '/',flags=re.I).rstrip('/') or '/',p.query)
def getfile(root,name):
    p=Path(root)
    if p.is_dir():
        matches=[x for x in p.rglob(name) if x.is_file()]
        need(len(matches)==1,'expected one '+name)
        return matches[0].read_bytes()
    with zipfile.ZipFile(p) as z:
        matches=[n for n in z.namelist() if PurePosixPath(n).name==name and not n.endswith('/')]
        need(len(matches)==1,'expected one '+name)
        need(z.getinfo(matches[0]).file_size<=30_000_000,'input size limit')
        return z.read(matches[0])
def csvrows(b):
    r=csv.DictReader(io.StringIO(b.decode('utf-8-sig')))
    need(r.fieldnames and len(set(r.fieldnames))==len(r.fieldnames),'invalid CSV header')
    rs=list(r);need(all(None not in x and None not in x.values() for x in rs),'malformed CSV row')
    return rs
def byid(rows):
    d={r['facility_id']:r for r in rows}
    need(len(d)==len(rows) and all(d),'duplicate/empty facility IDs')
    return d
def save(out,name,rs,fields):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for r in rs:w.writerow({k:"'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for k,v in r.items()})
def rate(n,d):return round(n/d,6) if d else None
def dated(r):return bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T.*)?',r.get('reviewed_at','')))
def text(r,*keys):return next((r[k].strip() for k in keys if r.get(k,'').strip()),'')

def evaluate(cohort,predf,pred,refs,pages,adjudication=(),expected=200):
    cm=byid(cohort);pf=byid(predf);rf=byid(refs);ids=set(cm)
    need(len(ids)==expected and set(pf)==ids and set(rf)==ids,'cohort coverage mismatch')
    for fid,f in cm.items():
        need(all(pf[fid][k]==f[k] for k in ('name','website','address','prefecture','facility_type')),'prediction metadata drift')
        need(all(k not in rf[fid] or rf[fid][k]==f[k] for k in ('name','website','address','prefecture','facility_type')),'reference metadata drift')
        need(rf[fid]['reference_status'] in POS|NEG|{'unknown'} and dated(rf[fid]),'invalid reference status/date')
        need(text(rf[fid],'scope_notes'),'missing reference scope')
    truth={};labels={};rb=collections.defaultdict(set)
    for r in pages:
        fid=r['facility_id'];need(fid in ids and dated(r),'reference page ID/date')
        typ=text(r,'page_type','page_kind');need(typ in TYPES,'unsupported page type: '+typ)
        k=(fid,urlkey(r['reference_url']));label=TYPES[typ]
        need(k not in labels,'duplicate reference URL')
        labels[k]=label
        if label=='positive':
            need(text(r,'evidence_quote','role_quote') and text(r,'workplace_evidence','facility_scope_quote'),'missing doctor/facility proof')
            truth[k]=r;rb[fid].add(k)
        elif label=='negative':
            need(text(r,'evidence_quote','role_quote','notes'),'missing exclusion reason')
    for fid,r in rf.items():
        need(bool(rb[fid])==(r['reference_status'] in POS),'facility/page reference contradiction')
    candidates={}
    for r in pred:
        fid=r['facility_id'];need(fid in ids and r['review_tier'] in TIERS,'orphan/invalid candidate')
        need(r['verified_vacancy']=='False' and r['auto_publish']=='False','publication drift')
        need(r['scope'] in ('facility_site_review','external_manual'),'invalid scope')
        need((r['scope']=='external_manual')==(r['review_tier']=='manual_external'),'tier scope mismatch')
        k=(fid,urlkey(r['review_url']));need(k not in candidates,'duplicate candidate URL');candidates[k]=r
    outcomes={k:('relevant' if labels.get(k)=='positive' else 'irrelevant' if labels.get(k)=='negative' else 'unknown') for k in candidates}
    seen=set()
    for r in adjudication:
        k=(r['facility_id'],urlkey(r['review_url']));need(k in candidates and k not in seen,'adjudication candidate drift');seen.add(k)
        need(r['candidate_status'] in ('relevant','irrelevant','unknown') and dated(r) and text(r,'evidence_quote','notes'),'invalid candidate adjudication')
        if r['candidate_status']=='relevant':need(text(r,'evidence_quote') and text(r,'workplace_evidence'),'missing relevant candidate proof')
        if outcomes[k]!='unknown':need(outcomes[k]==r['candidate_status'],'adjudication contradicts frozen reference')
        else:outcomes[k]=r['candidate_status']
    def metrics(keys,subset):
        ks={k for k in keys if k[0] in subset};tr={k for k in truth if k[0] in subset}
        hit=ks&tr;positive={k[0] for k in tr};hitf={k[0] for k in hit}
        counts=collections.Counter(outcomes[k] for k in ks)
        t=counts['relevant'];f=counts['irrelevant'];u=counts['unknown']
        return dict(facilities=len(subset),reference_positive_facilities=len(positive),reference_unknown_facilities=sum(rf[i]['reference_status']=='unknown' for i in subset),reference_negative_facilities=sum(rf[i]['reference_status'] in NEG for i in subset),exact_hit_facilities=len(hitf),facility_recall=rate(len(hitf),len(positive)),reference_positive_urls=len(tr),exact_hit_urls=len(hit),page_recall=rate(len(hit),len(tr)),candidate_urls=len(ks),confirmed_relevant=t,confirmed_irrelevant=f,unadjudicated=u,candidate_precision_reviewed=rate(t,t+f),precision_lower_bound=rate(t,len(ks)),precision_upper_bound=rate(t+u,len(ks)),candidate_precision_complete=rate(t,len(ks)) if not u else None,facilities_with_candidates=len({k[0] for k in ks}))
    own={k for k,r in candidates.items() if r['scope']=='facility_site_review'}
    high={k for k in own if candidates[k]['review_tier'] in ('doctor_body','doctor_navigation')}
    captured={k for k in own if candidates[k]['captured_document']=='True'}
    allkeys=set(candidates)
    sets={'autonomous_all_review':own,'autonomous_doctor_priority':high,'autonomous_captured_document':captured,'including_external_manual':allkeys}
    overall={name:metrics(ks,ids) for name,ks in sets.items()}
    tiers={name:metrics({k for k,r in candidates.items() if r['review_tier']==name},ids) for name in sorted(TIERS)}
    strata=[]
    for p in PREFS:
        for typ in ('hospital','clinic'):
            subset={i for i,r in cm.items() if r['prefecture']==p and r['facility_type']==typ}
            strata.append(dict(prefecture=p,facility_type=typ,**metrics(own,subset)))
    byf=collections.defaultdict(set)
    for k in candidates:byf[k[0]].add(k)
    results=[]
    for fid,f in cm.items():
        own_hit=rb[fid]&own
        manual_hit=rb[fid]&allkeys
        status=rf[fid]['reference_status']
        if status=='unknown':reason='reference_unknown'
        elif status in NEG:reason='no_reference_page_in_checked_scope'
        elif own_hit:reason='exact_autonomous_hit'
        elif manual_hit:reason='external_manual_only_hit'
        elif not byf[fid]:reason='no_candidate'
        else:reason='candidate_but_reference_url_not_captured'
        results.append(dict(facility_id=fid,name=f['name'],prefecture=f['prefecture'],facility_type=f['facility_type'],reference_status=status,evaluation_reason=reason,reference_urls=len(rb[fid]),autonomous_exact_hits=len(own_hit),all_exact_hits=len(manual_hit),candidate_urls=len(byf[fid]),capture_stop_reason=pf[fid].get('capture_stop_reason',''),review_queue=pf[fid].get('v45_review_queue',''),reference_scope_notes=rf[fid].get('scope_notes','')))
    review=[dict(candidates[k],reference_match=labels.get(k,'not_in_reference'),candidate_status='',evidence_quote='',workplace_evidence='',reviewed_at='',notes='') for k in sorted(candidates) if outcomes[k]=='unknown']
    misses=[dict(truth[k],miss_reason='external_manual_only' if k in allkeys else 'reference_url_not_in_prediction',has_other_candidate=bool(byf[k[0]])) for k in sorted(set(truth)-own)]
    m=overall['autonomous_all_review']
    summary=dict(cohort_facilities=len(ids),reference_unknown=sum(r['reference_status']=='unknown' for r in rf.values()),metrics=overall,by_tier=tiers,by_stratum=strata,goal_assessment=dict(facility_recall_95=None if m['facility_recall'] is None else m['facility_recall']>=.95,candidate_precision_90=None if m['candidate_precision_complete'] is None else m['candidate_precision_complete']>=.90),caveat='Exact URL match against independently observed reference only; unknown excluded from recall denominator; candidate precision is not final until adjudication is complete; balanced valid-URL cohort not population weighted. No vacancy claim.')
    return summary,results,review,misses

def main():
    p=argparse.ArgumentParser();p.add_argument('--cohort',required=True);p.add_argument('--prediction',required=True);p.add_argument('--reference',required=True);p.add_argument('--adjudication');p.add_argument('--out',required=True);a=p.parse_args()
    inputs={'cohort':getfile(a.cohort,'cohort.json'),'prediction_facilities':getfile(a.prediction,'all_facilities.csv'),'prediction_urls':getfile(a.prediction,'muse_review_urls.csv'),'reference_facilities':getfile(a.reference,'independent_facilities.csv'),'reference_pages':getfile(a.reference,'independent_pages.csv')}
    if a.adjudication:inputs['adjudication']=Path(a.adjudication).read_bytes()
    j=json.loads(inputs['cohort']);need(j['seed']=='mediscope-v45-blind-20261212','wrong cohort version')
    rows=j['facilities'];need(collections.Counter((r['prefecture'],r['facility_type']) for r in rows)=={(p,k):25 for p in PREFS for k in ('hospital','clinic')},'cohort strata')
    s,f,q,m=evaluate(rows,csvrows(inputs['prediction_facilities']),csvrows(inputs['prediction_urls']),csvrows(inputs['reference_facilities']),csvrows(inputs['reference_pages']),csvrows(inputs['adjudication']) if 'adjudication' in inputs else ())
    s['input_sha256']={k:sha(b) for k,b in inputs.items()}
    out=Path(a.out);out.mkdir(exist_ok=False)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8')
    save(out,'facility_evaluation.csv',f,list(f[0]))
    save(out,'candidate_adjudication_template.csv',q,['facility_id','review_url','review_tier','scope','reference_match','candidate_status','evidence_quote','workplace_evidence','reviewed_at','notes'])
    save(out,'missed_reference_pages.csv',m,list(m[0]) if m else ['facility_id','reference_url','miss_reason'])
    save(out,'stratum_evaluation.csv',s['by_stratum'],list(s['by_stratum'][0]))
    print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
