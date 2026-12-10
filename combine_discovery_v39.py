"""Combine two disjoint review-only discovery cohorts. No reference labels or network."""
import argparse, csv, json
from pathlib import Path
from discovery_review_v39 import write_csv

def combine(folders,out):
    out=Path(out);out.mkdir(exist_ok=False)
    allrows=[];urlrows=[];ids=set()
    for folder in map(Path,folders):
        with (folder/'all_facilities.csv').open(encoding='utf-8-sig',newline='') as f:
            rs=list(csv.DictReader(f))
        for r in rs:
            if r['facility_id'] in ids:raise ValueError('cohort overlap')
            ids.add(r['facility_id'])
            if r['verified_vacancy']!='False' or r['auto_publish']!='False' or r['absence_proven']!='False' or r['recruitment_status']!='要確認':raise ValueError('unexpected promotion')
            r['priority']=int(r['priority']);allrows.append(r)
        with (folder/'muse_urls.csv').open(encoding='utf-8-sig',newline='') as f:
            urlrows.extend(csv.DictReader(f))
    if not allrows:raise ValueError('empty cohorts')
    allrows.sort(key=lambda r:(-r['priority'],r['facility_id']))
    urlrows.sort(key=lambda r:(-int(r['priority']),r['facility_id'],r['review_url']))
    for r in urlrows:
        if r['facility_id'] not in ids or r['verified_vacancy']!='False' or r['auto_publish']!='False' or r['recruitment_status']!='要確認':raise ValueError('invalid URL row')
    sets={'all_facilities':allrows,'muse_facilities':[r for r in allrows if r['priority']>0],'muse_high':[r for r in allrows if r['priority']>=2],'muse_unresolved':[r for r in allrows if not r['priority'] and r['capture_stop_reason']]}
    for k,rs in sets.items():write_csv(out/(k+'.csv'),rs,list(allrows[0]))
    write_csv(out/'muse_urls.csv',urlrows,list(urlrows[0]) if urlrows else ['facility_id','review_url'])
    summary={k:len(rs) for k,rs in sets.items()}
    summary.update(url_candidates=len(urlrows),published=False,live_requests=0,ai_calls=0)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--folders',nargs='+',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    print(json.dumps(combine(a.folders,a.out),ensure_ascii=False))
