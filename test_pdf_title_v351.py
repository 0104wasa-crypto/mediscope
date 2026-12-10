import unittest,copy
from pdf_title_v351 import extract

def fixture():return dict(facility_id='synthetic',url='https://example.org/job.pdf',checked_at='2026-12-10',pdf_sha256='a'*64,source_link={},layout_verified=False,auto_publish=False,pages=[dict(page=1,lines=['小児科 常勤医師 募集要項（急募）','募 集 職 種：小児科医師'])],candidates=[])
class Title(unittest.TestCase):
 def test_pair(self):r=extract(fixture());self.assertEqual([(x['specialty'],x['employment']) for x in r],[('小児科','常勤')]);self.assertFalse(r[0]['auto_publish']);self.assertEqual(r[0]['scope'],'workplace_review')
 def test_plain(self):d=fixture();d['pages'][0]['lines'][0]='小児科 常勤医師 募集要項';self.assertEqual(extract(d)[0]['status'],'pdf_requirements_review')
 def test_mismatch(self):d=fixture();d['pages'][0]['lines'][1]='募集職種：外科医師';self.assertFalse(extract(d))
 def test_multiple(self):d=fixture();d['pages'][0]['lines'].append('募集職種：外科医師');self.assertFalse(extract(d))
 def test_closed(self):d=fixture();d['pages'][0]['lines'].append('募集終了');self.assertFalse(extract(d))
 def test_training(self):d=fixture();d['pages'][0]['lines'].append('専攻医募集');self.assertFalse(extract(d))
 def test_other(self):d=fixture();d['pages'][0]['lines'].append('看護師募集');self.assertFalse(extract(d))
 def test_other_employment(self):d=fixture();d['pages'][0]['lines'].append('非常勤医師');self.assertFalse(extract(d))
 def test_cross_page(self):d=fixture();d['pages'].append(dict(page=2,lines=['募集職種：小児科医師']));self.assertFalse(extract(d))
 def test_duplicate(self):d=fixture();d['candidates']=[dict(specialty='小児科',employment='常勤')];self.assertFalse(extract(d))
 def test_no_role_field(self):d=fixture();d['pages'][0]['lines'].pop();self.assertFalse(extract(d))
 def test_no_columns(self):d=fixture();d['pages'][0]['lines'][0]='小児科     常勤医師 募集要項';self.assertFalse(extract(d))
if __name__=='__main__':unittest.main()
