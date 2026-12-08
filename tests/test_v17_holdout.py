import csv,json,tempfile,unittest
from pathlib import Path
import pilot_v17 as p
import evaluate_v17 as e

class HoldoutTests(unittest.TestCase):
    def test_frozen_cohort(self):
        rows=p.load_cohort()
        self.assertEqual(len(rows),100)
        self.assertEqual(len({r['facility_id'] for r in rows}),100)
    def test_blind_independent(self):
        with tempfile.TemporaryDirectory() as d:
            p.independent(p.load_cohort(),d)
            with open(Path(d)/'independent_review.csv',encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),100)
            self.assertNotIn('sampling_stratum',rows[0])
            self.assertTrue(all(not r['reference_status'] for r in rows))
            self.assertEqual(sum(1 for r in rows if r['prefecture']=='東京都'),25)
    def test_batches_keep_facilities_and_bundles(self):
        fs=[{'facility_id':str(i),'prefecture':'東京都'} for i in range(4)]
        ms=[{'facility_id':str(i),'bundle_count':20 if i<3 else 0} for i in range(4)]
        bs=[{'facility_id':str(i),'bundle_id':f'{i}:{j}','evidence':[{'text':'sample','id':'E001'}]} for i in range(3) for j in range(20)]
        with tempfile.TemporaryDirectory() as d:
            idx=p.batch_packets(p.make_packet(fs,ms,bs),d)
            self.assertEqual(sum(r['facility_count'] for r in idx),4)
            self.assertEqual(sum(r['bundle_count'] for r in idx),60)
            ids=[];bundles=[]
            for r in idx:
                z=json.loads((Path(d)/r['filename']).read_text())
                self.assertEqual(z['packet_digest'],p.packet_digest(z['bundles']))
                ids.extend(x['facility_id'] for x in z['facilities'])
                bundles.extend(x['bundle_id'] for x in z['bundles'])
            self.assertEqual(sorted(ids),['0','1','2','3'])
            self.assertEqual(len(set(bundles)),60)
    def test_metrics_and_unknown(self):
        fs=[dict(facility_id=str(i),prediction='unresolved',unresolved=True,v161_direct_candidate=False,v161_option_candidate=False,v161_page_review=False) for i in range(4)]
        fs[0].update(prediction='target_open_candidate',v161_direct_candidate=True)
        fs[1]['v161_option_candidate']=True
        fs[2]['v161_page_review']=True
        fs[3]['v161_direct_candidate']=True
        refs=[dict(facility_id=str(i),reference_status=x,evidence_urls='url',reviewed_at='2026-12-09',scope_notes='scope',evidence_quotes='quote',workplace_evidence='work') for i,x in enumerate(['target_open_wording','target_open_wording','no_target_open_wording_in_checked_scope','unknown'])]
        r=e.evaluate({'facilities':fs},refs)
        self.assertEqual(r['metrics']['strict']['recall'],0.5)
        self.assertEqual(r['metrics']['direct_or_option']['recall'],1)
        self.assertEqual(r['metrics']['including_page_review']['precision'],2/3)
        self.assertEqual(r['metrics']['direct']['counts']['candidate_unknown_reference'],1)
        self.assertEqual(r['strict_unresolved_rate'],0.75)
        with self.assertRaises(ValueError):e.evaluate({'facilities':fs},refs[:-1])
if __name__=='__main__':unittest.main()
