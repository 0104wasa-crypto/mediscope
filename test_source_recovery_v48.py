import unittest
from source_recovery_v48 import classify,key,safe,Anchors
from directory_recovery_v48 import match
class Recovery(unittest.TestCase):
    def test_direct(self):
        self.assertEqual(classify('https://example.org/','https://example.org/recruit/doctor/','医師'), 'explicit_doctor_recruitment_link')
    def test_ambiguous(self):
        self.assertEqual(classify('https://example.org/','https://example.org/medical-personnel/doctor/','医師の方へ'),'ambiguous_doctor_navigation')
    def test_other(self):
        self.assertFalse(classify('https://example.org/','https://example.org/recruit/','歯科医師募集'))
        self.assertFalse(classify('https://example.org/','https://example.org/doctor/','医師紹介'))
    def test_academic(self):
        self.assertEqual(classify('https://example.org/recruit/','https://example.org/2026.pdf','医学科・内科学領域 講師 募集要項'),'clinical_academic_document_review')
        self.assertFalse(classify('https://example.org/recruit/','https://example.org/2026.pdf','看護学科 講師 募集要項'))
    def test_url(self):
        for u in ('https://example.org/recruit?token=abc','https://127.0.0.1/','https://a.internal/','https://example.org/#a','https://user@example.org/','https://career.m3.com/foo'):
            self.assertFalse(safe(u),u)
        self.assertTrue(safe('https://example.org/recruit/?job=doctor'))
        self.assertEqual(key('https://www.example.org/医師/'),key('https://example.org/%E5%8C%BB%E5%B8%AB'))
        self.assertNotEqual(key('https://example.org/a%2Fb'),key('https://example.org/a/b'))
    def test_anchor_parser(self):
        p=Anchors();p.feed('<a href="/doctor"><img alt="医師募集"></a>');self.assertEqual(p.links,[('/doctor','医師募集')]);p.feed('<base href="https://other.org/">');self.assertTrue(p.base)
    def test_exact_directory(self):
        r=dict(organization_id='jcho',name='架空病院',address='東京都架空区架空町1-2-3',official_root='https://a.jcho.go.jp/',source_url='https://www.jcho.go.jp/facility/',reviewed_at='2026-12-12')
        f=dict(facility_id='hospital:1',name='独立行政法人 地域医療機能推進機構 架空病院',address='東京都架空区架空町１丁目２－３番地',facility_type='hospital',website='http://old.example.org/')
        out=match([f],[r]);self.assertEqual(len(out),1);self.assertFalse(out[0]['authorized_for_fetch']);self.assertFalse(out[0]['auto_update'])
        self.assertEqual(match([dict(f,address=f['address'].replace('３','４'))],[r]),[])
        self.assertEqual(match([dict(f,name='架空病院')],[r]),[])
        self.assertEqual(match([f,dict(f,facility_id='hospital:2')],[r]),[])
        with self.assertRaises(ValueError):match([f],[dict(r,official_root='https://evil.example.org/')])
if __name__=='__main__':unittest.main()
