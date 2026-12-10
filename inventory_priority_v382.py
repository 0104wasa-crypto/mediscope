"""V3.8.2: improve order, never expand authorization or delete unvisited URLs."""
import re
from urllib.parse import urlsplit,unquote
from site_inventory_v38 import Inventory,norm
JOB_PATH=re.compile(r'(?:^|[/_-])(?:recruit(?:ment)?|adopt|career[s]?|employment|jobs?|saiyo[u]?|kyu[u]?jin|bosyu|boshu|requirements)(?:[/_.-]|$)',re.I)
JOB_LABEL=re.compile(r'採用(?:案内|情報|募集|要項|一覧)?|求人|募集(?:案内|情報|要項|一覧)?')
PHYS=re.compile(r'医師(?!事務|紹介|一覧)|医者|physician|doctor',re.I)
EMP=re.compile(r'非常勤|常勤')
SPECIALTY=re.compile(r'内科|外科|小児科|産婦人科|産科|婦人科|皮膚科|眼科|麻酔科|放射線科|精神科|リハビリテーション科|救急科|耳鼻咽喉科|泌尿器科|透析|健診|総合診療')
OTHER=re.compile(r'看護師|准看護|看護助手|薬剤師|介護福祉|ケアワーカー|医療事務|医師事務|総務事務|管理栄養|理学療法士|作業療法士|言語聴覚士|PT[・/・]OT|社会福祉士|リハビリスタッフ|臨床検査技師|歯科医師|研修医|専攻医',re.I)
PROFILE=re.compile(r'医師(?:の)?紹介|医師一覧|担当医|外来担当|診療案内|診療時間|インタビュー|職員の声|福利厚生|医師プロフィール|経歴|doctor(?:s)?/(?:department|employment|gender|profile|interview)(?:/|$)|(?:^|/)about/doctor(?:s)?(?:/|$)',re.I)
BACKGROUND=re.compile(r'更新しました|ページを更新|患者(?:様|さん)?募集|治験|モニター|見学会|面会|感染症|セミナー|予防接種')
ACTION=re.compile(r'(?:^|[/_-])(?:confirm|submit|send|input|ask|reserve|reservation|simulation)(?:[/_.-]|$)',re.I)
ACTION_LABEL=re.compile(r'お申込(?:み|み)?|お申し込(?:み|み)?|お問[い]?合[わ]?せ(?:フォーム)?$|予約する|メールを送る|送信する|個人情報入力|応募する')
def path(u):return unquote(urlsplit(u).path)
def edge_score(u,kind,label,source):
    p=path(u);s=path(source);l=norm(label)
    recruit_path=bool(JOB_PATH.search(p));source_job=bool(JOB_PATH.search(s))
    recruit_label=bool(JOB_LABEL.search(l) and not BACKGROUND.search(l))
    physician=bool(PHYS.search(l) or (recruit_path and re.search(r'(?:^|/)(?:doctor[s]?|physician|医師)(?:/|\.|$)',p,re.I)))
    specialty=bool(SPECIALTY.search(l));emp=bool(EMP.search(l))
    if kind=='sitemap':
        if re.search(r'(?:^|/)(?:sitemap|sitemap_index|page-sitemap)\.xml$',p,re.I):return 650
        if re.search(r'doctor|gender|category|tag|author|employment|department|archive',p,re.I):return 20
        return 400
    if kind=='pdf':
        if OTHER.search(l+' '+p) and not physician:return 15
        if source_job and ((physician and (emp or recruit_label)) or (specialty and emp)):return 1100
        if physician and recruit_label:return 980
        if source_job and re.search(r'募集要項|求人票',l):return 700
        return 5
    if PROFILE.search(p+' '+l) and not (recruit_label and physician and not PROFILE.search(l)):return 10
    if BACKGROUND.search(l):return 35 if recruit_path else 5
    if OTHER.search(l+' '+p) and not physician:return 30
    if physician and (recruit_path or recruit_label or source_job):return 1000
    if (recruit_path or source_job) and specialty and emp:return 950
    if recruit_label:return 900
    if recruit_path:return 800
    return 100 if not physician else 40

class RankedInventory(Inventory):
    def next(self,fid):
        if self.db.execute('SELECT stop_reason FROM facility WHERE id=?',(fid,)).fetchone()[0]:return None
        pending=self.db.execute("SELECT * FROM url WHERE fid=? AND state='pending' ORDER BY url",(fid,)).fetchall()
        # Existing policy gates remain; newly noticed form-like paths are review-only.
        # Scores are computed from recorded anchors, not invented URLs or reference jobs.
        labels={}
        for e in self.db.execute("SELECT e.url,e.label,e.source FROM edge e JOIN url u ON u.fid=e.fid AND u.url=e.url WHERE e.fid=? AND u.state='pending'",(fid,)):
            labels.setdefault(e['url'],[]).append((e['label'],e['source']))
        scored=[]
        for r in pending:
            u=r['url'];ls=labels.get(u,[('',u)])
            if ACTION.search(path(u)) or any(ACTION_LABEL.search(norm(l)) for l,s in ls):
                self.mark(fid,u,'manual_review','interaction_scope_review_v382');continue
            score=max(edge_score(u,r['kind'],l,s) for l,s in ls)
            scored.append((-score,u,r))
        return min(scored,key=lambda x:x[:2])[2] if scored else None

def main():
    import pilot_inventory_v381 as pilot
    pilot.Inventory=RankedInventory
    pilot.main()
if __name__=='__main__':main()
