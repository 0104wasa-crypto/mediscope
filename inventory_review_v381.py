"""Offline reparse of the latest private V3.8 snapshots.
No network or reference data. No job promotion based on JSON-LD alone.
The inventory's raw body digest is the primary evidence identifier.
"""
import argparse,collections,gzip,hashlib,io,json,re,sqlite3
from datetime import datetime
from pathlib import Path
from site_inventory_v38 import MAX_BODY,HTML,jobposting,origin,classify
from pilot_v15 import blind_meta
from pilot_v23 import StructuredPageV23
from structured_evidence_v13 import analyze
from capture_integrity_v292 import error_kind
from search_review_v37 import build
import clinic_discovery as clinic
import discover

CHARSET=re.compile(br'<meta\b[^>]{0,1024}\bcharset\s*=\s*["\x27]?\s*([a-zA-Z0-9_-]+)',re.I)
CODECS={'utf-8':'utf-8','utf8':'utf-8','shift_jis':'cp932','shift-jis':'cp932','sjis':'cp932','cp932':'cp932','windows-31j':'cp932','euc-jp':'euc-jp','euc_jp':'euc-jp','iso-2022-jp':'iso2022_jp'}

def decode_snapshot(body):
    # V3.8 stores MIME type but not the HTTP charset header. Refuse unknown
    # non-UTF-8 encoding instead of making up a decoding.
    cs={x.decode('ascii').lower() for x in CHARSET.findall(body[:8192])}
    if len(cs)>1:raise ValueError('conflicting_html_charset')
    if cs:
        enc=CODECS.get(next(iter(cs)))
        if not enc:raise ValueError('unsupported_html_charset')
    else:enc='utf-8-sig'
    t=body.decode(enc,errors='strict')
    if '\ufffd' in t or '\x00' in t:raise ValueError('invalid_html_text')
    return t

def raw_body(r):
    with gzip.GzipFile(fileobj=io.BytesIO(r['body_gzip'])) as fp:b=fp.read(MAX_BODY+1)
    if len(b)>MAX_BODY or hashlib.sha256(b).hexdigest()!=r['sha256']:raise ValueError('snapshot_integrity')
    return b

def page_record(f,root,r,b):
    u=r['url']
    if origin(u)!=origin(root) or classify(root,u,'','html')!='pending':raise ValueError('outside_snapshot_scope')
    t=decode_snapshot(b);page=StructuredPageV23(t)
    if error_kind(page.all_text):raise ValueError('upstream_application_error')
    if clinic.RESTRICTIONS.search(page.all_text) or discover.DENY.search(page.all_text):raise ValueError('possible_usage_restriction')
    checked=datetime.fromisoformat(r['checked_at'])
    if checked.tzinfo is None:raise ValueError('missing_observation_timezone')
    a=analyze(page,f,checked)
    record=clinic.page_record(u,page,f['name'],None,checked)
    p=dict(url=u,checked_at=r['checked_at'],root_url=root,root_provenance='master',requested_url=u,from_url=None,link_label='',external_source_edge=None,observed_links=[],identity_context=[],recruitment_record_observed=bool(record),units=page.structure.units,fallback_mode=page.fallback_mode,structure_integrity=page.structure_integrity,scope_outside_master_path=False,**a)
    h=HTML(t);jobs,errors=jobposting(h.json_scripts)
    return p,jobs,errors

def replay(db):
    manifest=[];obs=[];structured=[];issues=[];proofs={}
    for fr in db.execute('SELECT * FROM facility ORDER BY id'):
        f=blind_meta(json.loads(fr['metadata']));fid=f['facility_id'];root=fr['master']
        if fid!=fr['id']:raise ValueError('facility identity drift')
        pages=[]
        latest=db.execute('SELECT s.* FROM snapshot s JOIN (SELECT url,max(checked_at) AS at FROM snapshot WHERE fid=? GROUP BY url) m ON s.url=m.url AND s.checked_at=m.at WHERE s.fid=? ORDER BY s.url',(fid,fid))
        for r in latest:
            entry={k:r[k] for k in ('fid','url','checked_at','content_type','sha256')}
            b=raw_body(r);entry['bytes']=len(b)
            manifest.append(entry)
            if fr['stop_reason']:
                entry['review_status']='facility_stopped_review';continue
            if r['content_type']=='application/pdf':
                entry['review_status']='pdf_raw_preserved_review_pending';continue
            if r['content_type'] not in ('text/html','application/xhtml+xml'):
                entry['review_status']='non_html_inventory_only';continue
            try:
                p,jobs,errors=page_record(f,root,r,b);pages.append(p)
                proofs[(fid,p['url'],p['checked_at'])]=r['sha256']
                entry['review_status']='html_reparsed'
                if errors:issues.append(dict(facility_id=fid,url=r['url'],reason='jsonld_parse_error'))
                for j in jobs:
                    structured.append(dict(facility_id=fid,url=r['url'],checked_at=r['checked_at'],snapshot_sha256=r['sha256'],**j))
            except (ValueError,UnicodeError,RecursionError) as e:
                entry['review_status']='html_review_error'
                issues.append(dict(facility_id=fid,url=r['url'],reason=str(e)[:160]))
        obs.append(dict(facility=f,pages=pages,capture_status='observed' if pages else 'not_observed_in_inventory',result={'reason':fr['stop_reason'] or 'bounded_inventory_scope'}))
    index,partial,facilities=build(obs)
    for r in index:
        r['snapshot_sha256']=proofs[(r['facility_id'],r['url'],r['checked_at'])]
        for p in r['proofs']:
            p['snapshot_sha256']=proofs[(p['facility_id'],p['url'],p['checked_at'])]
    for r in partial:r['snapshot_sha256']=proofs[(r['facility_id'],r['url'],r['checked_at'])]
    for r in index+partial+structured:
        if r['verified_vacancy'] is not False or r['auto_publish'] is not False:raise ValueError('publication prohibited')
    return dict(snapshot_manifest=manifest,search_review=index,partial_review=partial,facilities=facilities,structured_review=structured,issues=issues)

def main():
    p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    out=Path(a.out);out.mkdir(exist_ok=False)
    with sqlite3.connect(Path(a.state).resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('database integrity')
        data=replay(db)
    for k,v in data.items():(out/(k+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
    m=data['snapshot_manifest'];rs=data['search_review']
    s=dict(snapshots=len(m),snapshot_states=dict(collections.Counter(x['review_status'] for x in m)),condition_review_rows=len(rs),condition_review_facilities=len({r['facility_id'] for r in rs}),review_tiers=dict(collections.Counter(r['review_tier'] for r in rs)),partial_review_rows=len(data['partial_review']),structured_job_objects=len(data['structured_review']),issues=len(data['issues']),state_sha256=hashlib.sha256(Path(a.state).read_bytes()).hexdigest(),published=False,live_requests=0,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(s,ensure_ascii=False))
if __name__=='__main__':main()
