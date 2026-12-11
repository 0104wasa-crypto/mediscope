import unittest,time
from email.message import Message
from unittest.mock import patch
import identity_recovery_v391 as old
from transport_recovery_v392 import fetcher_for
ROOT='http://www.example.org/'
TLS='https://www.example.org/'
BODY='<html><body><h1>架空病院</h1><p>医師募集</p></body></html>'
class Tests(unittest.TestCase):
    def setUp(self):self.calls=[];self.denied=set();self.writes=[]
    def api(self,path,params=None,body=None):
        self.assertEqual(path,old.live.DENIED);self.writes.append(body);return []
    def install(self,docs):
        def raw(u):
            self.calls.append(u)
            status,ctype,text,location=docs[u]
            h=Message();h['Content-Type']=ctype+'; charset=utf-8'
            if location:h['Location']=location
            return status,h,text.encode()
        return patch.object(old.discover,'raw_get',raw)
    def f(self,root=ROOT,fn=fetcher_for):return fn(self.api,self.denied,root,time.monotonic()+90)
    def docs(self):return {ROOT+'robots.txt':(301,'text/plain','',TLS+'robots.txt'),TLS+'robots.txt':(200,'text/plain','User-agent: *\nAllow: /\n',''),ROOT:(200,'text/html',BODY,'')}
    def test_old_bug(self):
        with self.install(self.docs()):
            with self.assertRaisesRegex(old.live.Deferred,'https_downgrade_review'):self.f(fn=old.fetcher_for).page(ROOT)
        self.assertEqual(self.calls,[ROOT+'robots.txt',TLS+'robots.txt'])
    def test_repaired_real_transport(self):
        with self.install(self.docs()):
            f=self.f();u,p=f.page(ROOT)
        self.assertEqual(u,ROOT);self.assertIn('医師募集',p.all_text)
        self.assertEqual(self.calls,[ROOT+'robots.txt',TLS+'robots.txt',ROOT]);self.assertEqual([x['kind'] for x in f.trace],['robots','robots','document'])
    def test_real_document_downgrade_blocked(self):
        d=self.docs();d[ROOT]=(301,'text/html','',TLS);d[TLS]=(301,'text/html','',ROOT)
        with self.install(d):
            with self.assertRaisesRegex(old.live.Deferred,'https_downgrade_review'):self.f().page(ROOT)
        self.assertEqual(self.calls.count(ROOT),1);self.assertEqual(self.calls[-1],TLS)
    def test_robot_downgrade_blocked(self):
        d=self.docs();d[TLS+'robots.txt']=(301,'text/plain','',ROOT+'robots.txt')
        with self.install(d):
            with self.assertRaisesRegex(old.live.Deferred,'https_downgrade_review'):self.f().page(ROOT)
        self.assertEqual(self.calls,[ROOT+'robots.txt',TLS+'robots.txt'])
    def test_robots_denied(self):
        d=self.docs();d[TLS+'robots.txt']=(200,'text/plain','User-agent: *\nDisallow: /\n','')
        with self.install(d):
            with self.assertRaises(PermissionError):self.f().page(ROOT)
        self.assertNotIn(ROOT,self.calls);self.assertTrue(self.writes)
    def test_robots_html(self):
        d=self.docs();d[TLS+'robots.txt']=(200,'text/html','<html>not robots</html>','')
        with self.install(d):
            with self.assertRaisesRegex(old.live.Deferred,'robots_unexpected_html'):self.f().page(ROOT)
        self.assertNotIn(ROOT,self.calls)
    def test_other_host(self):
        d=self.docs();d[ROOT]=(301,'text/html','','https://other.example.org/')
        with self.install(d):
            with self.assertRaises(old.live.Deferred):self.f().page(ROOT)
        self.assertEqual(self.calls,[ROOT+'robots.txt',TLS+'robots.txt',ROOT])
    def test_denied_no_retry(self):
        self.denied.add(old.live.host(ROOT))
        with self.install(self.docs()):
            with self.assertRaises(PermissionError):self.f().page(ROOT)
        self.assertEqual(self.calls,[])
    def test_secure_root_no_downgrade(self):
        d={TLS+'robots.txt':(200,'text/plain','User-agent: *\nAllow: /\n',''),TLS:(301,'text/html','',ROOT)}
        with self.install(d):
            with self.assertRaisesRegex(old.live.Deferred,'https_downgrade_review'):self.f(TLS).page(TLS)
        self.assertEqual(self.calls,[TLS+'robots.txt',TLS])
    def test_403_document(self):
        d=self.docs();d[ROOT]=(403,'text/html','','')
        with self.install(d):
            with self.assertRaises(PermissionError):self.f().page(ROOT)
        self.assertIn(old.live.host(ROOT),self.denied);self.assertTrue(self.writes)
if __name__=='__main__':unittest.main()
