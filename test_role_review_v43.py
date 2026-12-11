import unittest,tempfile,json
from pathlib import Path
from role_review_v43 import signal,combined_queue,Archive,load_records,digest

def page(*texts,links=()):
    return {'units':[{'text':t,'structure_integrity':True,'heading_path':[]} for t in texts],'observed_links':list(links)}
class RoleReview(unittest.TestCase):
    def test_doctor_in_role_list(self):
        x=signal(page('募集職種','医師・保健師・看護師・訪問看護師・薬剤師'))
        self.assertTrue(x['doctor_role_quotes'])
    def test_other_role(self):
        x=signal(page('求人情報','募集職種 | 看護師・医療事務'))
        self.assertTrue(x['other_role_quotes']);self.assertFalse(x['ambiguous_doctor'])
    def test_ambiguous_doctor_retained(self):
        x=signal(page('求人情報','募集職種 | 看護師','医師の勤務条件についてはお問い合わせください'))
        self.assertTrue(x['ambiguous_doctor'])
    def test_doctor_link_retained(self):
        x=signal(page('募集職種 | 看護師',links=[{'url':'https://example.org/recruit/doctor/','link_label':'詳細'}]))
        self.assertTrue(x['ambiguous_doctor'])
    def test_profile_not_doctor_role(self):
        x=signal(page('医師の紹介','求人情報','募集職種 | 看護師'))
        self.assertFalse(x['doctor_role_quotes'])
    def test_nonphysician_doctor_terms(self):
        x=signal(page('募集職種 | 歯科医師・医師事務作業補助者'))
        self.assertTrue(x['other_role_quotes']);self.assertFalse(x['doctor_role_quotes'])
    def test_mixed_roles_not_secondary(self):
        x=signal(page('募集職種 | 看護師・医師'))
        self.assertTrue(x['doctor_role_quotes']);self.assertTrue(x['ambiguous_doctor'])
    def test_registry_does_not_change_autonomous_classification(self):
        f={'registry_supported_doctor_route_count':1,'registry_route_count':1}
        self.assertEqual(combined_queue(f,'unresolved'),'registry_doctor_route')
        self.assertEqual(combined_queue(f,'doctor_priority'),'captured_doctor_priority')
    def test_general_membership_not_doctor_route(self):
        self.assertEqual(combined_queue({'registry_supported_doctor_route_count':0,'registry_route_count':1},'unresolved'),'registry_portal_review')
    def test_checkpoint_digest(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'records').mkdir();b=json.dumps({'facility':{'facility_id':'fixture'}}).encode()
            (root/'records/a.json').write_bytes(b)
            (root/'manifest.json').write_text(json.dumps({'files':{'records/a.json':digest(b)},'facility_count':1}))
            with Archive(root) as z:
                self.assertEqual(len(load_records(z)[1]),1)
                with self.assertRaises(ValueError):z.read('../secret')
            (root/'records/a.json').write_bytes(b'{}')
            with Archive(root) as z:
                with self.assertRaises(ValueError):load_records(z)
if __name__=='__main__':unittest.main()
