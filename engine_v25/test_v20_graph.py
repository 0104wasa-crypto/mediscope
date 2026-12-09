import unittest,copy
from v20_graph import addr,address_match,graph,proposals
class GraphTests(unittest.TestCase):
 def fixture(self):
    f={'facility_id':'clinic:1','name':'架空病院','website':'https://example.org/','address':'東京都架空区一丁目1-2'}
    def page(pid,url,request,parent,identity=True,links=None):
        return dict(page_id=pid,url=url,requested_url=request,from_url=parent,root_url=f['website'],root_provenance='master',external_source_edge=None,checked_at='2026-12-09T00:00:00+00:00',identity={'whole_page':{'name':True,'address':identity,'phone':False}},identity_context=[],observed_links=links or [])
    p1=page('P01','https://example.org/index.html',f['website'],None,False,[{'from_url':'https://example.org/index.html','url':'https://example.org/recruit','link_label':'医師募集'}]);p2=page('P02','https://example.org/recruit.html','https://example.org/recruit',p1['url'],True)
    src={'source_id':'S01','page_id':'P02','evidence':[{'id':'E0001','text':'当院では医師を募集しています。'}]}
    a={'facility':f,'page_index':[p1,p2],'sources':[src]};o={'facility':f,'capture_status':'observed','pages':copy.deepcopy([p1,p2])}
    j={'tier':'review','status':'open_wording','scope_claim':'contextual_target','issues':['identity_chain_unverified'],'role_refs':['S01:E0001'],'status_refs':['S01:E0001'],'scope_refs':['S01:E0001'],'conflict_refs':[]}
    return a,o,{'complete':True,'jobs':[j]}
 def test_address(self):self.assertTrue(address_match('埼玉県熊谷市中西４‐５‐１',['〒360-8567 埼玉県熊谷市中西四丁目5番1号']))
 def test_wrong_number(self):self.assertFalse(address_match('埼玉県熊谷市中西4-5-1',['埼玉県熊谷市中西四丁目5番10号']))
 def test_city_only(self):self.assertFalse(address_match('東京都千代田区丸の内',['東京都千代田区丸の内']))
 def test_building(self):self.assertFalse(address_match('東京都千代田区丸の内1-2-3Aビル2階',['東京都千代田区丸の内1-2-3']))
 def test_redirect(self):
    a,o,v=self.fixture();self.assertEqual(graph(a,o)[0]['P02'],['P01','P02']);self.assertEqual(len(proposals(a,v,o)),1)
 def test_missing_edge(self):
    a,o,v=self.fixture();o['pages'][0]['observed_links']=[];self.assertEqual(proposals(a,v,o),[])
 def test_conflict(self):
    a,o,v=self.fixture();v['jobs'][0]['conflict_refs']=['S01:E0001'];self.assertFalse(proposals(a,v,o))
 def test_no_identity(self):
    a,o,v=self.fixture();a['page_index'][1]['identity']['whole_page']['address']=False;o['pages'][1]['identity']['whole_page']['address']=False;self.assertFalse(proposals(a,v,o))
 def test_incomplete(self):
    a,o,v=self.fixture();v['complete']=False;self.assertFalse(proposals(a,v,o))
 def test_not_auto_promoted(self):
    a,o,v=self.fixture();before=copy.deepcopy(v);proposals(a,v,o);self.assertEqual(before,v)
 def test_context_tamper(self):
    a,o,v=self.fixture();a['page_index'][0]['identity_context']=['改変'];self.assertRaises(ValueError,graph,a,o)
if __name__=='__main__':unittest.main()
