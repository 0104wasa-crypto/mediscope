import unittest,tempfile,sqlite3,gzip,hashlib,json
from pathlib import Path
from discovery_review_v39 import *
F={'facility_id':'hospital:fixture','name':'架空病院','address':'東京都架空区1-2-3','website':'https://example.org/','prefecture':'東京都','facility_type':'hospital'}
ROOT=F['website'];REC=ROOT+'recruit/';AT='2026-12-10T12:00:00+00:00'
def page(url=REC,text='募集職種 | 医師',edges=()):
    return {'url':url,'checked_at':AT,'units':[{'kind':'table_row','text':text,'heading_path':[{'text':'採用情報'}]}],'observed_links':[{'url':u,'from_url':url,'link_label':l} for u,l in edges]}
def obs(pages=(),state='observed',reason=''):
    return {'facility':F,'pages':list(pages),'capture_status':state,'result':{'reason':reason}}
class Discovery(unittest.TestCase):
    def test_no_conditions_required(self):
        rows,fs,_=build([obs([page()])]);self.assertEqual(fs[0]['priority'],3);self.assertEqual(rows[0]['specialty_hint'],'');self.assertEqual(rows[0]['employment_hint'],'')
    def test_closed_kept(self):
        rows,fs,_=build([obs([page(text='医師募集は現在終了しております。')])]);self.assertEqual(fs[0]['priority'],3);self.assertFalse(rows[0]['verified_vacancy'])
    def test_external_not_fetched(self):
        rows,fs,_=build([obs([page(ROOT,'',[("https://corporate.example/recruit/doctor/",'医師採用')])])]);self.assertEqual(rows[0]['priority'],2);self.assertIn('未取得',rows[0]['source_acquisition']);self.assertIn('帰属要確認',rows[0]['source_scope'])
    def test_general_entry(self):self.assertEqual(classify_link(REC,'採用情報',ROOT)[0],1)
    def test_physician_link(self):self.assertEqual(classify_link(REC+'doctor/','医師',REC)[0],2)
    def test_specialty_pdf(self):self.assertEqual(classify_link(ROOT+'p.pdf','小児科常勤【急募】PDF',REC)[0],2)
    def test_dental_context(self):
        x=obs([page(text='医員を募集します。')]);x['facility']=dict(F,name='架空歯科大学附属病院');self.assertEqual(build([x])[1][0]['priority'],1)
    def test_dental_word(self):self.assertEqual(classify_text(REC,'地域の歯医者 採用情報','heading')[0],1)
    def test_no_application_attachment(self):self.assertEqual(classify_link(REC+'doctor/resume_2026.pdf','履歴書（指定様式）',REC)[0],0)
    def test_no_association_link(self):self.assertEqual(classify_link('https://www.youtube.com/channel/x','日本医師会公式 YouTube チャンネル',REC)[0],0)
    def test_no_staff_profile(self):self.assertEqual(classify_link(ROOT+'news/123','新任・非常勤医師のご紹介',ROOT)[0],0)
    def test_no_profile_path(self):self.assertEqual(classify_link(ROOT+'about/doctor/x','常勤医師',ROOT)[0],0)
    def test_no_patient_recruit(self):self.assertEqual(classify_link(ROOT+'news/123','患者様募集',ROOT)[0],0)
    def test_no_nurse(self):self.assertEqual(classify_link(REC+'nurse/','看護師募集',ROOT)[0],0)
    def test_no_dentist(self):self.assertEqual(classify_link(REC+'dentist/','歯科医師募集',ROOT)[0],0)
    def test_no_training(self):self.assertEqual(classify_link(REC+'resident/','専攻医募集',ROOT)[0],0)
    def test_no_assistant(self):self.assertEqual(classify_link(REC+'clerk/','医師事務作業補助者募集',ROOT)[0],0)
    def test_no_form(self):self.assertEqual(classify_link(REC+'apply/','医師応募フォーム',REC)[0],0)
    def test_no_workstyle(self):self.assertEqual(classify_link(ROOT+'workstyle.pdf','医師の働き方改革へのご協力',ROOT)[0],0)
    def test_no_fake_url(self):self.assertEqual(classify_link('javascript:alert(1)','医師募集',ROOT)[0],0)
    def test_do_not_join_pages(self):
        rows,fs,_=build([obs([page(ROOT,'医師数10名'),page(REC,'看護師募集')])]);self.assertLess(fs[0]['priority'],2)
    def test_third_party_separate(self):
        rows,fs,_=build([obs([page(ROOT,'',[('https://jp.indeed.com/cmp/x/jobs','採用情報')])])]);self.assertEqual(fs[0]['priority'],0);self.assertTrue(third_party(rows[0]['review_url']))
    def test_denied_unknown(self):
        rows,fs,_=build([obs([],state='not_retried',reason='denied_host_no_retry')]);self.assertFalse(rows);self.assertEqual(fs[0]['classification'],'調査不能・要確認');self.assertFalse(fs[0]['absence_proven'])
    def test_no_absence(self):self.assertFalse(build([obs([page(ROOT,'病院概要')])])[1][0]['absence_proven'])
    def test_weak_generic_no_physician(self):self.assertEqual(classify_text(REC,'採用情報','heading')[0],1)
    def test_literal_conditions(self):self.assertEqual(pair_hint('循環器内科医師（常勤）'),('循環器内科','常勤'));self.assertEqual(pair_hint('医師募集'),('',''))
    def test_duplicate_proofs(self):
        rows,fs,_=build([obs([page(ROOT,'',[(REC,'医師募集'),(REC,'医師募集')])])]);self.assertEqual(len(rows),1);self.assertEqual(len(rows[0]['proofs']),1)
    def test_html_hidden(self):
        h=TextHTML('<html><body><nav>医師募集</nav><script>医師募集</script><h1>看護師募集</h1><div hidden>医師募集</div></body></html>');self.assertFalse(any('医師募集' in u[1] for u in h.units))
    def test_metadata_drift(self):self.assertRaises(ValueError,build,[obs(),obs()])
    def test_hash(self):
        b=b'<h1>doctor</h1>';r={'body_gzip':gzip.compress(b),'sha256':hashlib.sha256(b).hexdigest()};self.assertEqual(verified_body(r),b);r['sha256']='bad';self.assertRaises(ValueError,verified_body,r)
    def test_csv_formula(self):self.assertEqual(safe_cell('=1+1'),"'=1+1")
    def test_still_review_only(self):
        rows,fs,_=build([obs([page(text='内科医師 常勤 急募')])]);self.assertTrue(all(r['recruitment_status']=='要確認' and r['auto_publish'] is False and r['verified_vacancy'] is False for r in rows+fs))
if __name__=='__main__':unittest.main()
