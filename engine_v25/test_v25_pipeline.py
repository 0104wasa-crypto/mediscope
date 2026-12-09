import copy,json,tempfile,unittest,zipfile
from pathlib import Path
from v25_pipeline import compact_fac,expand,make_packets,load_capture,responses,enc,digest,prepare,predict
from v25_score import measure,wilson
from test_v24_detail import fixture

def sample():
    f,a,o=fixture();meta=f['facility'];meta.update(facility_type='clinic',prefecture='東京都')
    o['capture_status']='observed';o['result']['manual_leads']=[]
    obs={meta['facility_id']:o};pages=[];bundles=[];source_map={s['url']:s for s in f['sources']}
    for pi,q in enumerate(o['pages'],1):
        q.update(identity_context=[],scope_outside_master_path=q['root_provenance']!='master',link_label='');pid=f'P{pi:02d}'
        q['identity']['whole_page'].setdefault('address',False)
        q['identity'].setdefault('body',dict(q['identity']['whole_page']))
        pages.append({k:q.get(k) for k in ('url','checked_at','requested_url','root_url','root_provenance','from_url','external_source_edge','identity','identity_context','fallback_mode','scope_outside_master_path','structure_integrity','link_label')}|{'page_id':pid})
        if not q['units']:continue
        s=source_map[q['url']];s.update(bundle_id=f'b{pi}',page_id=pid,source_incomplete=True,source_order_verified=True,fallback_mode='none',scope_outside_master_path=q['scope_outside_master_path'],selection_reason='all_parsed_units')
        for e,u in zip(s['evidence'],q['units']):
            u.update(table_id=None,row_index=None);e['structure']={k:u[k] for k in ('structure_integrity','table_id','row_index','heading_path')}|{'page_url':q['url'],'checked_at':q['checked_at']}
        bundles.append({**copy.deepcopy(s),'facility_id':meta['facility_id'],'checked_at':q['checked_at']})
    f.update(page_index=pages,capture_status='observed',official_status='verified_name_match',manual_lead_count=0)
    j=a['jobs'][0];j.update(specialty='',specialty_options=[],identity_page_ids=[],link_edges=[],option_notes='')
    whole={'facilities':[meta],'bundles':bundles,'packet_digest':digest(bundles),'capture_manifest':[{'facility_id':meta['facility_id'],'bundle_count':len(bundles)}]}
    return f,a,o,whole

def archive(path,f,o,whole):
    p={'schema_version':'1.8-audit','facilities':[f],'packet_digest':digest([f])}
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('observations.jsonl',enc(o)+b'\n');z.writestr('muse_input.json',enc(whole));z.writestr('audit_batches/audit_01.json',enc(p))

class TestPipeline(unittest.TestCase):
    def test_roundtrip(self):
        f,a,o,w=sample();c=compact_fac(f,o);pages={p['page_id']:p for p in c['page_index']}
        self.assertEqual([expand(s,pages[s['page_id']]) for s in c['sources']],f['sources'])
    def test_capture_validated(self):
        f,a,o,w=sample()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cap.zip';archive(p,f,o,w);obs,orig=load_capture(p);self.assertEqual(orig[f['facility']['facility_id']],f)
    def test_omitted_source_unit(self):
        f,a,o,w=sample();f['sources'][1]['evidence'].pop();w['bundles'][1]['evidence'].pop();w['packet_digest']=digest(w['bundles'])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cap.zip';archive(p,f,o,w)
            with self.assertRaisesRegex(ValueError,'coverage'):load_capture(p)
    def test_corrupt_text(self):
        f,a,o,w=sample();o['pages'][2]['units'][0]['text']='different'
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cap.zip';archive(p,f,o,w)
            with self.assertRaisesRegex(ValueError,'literal'):load_capture(p)
    def test_missing_packet(self):
        f,a,o,w=sample();fid=f['facility']['facility_id'];obs={fid:o};orig={fid:f}
        with tempfile.TemporaryDirectory() as d:
            x=Path(d)/'p.zip';y=Path(d)/'a.zip'
            with zipfile.ZipFile(x,'w') as z:z.writestr('audit_01.json',enc(make_packets(orig,obs)[0]))
            with zipfile.ZipFile(y,'w'):pass
            with self.assertRaisesRegex(ValueError,'missing'):responses(x,y,orig,obs)
    def test_predict_and_no_publish(self):
        f,a,o,w=sample();fid=f['facility']['facility_id']
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'cap.zip';q=root/'p.zip';r=root/'a.zip';archive(p,f,o,w);prepare(p,q)
            with zipfile.ZipFile(q) as z:packet=json.loads(z.read('audit_01.json'))
            with zipfile.ZipFile(r,'w') as z:z.writestr('results_01.json',enc({'packet_digest':packet['packet_digest'],'results':[a]}))
            s=predict(p,q,r,root/'out');self.assertEqual(s['detail_proofs'],1);self.assertEqual(s['facilities'],1);self.assertFalse(s['auto_publish'])
    def test_unobserved_facility_stays_in_denominator(self):
        f,a,o,w=sample();fid=f['facility']['facility_id'];unknown=copy.deepcopy(f['facility']);unknown['facility_id']='clinic:no_capture';unknown['website']='https://no-capture.example/'
        w['facilities'].append(unknown);w['capture_manifest'].append({'facility_id':unknown['facility_id'],'bundle_count':0});un={'facility':unknown,'capture_status':'not_retried','result':{'reason':'denied_host_no_retry'},'pages':[]}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'cap.zip';q=root/'p.zip';r=root/'a.zip';packet={'schema_version':'1.8-audit','facilities':[f],'packet_digest':digest([f])}
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('observations.jsonl',enc(o)+b'\n'+enc(un)+b'\n');z.writestr('muse_input.json',enc(w));z.writestr('audit_batches/audit_01.json',enc(packet))
            prepare(p,q)
            with zipfile.ZipFile(q) as z:packet=json.loads(z.read('audit_01.json'))
            with zipfile.ZipFile(r,'w') as z:z.writestr('results_01.json',enc({'packet_digest':packet['packet_digest'],'results':[a]}))
            s=predict(p,q,r,root/'out');self.assertEqual(s['facilities'],2);self.assertEqual(s['source_facilities'],1)
    def test_unknown_kept_out_of_precision(self):
        m=measure([{'reference_status':'target_open_wording','x':'True'},{'reference_status':'unknown','x':'True'},{'reference_status':'target_open_wording','x':'False'}],'x')
        self.assertEqual(m['recall'],.5);self.assertEqual(m['precision_known'],1);self.assertEqual(m['unknown_selected'],1);self.assertEqual(m['precision_lower_if_all_unknown_false'],.5);self.assertLess(wilson(20,20)[0],.95)
if __name__=='__main__':unittest.main()
