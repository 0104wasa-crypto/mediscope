"""Build a private portable map snapshot. Read-only API; never export secrets."""
import argparse,base64,hashlib,json,shutil,re,unicodedata,os
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
import discover
from filter_enrichment_v50 import enrich

ROOT=Path(__file__).resolve().parent
FIELDS="facility_id,name,facility_type,prefecture,address,website,website_url_valid,phone,phone_source_date,latitude,longitude,coordinate_valid,source_snapshot,specialty_labels,raw_specialty_labels,unresolved_labels,function_candidate_keys,specialty_source_date,quality_status,discovery_status,hospital_cached_status,hospital_live_status,last_checked_at,name_matched_homepage_url,homepage_status,hospital_homepage_candidate,map_evidence_state,discovery_reason"
LINK_FIELDS="facility_id,url,observed_at,link_status,page_status,page_evidence,source_layer,evidence_id"
JOB_FIELDS="facility_id,block_id,url,observed_at,link_status,evidence_state,anchor,status_quote,fields,agency_refusal_quotes,source_layer"
ASSETS={"leaflet.js":"20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=","leaflet.css":"p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="}

def read_all(api,table,fields,order,limit=200):
    offset=0
    while True:
        rows=api(table,{"select":fields,"order":order,"limit":limit,"offset":offset})
        if not isinstance(rows,list): raise RuntimeError("invalid API response: "+table)
        yield from rows
        if len(rows)<limit: break
        offset+=len(rows)

def safe_url(s):
    if not isinstance(s,str) or not s or len(s)>3000 or any(ord(c)<33 or c=="\\" for c in s): return None
    try:
        p=urlsplit(s)
        if p.scheme not in ("https","http") or not p.hostname or p.username is not None or p.password is not None or p.port not in (None,80,443): return None
        return s
    except ValueError: return None

def exact_job_labels(r,known):
    # Same conservative rules as physician_job_search_v086. Evaluate locally
    # once per block; avoid repeated correlated SQL scans during pagination.
    def values(key):
        return [unicodedata.normalize("NFKC",str(x.get("value") or "")).strip()
                for x in (r.get("fields") or {}).get(key,[])
                if isinstance(x,dict) and str(x.get("quote") or "").strip()]
    r["employment_labels"]=sorted(set(values("employment")) & {"常勤","非常勤","スポット"})
    r["job_specialty_labels"]=sorted(set(values("specialty")) & known)
    days=set()
    for s in values("weekday"):
        if re.fullmatch(r"(?:[月火水木金土日](?:曜日|曜)?[、,・ /]*)+",s):
            bare=re.sub(r"曜日|曜","",s)
            days.update(c+"曜" for c in "月火水木金土日" if c in bare)
    r["weekday_labels"]=sorted(days)
    return r

def collect(api):
    facilities=list(read_all(api,"facility_search_v086",FIELDS,"facility_id"))
    byid={f["facility_id"]:f for f in facilities}
    if len(facilities)!=25997 or len(byid)!=25997: raise RuntimeError("facility count mismatch")
    for f in facilities:
        for k in ("website","name_matched_homepage_url","hospital_homepage_candidate"):
            f[k]=safe_url(f.get(k))
        if not f.get("website_url_valid"): f["website"]=None
        f["links"]=[]; f["jobs"]=[]; f["leads"]=[]
    links=0; jobs=0; leads=0; unsafe=0
    seen=set()
    for r in read_all(api,"recruitment_links_v086",LINK_FIELDS,"facility_id,url"):
        fid=r.pop("facility_id")
        if fid not in byid or (fid,r["url"]) in seen: raise RuntimeError("invalid link reference")
        seen.add((fid,r["url"]))
        if not safe_url(r["url"]): unsafe+=1; continue
        byid[fid]["links"].append(r); links+=1
    seen=set()
    known={r["canonical_name"] for t in ("specialty_dictionary_v084","specialty_aliases_v084") for r in read_all(api,t,"canonical_name","canonical_name")}
    print("Facilities and recruitment links exported; collecting physician blocks",flush=True)
    for r in read_all(api,"physician_job_blocks_v086",JOB_FIELDS,"block_id",200):
        fid=r.pop("facility_id")
        if fid not in byid or r["block_id"] in seen: raise RuntimeError("invalid job reference")
        seen.add(r["block_id"])
        if not safe_url(r["url"]): unsafe+=1; continue
        byid[fid]["jobs"].append(exact_job_labels(r,known)); jobs+=1
    print("Physician blocks exported:",jobs,flush=True)
    seen=set()
    for r in read_all(api,"recruitment_manual_leads_v086","facility_id,url,reason,source_layer,observed_at","facility_id,url,source_layer,observed_at,reason",500):
        fid=r.pop("facility_id")
        if fid not in byid: raise RuntimeError("invalid lead reference")
        key=(fid,r["url"],r["source_layer"],r["reason"])
        if key in seen: continue
        seen.add(key)
        if not safe_url(r["url"]): unsafe+=1; continue
        byid[fid]["leads"].append(r); leads+=1
    coords=sum(bool(f["coordinate_valid"]) and isinstance(f["latitude"],(int,float)) and isinstance(f["longitude"],(int,float)) and -90<=f["latitude"]<=90 and -180<=f["longitude"]<=180 for f in facilities)
    if coords!=25330: raise RuntimeError("coordinate coverage mismatch")
    meta=dict(version="0.9.1",generated_at=datetime.now(timezone.utc).isoformat(),facilities=len(facilities),coordinates=coords,links=links,job_blocks=jobs,manual_leads=leads,unsafe_urls_excluded=unsafe)
    # Explicit opt-in for authorized private exports; never public shell data.
    if os.environ.get("MEDISCOPE_INCLUDE_V49")=="1":
        count=0
        for f in facilities: f["source_inventory"]=[]
        for r in read_all(api,"recruitment_sources_v49","facility_id,url,source_state,policy_state,last_seen_at,reviewed_at","facility_id,url"):
            f=byid.get(r["facility_id"])
            if f is None or r["source_state"]=="excluded" or not safe_url(r["url"]): continue
            f["source_inventory"].append({k:r.get(k) for k in ("url","source_state","policy_state","last_seen_at","reviewed_at")})
            count+=1
        meta["source_inventory_count"]=count
    if os.environ.get("MEDISCOPE_V50_DB")=="1":
        stations=[]
        ids=set()
        for r in read_all(api,"stations_v50","station_id,name,latitude,longitude,lines,operators,source_year","station_id",500):
            if r["station_id"] in ids or r["source_year"]!=2025 or not (20<=r["latitude"]<=46 and 120<=r["longitude"]<=155): raise RuntimeError("invalid station")
            ids.add(r["station_id"])
            stations.append(dict(id=r["station_id"],name=r["name"],lat=r["latitude"],lon=r["longitude"],lines=r["lines"],operators=r["operators"]))
        if len(stations)!=2422: raise RuntimeError("station count mismatch")
        seen=set();matched=0;exact=0;named=0;staff=0
        fields="facility_id,match_status,match_confidence,entity_name,entity_status,full_time_doctors,part_time_doctors,source_date,source_url,source_file"
        for r in read_all(api,"facility_enrichment_v50",fields,"facility_id",500):
            fid=r["facility_id"]
            if fid not in byid or fid in seen: raise RuntimeError("invalid enrichment facility")
            seen.add(fid);f=byid[fid]
            conf=r["match_confidence"]
            if conf not in ("exact","candidate","unmatched"): raise RuntimeError("invalid confidence")
            f["enrichment_confidence"]=conf
            if conf=="unmatched": continue
            f.update(entity_name=r["entity_name"],entity_status=r["entity_status"],entity_source_url=r["source_url"],entity_source_date=r["source_date"],full_time_doctors=r["full_time_doctors"],part_time_doctors=r["part_time_doctors"],enrichment_match_method=r["match_status"],enrichment_source_file=r["source_file"])
            matched+=1;exact+=conf=="exact";named+=bool(r["entity_name"]);staff+=r["part_time_doctors"] is not None
        if seen!=set(byid) or matched!=23114 or exact!=14521 or named!=13589 or staff!=11402: raise RuntimeError("enrichment coverage mismatch")
        meta.update(version="5.0",stations=stations,station_source="https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N02-2025.html",station_edition="2025",entity_data_loaded=True,entity_matched=matched,entity_named=named,enrichment_exact=exact,staff_data_loaded=True,staff_source_date="2026-12-01")
        return dict(meta=meta,facilities=facilities)
    return enrich(dict(meta=meta,facilities=facilities))

def json_script(value):
    # JSON in script element must not be able to terminate its enclosing tag.
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("&",r"\u0026").replace("<",r"\u003c").replace(">",r"\u003e").replace("\u2028",r"\u2028").replace("\u2029",r"\u2029")

def build(api,out):
    data=collect(api)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    for name,digest in ASSETS.items():
        url="https://unpkg.com/leaflet@1.9.4/dist/"+name
        with urlopen(url,timeout=35) as response:
            raw=response.read(1000000)
        if base64.b64encode(hashlib.sha256(raw).digest()).decode()!=digest: raise RuntimeError("dependency integrity mismatch "+name)
        (out/name).write_bytes(raw)
    # License is reproduced alongside distributed Leaflet assets.
    with urlopen("https://unpkg.com/leaflet@1.9.4/LICENSE",timeout=30) as response:
        (out/"LEAFLET-LICENSE.txt").write_bytes(response.read(100000))
    template=(ROOT/"map_ui/index.html").read_text(encoding="utf-8")
    if template.count("__MEDISCOPE_DATA__")!=1: raise RuntimeError("template marker mismatch")
    (out/"index.html").write_text(template.replace("__MEDISCOPE_DATA__",json_script(data)),encoding="utf-8")
    shutil.copyfile(ROOT/"map_ui/app.js",out/"app.js")
    (out/"summary.json").write_text(json.dumps(data["meta"],ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"README.txt").write_text("Mediscope v0.9.1 private snapshot\nZIPを展開し index.html をブラウザで開いてください。施設検索は端末内、背景地図はインターネット接続が必要です。スナップショットは自動更新されません。募集の継続は公式ページで確認してください。外部への再配布はしないでください。\n",encoding="utf-8")
    print("MAP_BUILD "+json.dumps(data["meta"],ensure_ascii=False),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",default="map_preview");a=p.parse_args();build(discover.api,a.output)
