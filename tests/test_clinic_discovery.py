import unittest
from unittest.mock import patch
from datetime import datetime,timezone
import discover
import clinic_discovery as c
import hospital_live_review as live

ROOT="https://example.org/"
URL=ROOT+"recruit"
NOW=datetime(2026,12,5,tzinfo=timezone.utc)
NAME="テストクリニック"
def page(html): return discover.Page("<html><body>"+html+"</body></html>")
def queue():
    return {"facility_id":"clinic:1","input_url":ROOT,"priority":1,"queue_order":1,"prefecture":"東京都","facilities":{"facility_id":"clinic:1","facility_type":"clinic","name":NAME,"website":ROOT,"website_url_valid":True}}
class FakeFetcher:
    def __init__(self,docs): self.docs=docs; self.requests=0; self.visits=[]
    def page(self,u):
        self.requests+=1; self.visits.append(u)
        v=self.docs[u]
        if isinstance(v,Exception): raise v
        return u,v
    def stop_host(self,u,reason): raise PermissionError(reason)
def run(docs,denied=None):
    fetch=FakeFetcher(docs)
    r=c.process(None,queue(),denied or set(),float("inf"),fetcher=lambda *args:fetch)
    return r,fetch
class ClinicTests(unittest.TestCase):
    def test_verified_recruitment_page_other_role(self):
        r,f=run({ROOT:page(NAME+'<a href="/recruit">採用情報</a>'),URL:page(NAME+"<h1>採用情報</h1><p>看護師募集</p>")})
        self.assertEqual(r["official_status"],"verified_name_match")
        self.assertEqual(r["status"],"recruitment_found")
        self.assertEqual(r["recruitment_pages"][0]["url"],URL)
        self.assertEqual(r["recruitment_pages"][0]["blocks"],[])
    def test_physician_recruitment(self):
        r,f=run({ROOT:page(NAME+'<a href="/recruit">医師募集</a>'),URL:page(NAME+"<h1>医師募集</h1><p>非常勤医師を募集しています。</p><p>勤務曜日：土曜日</p>")})
        self.assertEqual(r["status"],"doctor_candidate")
        self.assertTrue(r["recruitment_pages"][0]["blocks"])
    def test_link_not_verified_by_path(self):
        r,f=run({ROOT:page(NAME+'<a href="/recruit">採用情報</a>'),URL:page(NAME+"<p>診療時間</p>")})
        self.assertEqual(r["status"],"manual_review")
        self.assertEqual(r["recruitment_pages"],[])
        self.assertEqual(r["manual_leads"][0]["reason"],"recruitment_text_not_confirmed")
    def test_homepage_name_missing(self):
        r,f=run({ROOT:page("別の診療所"+'<a href="/recruit">採用情報</a>')})
        self.assertEqual(r["status"],"manual_review")
        self.assertIsNone(r["official_url"])
        self.assertEqual(f.visits,[ROOT])
    def test_group_scope_uncertain(self):
        r,f=run({ROOT:page(NAME+'<a href="/recruit">採用情報</a>'),URL:page("別の診療所<h1>医師募集</h1><p>医師を募集しています。</p>")})
        self.assertEqual(r["status"],"manual_review")
        self.assertEqual(r["recruitment_pages"][0]["scope"],"facility_or_group_unverified")
    def test_external_and_pdf_manual(self):
        r,f=run({ROOT:page(NAME+'<a href="https://external.org/jobs">採用情報</a><a href="/recruit.pdf">募集要項</a>')})
        self.assertEqual(r["status"],"manual_review")
        self.assertEqual(f.visits,[ROOT])
        self.assertEqual(len(r["manual_leads"]),2)
    def test_previous_denial(self):
        r,f=run({},{"example.org"})
        self.assertEqual(r["status"],"blocked")
        self.assertEqual(r["requests"],0)
    def test_terms_restriction(self):
        r,f=run({ROOT:page(NAME+'<a href="/terms">利用規約</a><a href="/recruit">採用情報</a>'),ROOT+"terms":page("自動的なアクセスは禁止します")})
        self.assertEqual(r["status"],"blocked")
        self.assertNotIn(URL,f.visits)
    def test_no_patient_recruitment(self):
        r,f=run({ROOT:page(NAME+'<p>患者様募集</p><a href="/recruit">治験参加者募集</a>')})
        self.assertEqual(r["status"],"not_found")
        self.assertEqual(f.visits,[ROOT])
    def test_missing_master_url(self):
        q=queue(); q["input_url"]=None
        r=c.process(None,q,set(),float("inf"))
        self.assertEqual(r["status"],"needs_official_url")
        self.assertEqual(r["requests"],0)
    def test_pending_filters(self):
        calls=[]
        def api(t,p): calls.append(p); return [queue()]
        self.assertEqual(len(c.pending(api,25,1,"神奈川県")),1)
        self.assertEqual(calls[0]["status"],"eq.pending")
        self.assertEqual(calls[0]["priority"],"eq.1")
        self.assertEqual(calls[0]["prefecture"],"eq.神奈川県")
    def test_resumable_checkpoint(self):
        q=queue(); writes=[]
        def api(t,p,body=None):
            if body: writes.extend(body)
            elif t==c.TABLE: return [q]
            else: return []
        def processor(*args):
            return {"facility_id":"clinic:1","status":"not_found","requests":1}
        with patch.object(c,"denied_hosts",return_value=set()):
            summary,rows=c.run(api,25,1,"all",30,"batch",processor,lambda:0)
        self.assertEqual(summary["saved"],1)
        self.assertEqual(writes[0]["batch_id"],"batch")
        self.assertEqual({k:writes[0][k] for k in ("priority","prefecture","queue_order","input_url")},{k:q[k] for k in ("priority","prefecture","queue_order","input_url")})
    def test_deadline_keeps_pending(self):
        q=queue(); writes=[]; ticks=iter([0,0,2000])
        def api(t,p,body=None):
            if body: writes.extend(body)
            else: return [q]
        def processor(*args): return {"facility_id":"clinic:1","status":"manual_review","requests":1}
        with patch.object(c,"denied_hosts",return_value=set()):
            summary,rows=c.run(api,25,1,"all",30,"batch",processor,lambda:next(ticks))
        self.assertEqual(summary["saved"],0)
        self.assertEqual(writes,[])

    def test_db_write_round_trip(self):
        row={"facility_id":"clinic:1","priority":1,"queue_order":1,"prefecture":"東京都","input_url":ROOT,"status":"pending","checked_at":None}
        writes=[]
        def api(t,p,body=None):
            if body:
                self.assertEqual(body,[row])
                writes.extend(body)
            else: return [dict(row)]
        c.check_db_write(api)
        self.assertEqual(writes,[row])
