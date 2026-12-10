import unittest
from organization_leads_v35 import *
R={'organization_id':'org:test','legal_name_aliases':['医療法人 test','医療法人test'],'organization_source':'https://group.example/recruit/','portal_root':'https://doctor.group.example/','membership_directory':'https://doctor.group.example/workplace/','source_link_label':'医師','review_date':'2026-12-10'}
def f(name):return {'facility_id':'hospital:x','name':name,'website':'https://hospital.example/'}
class Org(unittest.TestCase):
 def test_legal(self):self.assertEqual(len(leads([f('医療法人test　総合病院')],[R])),1)
 def test_space(self):self.assertTrue(leads([f('医療法人　test　総合病院')],[R]))
 def test_substring(self):self.assertFalse(leads([f('医療法人test別　総合病院')],[R]))
 def test_no_alias_in_facility_name(self):self.assertFalse(leads([f('総合医療法人test　病院')],[R]))
 def test_no_auth(self):self.assertFalse(leads([f('医療法人test　総合病院')],[R])[0]['authorized_for_fetch'])
 def test_bad_url(self):self.assertFalse(leads([f('医療法人test　総合病院')],[dict(R,portal_root='http://doctor.group.example/')]))
 def test_no_proof(self):self.assertFalse(leads([f('医療法人test　総合病院')],[dict(R,source_link_label='')]))
if __name__=='__main__':unittest.main()
