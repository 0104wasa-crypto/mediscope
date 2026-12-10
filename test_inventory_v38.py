import unittest,tempfile,os,gzip,hashlib,json,sqlite3
from site_inventory_v38 import *
from pilot_inventory_v38 import crawl_slice,DeferredInventory
ROOT='https://hospital.example/'
F={'facility_id':'hospital:test','name':'架空病院','website':ROOT,'address':'架空区1-2-3'}
class Fake:
    def __init__(self,docs=None,deny=None,budget=100):self.n=0;self.calls=[];self.docs=docs or {};self.deny=deny;self.budget=budget
    def now(self):self.n+=1;return '2026-12-11T00:%02d:00+09:00'%self.n
    def preflight(self,root,f):
        t='<a href="/recruit/">求人</a><a href="/about/">病院案内</a><a href="/contact/">問い合わせ</a><a href="https://group.example/jobs/">法人採用</a>'
        return self.now(),'text/html',t.encode(),t,[(ROOT+'robots.txt',ROOT+'sitemap.xml')]
    def available(self):return len(self.calls)<self.budget
    def get(self,u,kind):
        self.calls.append(u)
        if u==self.deny:raise PermissionError('robots_disallow')
        v=self.docs.get(u, '<h1>架空病院</h1>')
        return self.now(),'application/xml' if kind=='sitemap' else 'application/pdf' if kind=='pdf' else 'text/html',v.encode(),v if kind=='html' else None
class Tests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.path=os.path.join(self.tmp.name,'state.sqlite');self.i=Inventory(self.path);self.i.add_facility(F)
    def tearDown(self):self.i.close();self.tmp.cleanup()
    def state(self,u):return self.i.db.execute('SELECT state FROM url WHERE url=?',(u,)).fetchone()[0]
    def test_all_links(self):
        t=Fake({ROOT+'sitemap.xml':'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+ROOT+'hidden-doctor.html</loc></url></urlset>'})
        crawl_slice(self.i,F,t);self.assertIn(ROOT+'about/',t.calls);self.assertIn(ROOT+'hidden-doctor.html',t.calls);self.assertEqual(self.state(ROOT+'contact/'),'interaction_review');self.assertEqual(self.state('https://group.example/jobs/'),'external_review')
    def test_resume(self):
        t=Fake({ROOT+'sitemap.xml':'<urlset><url><loc>'+ROOT+'hidden.html</loc></url></urlset>'},budget=1);crawl_slice(self.i,F,t,max_documents=1);self.assertEqual(t.calls,[ROOT+'sitemap.xml']);self.i.close();self.i=Inventory(self.path);t2=Fake();t2.n=20;crawl_slice(self.i,F,t2);self.assertNotIn(ROOT+'sitemap.xml',t2.calls);self.assertIn(ROOT+'hidden.html',t2.calls);self.assertIn(ROOT+'about/',t2.calls)
    def test_denied(self):
        t=Fake(deny=ROOT+'sitemap.xml');crawl_slice(self.i,F,t);self.assertEqual(len(t.calls),1);self.assertEqual(self.state(ROOT+'sitemap.xml'),'blocked');t2=Fake();crawl_slice(self.i,F,t2);self.assertFalse(t2.calls)
    def test_preflight_denial(self):
        t=Fake();t.preflight=lambda *a:(_ for _ in ()).throw(PermissionError('403'));crawl_slice(self.i,F,t);self.assertFalse(t.calls);self.assertEqual(self.i.summary()['stopped_facilities'],1)
    def test_pending_budget(self):
        t=Fake();t.get=lambda *a:(_ for _ in ()).throw(DeferredInventory('budget_before_request'));crawl_slice(self.i,F,t);self.assertEqual(self.state(ROOT+'sitemap.xml'),'pending')
    def test_crash(self):
        self.i.begin(F['facility_id'],ROOT);self.i.close();self.i=Inventory(self.path);self.assertEqual(self.state(ROOT),'interrupted_review')
    def test_drift(self):self.assertRaises(ValueError,self.i.add_facility,dict(F,name='異なる施設'))
    def test_raw_hash(self):
        b=b'<h1>hello</h1>';self.i.record(F['facility_id'],ROOT,'html','time','text/html',b,b.decode());r=self.i.db.execute('SELECT * FROM snapshot').fetchone();self.assertEqual(gzip.decompress(r['body_gzip']),b);self.assertEqual(r['sha256'],hashlib.sha256(b).hexdigest())
    def test_jsonld(self):
        t='<script type="application/ld+json">{"@graph":[{"@type":"JobPosting","title":"内科医師","employmentType":"FULL_TIME"},{"@type":"Organization"}]}</script>'
        self.i.record(F['facility_id'],ROOT,'html','time','text/html',t.encode(),t);r=json.loads(self.i.db.execute('SELECT record FROM structured').fetchone()[0]);self.assertEqual(r['raw_object']['title'],'内科医師');self.assertFalse(r['auto_publish']);self.assertFalse(r['verified_vacancy'])
    def test_xml_attack(self):self.assertRaises(ValueError,parse_sitemap,b'<!DOCTYPE x [<!ENTITY a "x">]><urlset/>')
    def test_sitemap_index(self):self.assertEqual(parse_sitemap(b'<sitemapindex><sitemap><loc>https://hospital.example/child.xml</loc></sitemap></sitemapindex>')[0][2],'sitemap')
    def test_robots(self):self.assertEqual(robots_sitemaps('User-agent: *\nSitemap: https://hospital.example/site.xml\n')[0][0],ROOT+'site.xml')
    def test_external(self):self.assertEqual(classify(ROOT,'https://other.example/'),'external_review')
    def test_different_origin(self):self.assertEqual(classify(ROOT,'http://hospital.example/'),'external_review')
    def test_form(self):self.assertEqual(classify(ROOT,ROOT+'apply/'),'interaction_review')
    def test_query(self):self.assertEqual(classify(ROOT,ROOT+'search?id=1'),'query_review')
    def test_scope(self):self.assertEqual(classify(ROOT+'hospital/a/',ROOT+'hospital/b/'),'outside_facility_path_review')
    def test_sitemap_path(self):self.assertEqual(classify(ROOT+'hospital/a/',ROOT+'sitemap.xml',kind='sitemap'),'pending')
    def test_pdf(self):
        self.i.add_edge(F['facility_id'],ROOT,'/job.pdf','医師募集','html','t');self.assertEqual(self.i.db.execute('SELECT kind FROM url WHERE url=?',(ROOT+'job.pdf',)).fetchone()[0],'pdf')
    def test_historical_never_auto(self):
        self.i.add_edge(F['facility_id'],ROOT,'/job','医師募集','html','old',historical=True);self.assertEqual(self.state(ROOT+'job'),'historical_review');self.i.add_edge(F['facility_id'],ROOT,'/job','医師募集','html','fresh');self.assertEqual(self.state(ROOT+'job'),'pending')
    def test_base(self):
        t='<base href="https://other.example/"><a href="job">求人</a>';self.i.record(F['facility_id'],ROOT,'html','t','text/html',t.encode(),t);self.assertEqual(self.i.summary()['url_states'],{'captured':1});self.assertEqual(self.i.summary()['issues'],1)
    def test_dedup(self):
        for n in range(3):self.i.add_edge(F['facility_id'],ROOT,'/job#section','求人','html','t');self.assertEqual(self.i.summary()['url_states']['pending'],2)
    def test_encoded_traversal(self):self.assertEqual(canonical(ROOT,'/%2e%2e/secret'),'')
    def test_xml_promotion(self):
        self.i.add_edge(F['facility_id'],ROOT,'/map.xml','XML','html','t');self.assertEqual(self.state(ROOT+'map.xml'),'xml_review');self.i.add_edge(F['facility_id'],ROOT+'robots.txt','/map.xml','robots Sitemap','sitemap','t2');self.assertEqual(self.state(ROOT+'map.xml'),'pending')
    def test_japanese_url(self):self.assertEqual(canonical(ROOT,'/採用'),ROOT+'%E6%8E%A1%E7%94%A8')
    def test_bad_xml(self):self.assertRaises(ValueError,parse_sitemap,b'<urlset>')
    def test_no_absence(self):self.assertFalse(self.i.summary()['absence_proven'])
if __name__=='__main__':unittest.main()
