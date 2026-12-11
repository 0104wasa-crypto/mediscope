"""Frozen new-facility discovery benchmark.
V3.5 bounded capture + V3.9 candidate export + V3.9.3 handoff triage.
Independent reviewer receives only master metadata, never predictions.
No reference input or vacancy publication.
"""
import argparse,collections,csv,hashlib,json,os,zipfile
from pathlib import Path
from pilot_v15 import blind_meta
import hospital_live_review as live
from discovery_review_v39 import build,write_csv,third_party
from triage_v393 import run as triage

PREFS=('東京都','神奈川県','埼玉県','千葉県')
COHORT=Path('validation/v40_holdout_cohort.json')

def load_rows():
    d=json.loads(COHORT.read_text(encoding='utf-8'));rows=d['facilities']
    excluded=set();hosts=set()
    for v in (17,19,25,28,30,33):
        old=json.loads(Path(f'validation/v{v}_holdout_cohort.json').read_text(encoding='utf-8'))
        excluded.update(old.get('excluded_prior_ids',[]));excluded.update(r['facility_id'] for r in old['facilities'])
        hosts.update(old.get('excluded_previous_master_hosts',[]));hosts.update(live.host(r['website']) for r in old['facilities'])
    ids={r['facility_id'] for r in rows};hs={live.host(r['website']) for r in rows}
    if len(rows)!=40 or len(ids)!=40 or len(hs)!=40 or '' in hs or ids&excluded or hs&hosts or not excluded<=set(d['excluded_prior_ids']) or not hosts<=set(d['excluded_previous_master_hosts']):raise ValueError('cohort overlap or drift')
    if collections.Counter((r['prefecture'],r['facility_type']) for r in rows)!={(p,k):5 for p in PREFS for k in ('hospital','clinic')}:raise ValueError('unbalanced cohort')
    return [blind_meta(r) for r in rows]

INSTRUCTIONS="""Mediscope V4.0 独立調査（新規40施設）
入力の施設を全件調査してください。施設ID、名称、住所、公式HPは保持。
Mediscopeの判定・候補URL・取得結果は見ない。公式HP、法人採用サイト、公式PDFなどを独立調査する。
今回は募集継続、診療科、雇用形態、給与、曜日は判定条件にしない。
一般医師の採用・求人・募集・採用条件等を示すページ（募集終了、過去求人、募集なしと明記された医師採用専用ページも含む）を確認する。研修医・専攻医のみ、歯科医師、他職種、医師紹介、診療案内、別施設のみの募集は対象外。
一般採用ページがあるだけでは医師採用関連ありにしない。法人共通採用は対象施設への関連を明示する根拠を記録する。未確定ならunknown。
施設単位 independent_facilities.csv：元の6列＋reference_status（doctor_recruitment_page_found / no_doctor_page_in_checked_scope / unknown）、evidence_urls（複数は | 区切り）、evidence_quotes、scope_notes、reviewed_at（JST）。
ページ単位 independent_pages.csv：facility_id,reference_url,page_kind（doctor_page / official_pdf / general_entry / organization_entry / excluded / unknown）,role_quote,facility_scope_quote,reviewed_at,notes。
doctor_page/official_pdf は対象施設の一般医師採用関連原文のあるページのみ。一般採用入口や法人入口は別記録。全ての陽性施設に少なくとも一つdoctor_page/official_pdfの根拠を記録。
確認できなかったことは不存在の証明ではない。アクセス制限、robots、規約を守る。調査不能・根拠不足はunknown。求人媒体・検索結果の見出しだけを根拠にしない。
40施設を追加・交換しない。全件の判定を固定するまでMediscope結果と比較しない。
"""

def independent(rows,out):
    out=Path(out);out.mkdir(exist_ok=False)
    fields=list(rows[0])
    write_csv(out/'facilities.csv',rows,fields)
    write_csv(out/'independent_facilities_template.csv',rows,fields+['reference_status','evidence_urls','evidence_quotes','scope_notes','reviewed_at'])
    write_csv(out/'independent_pages_template.csv',[],['facility_id','reference_url','page_kind','role_quote','facility_scope_quote','reviewed_at','notes'])
    (out/'instructions.txt').write_text(INSTRUCTIONS,encoding='utf-8')
    (out/'cohort_sha256.txt').write_text(hashlib.sha256(COHORT.read_bytes()).hexdigest()+'\n',encoding='utf-8')

def export(obs,out):
    out=Path(out);out.mkdir(exist_ok=False)
    urls,fs,issues=build(obs)
    urls=[u for u in urls if not third_party(u['review_url'])]
    write_csv(out/'all_facilities.csv',fs,list(fs[0]))
    write_csv(out/'muse_urls.csv',urls,list(urls[0]) if urls else ['facility_id','review_url','priority','proofs','verified_vacancy','auto_publish','recruitment_status'])
    (out/'url_evidence.json').write_text(json.dumps(urls,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'issues.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding='utf-8')
    # Reuse exact frozen triage adapter with its expected archive layout.
    zpath=out/'triage_input.zip'
    with zipfile.ZipFile(zpath,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for n in ('all_facilities.csv','muse_urls.csv'):z.write(out/n,'v392_live/'+n)
    triage(zpath,out/'handoff')
    return json.loads((out/'handoff/summary.json').read_text())

def main():
    p=argparse.ArgumentParser();p.add_argument('--prepare-only',action='store_true');a=p.parse_args()
    rows=load_rows();independent(rows,'v40_independent')
    if a.prepare_only:
        print(json.dumps(dict(facilities=len(rows),published=False,live_requests=0)));return
    if os.getenv('V40_FREE_CONFIRMED')!='yes':p.error('confirm free allowance')
    import pilot_v25 as v25,pilot_v27 as v27,capture_v35
    from pilot_v33 import capture_all
    v27.install();capture_v35.ALLOW_GENERIC=True;v25.discover.UA='MediscopePilot/1.6'
    obs=capture_all(v25.discover.api,rows,Path('v40_capture'),35,capture=capture_v35.capture)
    print(json.dumps(export(obs,'v40_prediction'),ensure_ascii=False))
if __name__=='__main__':main()
