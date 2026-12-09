"""Check a single explicit physician table, without asserting a job or assignment."""
import re,unicodedata

def compact(s):return re.sub(r'\s+','',unicodedata.normalize('NFKC',s or ''))
def table_group(f,j):
    """Proof that role, employment and workplace fields belong to one table only.
    No specialty inference or cross-product. No actual vacancy/placement assertion.
    """
    refs={s['source_id']+':'+e['id']:(s,e) for s in f['sources'] for e in s['evidence']}
    def candidate(ref):
        if ref not in refs:return None
        s,e=refs[ref];st=e['structure']
        if not st['structure_integrity'] or not st['table_id'] or s.get('source_order_verified') is False or s.get('fallback_mode')!='none' or e['unit_kind']!='table_row':return None
        cells=st.get('cells',[])
        if len(cells)!=2 or any(c['rowspan']!=1 or c['colspan']!=1 for c in cells):return None
        return (s,e,st,compact(cells[0]['text']),cells[1]['text'])
    def key(st):return st['page_url'],st['checked_at'],st['table_id'],st['heading_path']
    for rr in j['role_refs']:
        r=candidate(rr)
        if not r or r[3] not in ('職種','募集職種') or compact(r[4]) not in ('医師','一般医師'):continue
        for er in j['field_refs']:
            e=candidate(er)
            if not e or e[3] not in ('雇用形態','勤務形態') or key(e[2])!=key(r[2]):continue
            for wr in j['scope_refs']:
                w=candidate(wr)
                if not w or w[3] not in ('勤務地','勤務場所','就業場所') or key(w[2])!=key(r[2]):continue
                allrows={}
                for s0 in f['sources']:
                    for x in s0['evidence']:
                        if key(x['structure'])[:3]==key(r[2])[:3]:allrows[x['source_index']]=x
                if not allrows or any(key(x['structure'])!=key(r[2]) or not x['structure']['structure_integrity'] or len(x['structure'].get('cells',[]))!=2 or any(c['rowspan']!=1 or c['colspan']!=1 for c in x['structure']['cells']) for x in allrows.values()):continue
                if sorted(x['structure']['row_index'] for x in allrows.values())!=list(range(1,len(allrows)+1)):continue
                labels=[compact(x['structure']['cells'][0]['text']) for x in allrows.values()]
                if any(sum(l in group for l in labels)!=1 for group in [('職種','募集職種'),('雇用形態','勤務形態'),('勤務地','勤務場所','就業場所')]):continue
                return {'table_id':r[2]['table_id'],'url':r[2]['page_url'],'checked_at':r[2]['checked_at'],'role_ref':rr,'employment_ref':er,'workplace_ref':wr,'role_literal':r[4],'employment_literal':e[4],'workplace_literal':w[4],'row_count':len(allrows),'pairing_or_assignment_verified':False,'auto_publish':False}
    return None
