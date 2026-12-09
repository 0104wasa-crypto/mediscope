"""Portable single-observation prediction. Reference labels are never inputs.
Retain unresolved facilities and all source windows; no automatic publishing.
"""
import argparse,collections,copy,csv,hashlib,json,re,zipfile
from pathlib import Path
from muse_audit_v18 import digest,verify_packet,OPEN
from muse_audit_v183 import improve183,raw_page
from v21_axes import classify,literal_option,TARGET
from v23_table_fields import table_group
from v24_detail import prove,FORM
from v25_pairs import direct_pair,table_pair
from urllib.parse import urlsplit

LIMIT=180000

def check(x,msg):
    if not x:raise ValueError(msg)
def load(z,n):return json.loads(z.read(n).decode('utf-8-sig'))
def enc(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def writecsv(p,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        if rows:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def unique(rows,key):
    rows=list(rows);out={key(x):x for x in rows};check(len(out)==len(rows),'duplicate identity');return out

def load_capture(path):
    with zipfile.ZipFile(path) as z:
        obs=unique(map(json.loads,z.read('observations.jsonl').splitlines()),lambda o:o['facility']['facility_id'])
        whole=load(z,'muse_input.json');check(whole['packet_digest']==digest(whole['bundles']),'capture digest')
        fs=unique(whole['facilities'],lambda f:f['facility_id']);bs=unique(whole['bundles'],lambda b:b['bundle_id']);man=unique(whole['capture_manifest'],lambda m:m['facility_id'])
        check(set(obs)==set(fs)==set(man),'cohort coverage')
        parts=[]
        for n in z.namelist():
            if re.fullmatch(r'audit_batches/audit_\d+\.json',n):
                p=load(z,n);check(p['packet_digest']==digest(p['facilities']),'original packet digest');parts+=p['facilities']
    orig=unique(parts,lambda f:f['facility']['facility_id']);seen=set()
    for fid,o in obs.items():
        check(o['facility']==fs[fid],'master drift')
        pp=unique(o['pages'],lambda p:p['url']);covered=set()
        f=orig.get(fid)
        if not f:
            check(man[fid]['bundle_count']==0 and not any(p['units'] for p in pp.values()),'source omission');continue
        check(f['facility']==fs[fid],'facility drift');check(f['capture_status']==o['capture_status'] and f['official_status']==o['result'].get('official_status'),'status drift')
        pages=unique(f['page_index'],lambda p:p['page_id']);check(set(pp)=={p['url'] for p in pages.values()},'page coverage')
        for p in pages.values():
            q=raw_page(o,p);check(q is not None,'page provenance')
            for k in ('identity_context','fallback_mode','scope_outside_master_path','structure_integrity'):check(p.get(k)==q.get(k),'page metadata mismatch')
        check(len(f['sources'])==man[fid]['bundle_count'],'manifest count');unique(f['sources'],lambda s:s['source_id'])
        for s in f['sources']:
            bid=s['bundle_id'];b=bs[bid];check(bid not in seen and b['facility_id']==fid,'bundle coverage');seen.add(bid)
            check(all(s[k]==b[k] for k in ('url','observation_date','source_incomplete','evidence','fallback_mode','scope_outside_master_path','source_order_verified')),'bundle mismatch')
            q=pp[s['url']];check(pages[s['page_id']]['url']==s['url'] and b['checked_at']==q['checked_at'],'source URL/time mismatch')
            for e in s['evidence']:
                i=e['source_index'];check(type(i) is int and 0<=i<len(q['units']),'invalid source offset');u=q['units'][i];st=e['structure'];covered.add((q['url'],i))
                check(e['text']==u['text'] and e['unit_kind']==u['kind'],'literal mismatch')
                check(st['page_url']==q['url'] and st['checked_at']==q['checked_at'] and all(st[k]==u[k] for k in ('table_id','row_index','heading_path')),'structure mismatch')
                check(st['structure_integrity']==bool(u['structure_integrity'] and q['structure_integrity'] and not q.get('truncated')),'structure integrity mismatch')
                if u['kind']=='table_row':check(st['cells']==u['cells'],'cell mismatch')
        check(covered=={(q['url'],i) for q in pp.values() for i in range(len(q['units']))},'incomplete raw unit coverage')
    check(seen==set(bs) and set(orig)<=set(obs),'capture coverage');return obs,orig

def compact_fac(f,o):
    c=copy.deepcopy(f);raw={p['url']:p for p in o['pages']};pages={p['page_id']:p for p in c['page_index']};heads=collections.defaultdict(dict);edges={};anchors=[]
    for pid,p in pages.items():
        r=raw[p['url']];p['review_only_form_page']=bool(FORM.search(urlsplit(p['url']).path))
        ident=r['identity']['whole_page']
        if ident['name'] and (ident['address'] or ident['phone']):anchors.append(pid)
        for e in r.get('observed_links',[]):
            for qid,q in pages.items():
                if qid!=pid and e['from_url']==p['url'] and e['url']==q.get('requested_url'):edges.setdefault((pid,qid),set()).add(e['link_label'])
    c['evidence_graph']={'observed_edges':[{'from_page_id':a,'to_page_id':b,'link_labels':sorted(v)} for (a,b),v in sorted(edges.items())],'identity_anchor_page_ids':anchors,'note':'Observed links and identity hints only; no automatic workplace attribution. External roots are review-only.'}
    for s in c['sources']:
        pid=s['page_id'];p=pages[pid]
        for e in s['evidence']:
            st=e['structure'];ids=[]
            for h in st['heading_path']:
                check(heads[pid].setdefault(h['id'],h)==h,'heading collision');ids.append(h['id'])
            e['structure']={'heading_ids':ids,**{k:st[k] for k in ('table_id','row_index') if st[k] is not None}}
            if st['structure_integrity']!=p['structure_integrity']:e['structure']['structure_integrity']=st['structure_integrity']
            if 'cells' in st:e['structure']['cells']=st['cells']
    for pid,p in pages.items():p['headings']=heads[pid]
    return c

def expand(s,p):
    s=copy.deepcopy(s)
    for e in s['evidence']:
        st=e['structure'];st['heading_path']=[p['headings'][h] for h in st.pop('heading_ids')];st.setdefault('table_id',None);st.setdefault('row_index',None);st.setdefault('structure_integrity',p['structure_integrity']);st.update(page_url=p['url'],checked_at=p['checked_at'])
    return s

def make_packets(orig,obs):
    groups=[]
    for fid,f in sorted(orig.items()):
        c=compact_fac(f,obs[fid]);base={k:v for k,v in c.items() if k!='sources'}
        check([expand(s,next(p for p in c['page_index'] if p['page_id']==s['page_id'])) for s in c['sources']]==f['sources'],'lossy compression')
        if len(enc(c))<=LIMIT:groups.append(c);continue
        bypage=collections.defaultdict(list)
        for s in c['sources']:bypage[s['page_id']].append(s)
        chunks=[];cur=[]
        for g in bypage.values():
            if cur and len(enc({**base,'sources':cur+g}))>LIMIT:chunks.append(cur);cur=[]
            cur+=g
        if cur:chunks.append(cur)
        groups.extend({**base,'sources':g,'partial_facility_audit':{'part':i,'total_parts':len(chunks),'full_unique_sources':len(c['sources']),'aggregate_before_final_judgment':True}} for i,g in enumerate(chunks,1))
    # Bundle small complete facilities, never put two shards of the same facility in one packet.
    packets=[];cur=[]
    for f in groups:
        if cur and (len(enc(cur+[f]))>LIMIT or f['facility']['facility_id'] in {x['facility']['facility_id'] for x in cur}):packets.append(cur);cur=[]
        cur.append(f)
    if cur:packets.append(cur)
    return [{'schema_version':'1.8-audit','structure_encoding':'page_factored_v23','packet_digest':digest(fs),'facilities':fs} for fs in packets]

def prepare(capture,out):
    obs,orig=load_capture(capture);ps=make_packets(orig,obs);out=Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    index=[]
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for i,p in enumerate(ps,1):
            name=f'audit_{i:02d}.json';b=enc(p);z.writestr(name,b);index.append({'filename':name,'bytes':len(b),'oversized':len(b)>LIMIT,'facility_count':len(p['facilities']),'source_count':sum(len(f['sources']) for f in p['facilities'])})
        z.writestr('index.json',enc(index));z.writestr('共通指示文.txt',Path(__file__).with_name('muse_prompt.txt').read_bytes())
    return {'facilities':len(obs),'with_sources':len(orig),'packets':len(ps),'sources':sum(x['source_count'] for x in index),'oversized':sum(x['oversized'] for x in index)}

def responses(packetzip,answerzip,orig,obs):
    with zipfile.ZipFile(packetzip) as z:
        ps=unique((load(z,n) for n in z.namelist() if re.fullmatch(r'audit_\d+\.json',Path(n).name)),lambda p:p['packet_digest'])
    with zipfile.ZipFile(answerzip) as z:
        aa=unique((load(z,n) for n in z.namelist() if n.lower().endswith('.json') and not n.startswith('__MACOSX/')),lambda a:a['packet_digest'])
    check(set(ps)==set(aa),'missing/extra response');seen=set();parts=collections.defaultdict(list);answers=collections.defaultdict(list)
    for d,p in ps.items():
        a=aa[d];check(p['packet_digest']==digest(p['facilities']),'packet digest');ff=unique(p['facilities'],lambda f:f['facility']['facility_id']);ar=unique(a['results'],lambda r:r['facility_id']);check(set(ff)==set(ar),'answer facilities')
        verify_packet(p,a)
        for fid,f in ff.items():
            o=orig[fid];r=ar[fid];cp=compact_fac(o,obs[fid]);pages=unique(f['page_index'],lambda p:p['page_id']);op=unique(cp['page_index'],lambda p:p['page_id']);check(set(pages)==set(op),'compact page coverage')
            for pid,q in pages.items():
                # Older V2.3 prompt used a narrower form pattern. Recompute flags for prediction.
                check({k:v for k,v in q.items() if k!='review_only_form_page'}=={k:v for k,v in op[pid].items() if k!='review_only_form_page'},'compact metadata drift')
            check(f['facility']==o['facility'] and f['evidence_graph']==cp['evidence_graph'],'compact graph/master drift')
            check(all(f[k]==o[k] for k in ('official_status','capture_status','manual_lead_count')),'compact status drift')
            src=unique(o['sources'],lambda s:s['source_id']);ss=unique(f['sources'],lambda s:s['source_id']);check(len(r['reviewed_source_ids'])==len(ss) and set(r['reviewed_source_ids'])==set(ss),'incomplete review')
            for sid,s in ss.items():
                check(s['bundle_id'] not in seen and expand(s,pages[s['page_id']])==src[sid],'source mismatch or duplicate');seen.add(s['bundle_id'])
            idx={s['source_id']+':'+e['id']:e for s in ss.values() for e in s['evidence']};edges={(e['from_page_id'],e['to_page_id']) for e in cp['evidence_graph']['observed_edges']}
            for j in r['jobs']:
                for k in ('role_refs','status_refs','scope_refs','field_refs','conflict_refs'):check(len(j[k])==len(set(j[k])) and set(j[k])<=set(idx),'invalid evidence ID')
                for field in ('specialty','employment'):
                    for opt in j[field+'_options']:check(opt['refs'] and set(opt['refs'])<=set(idx) and any(literal_option(opt['value'],idx[x]['text'],field) for x in opt['refs']),'invalid literal option')
                check(set(j['identity_page_ids'])<=set(pages),'invalid identity page');check(all((e['from_page_id'],e['to_page_id']) in edges for e in j['link_edges']),'invalid link edge')
            parts[fid].append(f.get('partial_facility_audit',{'part':1,'total_parts':1,'full_unique_sources':len(ss)}));answers[fid].append(r)
    check(seen=={s['bundle_id'] for f in orig.values() for s in f['sources']} and set(answers)==set(orig),'overall source loss')
    out={}
    for fid,rs in answers.items():
        p=parts[fid];check(sorted(x['part'] for x in p)==list(range(1,len(p)+1)) and all(x['total_parts']==len(p) and x['full_unique_sources']==len(orig[fid]['sources']) for x in p),'shard coverage')
        # Stable source ordering independent of ZIP member order.
        rr=sorted(zip(p,rs),key=lambda t:t[0]['part']);out[fid]={'facility_id':fid,'reviewed_source_ids':[s for _,r in rr for s in r['reviewed_source_ids']],'jobs':[j for _,r in rr for j in r['jobs']]}
    return out

def predict(capture,packetzip,answerzip,out):
    obs,orig=load_capture(capture);ans=responses(packetzip,answerzip,orig,obs);out=Path(out);out.mkdir(parents=True,exist_ok=True);jobs=[];fac=[]
    for fid,o in sorted(obs.items()):
        f=orig.get(fid);local=[]
        if f:
            a=ans[fid];v=improve183(f,a,o);axes=classify(f,a,v,o,'v25');details=prove(f,a,o)
            for p in f['page_index']:p['review_only_form_page']=bool(FORM.search(urlsplit(p['url']).path))
            idx={s['source_id']+':'+e['id']:s for s in f['sources'] for e in s['evidence']};forms={p['page_id'] for p in f['page_index'] if p['review_only_form_page']}
            for i,(r,j,d) in enumerate(zip(a['jobs'],axes,details),1):
                sp,em=j['specialty_options'],j['employment_options'];proof=[];kind='none';form_used=any(idx[x]['page_id'] in forms for k in ('role_refs','status_refs','scope_refs','field_refs') for x in r[k]);group=None
                if not form_used and r['status'] in OPEN and r['scope'] in TARGET and not r['conflict_refs']:
                    group=table_group(f,r)
                    if r['option_relation']=='single' and len(sp)==len(em)==1 and not j['option_issues']:
                        proof=direct_pair(f,r,sp[0],em[0]);kind='direct' if proof else 'none'
                        if not proof:proof=table_pair(f,r,sp[0],em[0]);kind='same_table' if proof else 'none'
                legacy=j['display']=='legacy_supported_candidate' and not form_used
                raw_target=r['status'] in OPEN and r['scope'] in TARGET
                row={'facility_id':fid,'job_index':i,'raw':r,'axes':j,'legacy_supported':legacy,'detail_review':bool(d['proof']) and not form_used,'graph_review':bool(j['graph_proposals']) and raw_target and not form_used,'raw_target_open':raw_target,'condition_pair_kind':kind,'condition_pair_refs':proof,'filter_pair_candidate':bool(legacy and proof),'table_group':group,'detail_proof':d['proof'],'form_used':form_used,'auto_publish':False,'verified_vacancy':False};local.append(row);jobs.append(row)
        strict=any(r['legacy_supported'] for r in local);detail=any(r['detail_review'] for r in local);graph=any(r['graph_review'] for r in local);raw=any(r['raw_target_open'] for r in local)
        fac.append({'facility_id':fid,'name':o['facility']['name'],'capture_status':o['capture_status'],'source_count':len(f['sources']) if f else 0,'job_records':len(local),'legacy_supported':strict,'legacy_or_detail_review':strict or detail,'corroborated_review_inclusive':strict or detail or graph,'raw_target_open':raw,'review_inclusive':strict or detail or graph or raw,'auto_publish':False})
    writecsv(out/'facility_predictions.csv',fac);(out/'job_proofs.json').write_bytes(enc(jobs));summary={'facilities':len(fac),'source_facilities':len(orig),'job_records':len(jobs),'counts':{k:sum(r[k] for r in fac) for k in ('legacy_supported','legacy_or_detail_review','corroborated_review_inclusive','raw_target_open','review_inclusive')},'detail_proofs':sum(r['detail_review'] for r in jobs),'graph_proposals':sum(r['graph_review'] for r in jobs),'pair_proofs':sum(bool(r['condition_pair_refs']) for r in jobs),'filter_pair_candidates':sum(r['filter_pair_candidate'] for r in jobs),'predictions_sha256':hashlib.sha256((out/'facility_predictions.csv').read_bytes()).hexdigest(),'auto_publish':False}
    (out/'prediction_summary.json').write_bytes(enc(summary));return summary

def main():
    p=argparse.ArgumentParser();q=p.add_subparsers(dest='cmd',required=True)
    a=q.add_parser('prepare');a.add_argument('--capture',required=True);a.add_argument('--out',required=True)
    a=q.add_parser('predict');a.add_argument('--capture',required=True);a.add_argument('--packets',required=True);a.add_argument('--answers',required=True);a.add_argument('--out',required=True)
    x=p.parse_args();print(json.dumps(prepare(x.capture,x.out) if x.cmd=='prepare' else predict(x.capture,x.packets,x.answers,x.out),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
