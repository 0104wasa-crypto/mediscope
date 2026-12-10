"""Test the real existing policy-checked transport with mocked raw HTTP only.
No external site or DB calls; the checkpoint is closed and reopened between slices.
"""
import unittest,tempfile,time,gzip,hashlib,json,os
from email.message import Message
from unittest.mock import patch
from urllib.parse import urlsplit
from site_inventory_v38 import Inventory
from pilot_inventory_v38 import ExistingTransport,crawl_slice
import discover
import hospital_live_review as live
ROOT='https://hospital.example/'
F={'facility_id':'hospital:fixture','facility_type':'hospital','name':'架空総合病院','website':ROOT,'website_url_valid':True,'address':'東京都架空区架空1-2-3','phone':'03-1234-5678','prefecture':'東京都'}
HOME='<html><body><h1>架空総合病院</h1><p>東京都架空区架空1-2-3 電話 03-1234-5678</p><a href="/recruit/">医師募集</a><a href="/about/">病院案内</a><a href="https://other.example/jobs/">法人採用</a><a href="/contact/">問い合わせ</a></body></html>'
SITEMAP='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+ROOT+'hidden-doctor.html</loc></url></urlset>'
JOB='<html><body><h1>内科医師募集</h1><script type="application/ld+json">{"@type":"JobPosting","title":"内科医師","employmentType":"FULL_TIME"}</script><p>常勤医師を募集しています。</p></body></html>'
class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=os.path.join(self.tmp.name,'inventory.sqlite');self.inv=Inventory(self.path);self.calls=[];self.denied=set();self.writes=[]
        self.docs={'/robots.txt':(200,'text/plain','User-agent: *\nAllow: /\nSitemap: '+ROOT+'sitemap.xml\n'),'/':(200,'text/html',HOME),'/sitemap.xml':(200,'application/xml',SITEMAP),'/hidden-doctor.html':(200,'text/html',JOB),'/recruit/':(200,'text/html',JOB),'/about/':(200,'text/html','<html><body>病院案内</body></html>')}
    def tearDown(self):self.inv.close();self.tmp.cleanup()
    def raw(self,u):
        self.calls.append(u);p=urlsplit(u);self.assertEqual(p.hostname,'hospital.example')
        s,c,t=self.docs[p.path];h=Message();h['Content-Type']=c+'; charset=utf-8';return s,h,t.encode()
    def api(self,path,params=None,body=None):
        self.assertEqual(path,live.DENIED);self.assertIsNotNone(body);self.writes.append(body);return []
    def run_slice(self,n=12):
        with patch.object(discover,'raw_get',self.raw):
            t=ExistingTransport(self.api,self.denied,ROOT,time.monotonic()+90,F);crawl_slice(self.inv,F,t,max_documents=n);self.assertLessEqual(t.fetcher.requests,live.MAX_REQUESTS)
    def state(self,path):
        r=self.inv.db.execute('SELECT state FROM url WHERE url=?',(ROOT+path,)).fetchone();return r[0] if r else None
    def test_real_transport_resume(self):
        self.run_slice(1);self.assertEqual(self.state('sitemap.xml'),'captured');self.assertEqual(self.state('hidden-doctor.html'),'pending')
        self.inv.close();self.inv=Inventory(self.path);self.run_slice()
        self.assertEqual(self.state('hidden-doctor.html'),'captured');self.assertEqual(self.state('about/'),'captured');self.assertEqual(self.calls.count(ROOT+'sitemap.xml'),1)
        self.assertEqual(self.calls.count(ROOT+'robots.txt'),2);self.assertEqual(self.calls.count(ROOT),2);self.assertFalse(self.writes)
        self.assertNotIn(ROOT+'contact/',self.calls)
        for r in self.inv.db.execute('SELECT sha256,body_gzip FROM snapshot'):self.assertEqual(hashlib.sha256(gzip.decompress(r['body_gzip'])).hexdigest(),r['sha256'])
        self.assertGreaterEqual(self.inv.summary()['structured_job_objects'],1);self.assertFalse(self.inv.summary()['published'])
    def test_bad_robots(self):
        self.docs['/robots.txt']=(200,'text/html','<html>not robots</html>');self.run_slice();self.assertEqual(self.calls,[ROOT+'robots.txt']);self.assertEqual(self.inv.summary()['stopped_facilities'],1)
        self.run_slice();self.assertEqual(len(self.calls),1)
    def test_denied_document(self):
        self.docs['/robots.txt']=(200,'text/plain','User-agent: *\nDisallow: /sitemap.xml\nSitemap: '+ROOT+'sitemap.xml\n')
        self.run_slice();self.assertNotIn(ROOT+'sitemap.xml',self.calls);self.assertEqual(self.state('sitemap.xml'),'blocked');self.assertIn('hospital.example',self.denied)
    def test_http_denial(self):
        self.docs['/sitemap.xml']=(403,'text/plain','');self.run_slice();self.assertEqual(self.state('sitemap.xml'),'blocked');self.assertIn('hospital.example',self.denied)
    def test_terms_restriction(self):
        self.docs['/']=(200,'text/html',HOME.replace('</body>','<a href="/terms/">利用規約</a></body>'))
        self.docs['/terms/']=(200,'text/html','<html>スクレイピングは禁止します。</html>')
        self.run_slice();self.assertIn(ROOT+'terms/',self.calls);self.assertNotIn(ROOT+'sitemap.xml',self.calls);self.assertEqual(self.inv.summary()['snapshots'],0)
    def test_identity_mismatch(self):
        self.docs['/']=(200,'text/html','<html><h1>別施設</h1></html>');self.run_slice();self.assertEqual(self.inv.summary()['snapshots'],0);self.assertNotIn(ROOT+'sitemap.xml',self.calls)
if __name__=='__main__':unittest.main()
