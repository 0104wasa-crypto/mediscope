"""V5.0 staging-only enrichment. No database writes and no network access."""
import csv,json,math,os,re,unicodedata,zipfile
from pathlib import Path
from collections import defaultdict
from datetime import date
from urllib.parse import urlsplit

STATION_SOURCE="https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N02-2025.html"
def normalize(value):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",str(value or ""))).translate(str.maketrans("−‐‑–—―","------"))
def station_points(geometry):
    t=geometry.get("type"); c=geometry.get("coordinates")
    if t=="LineString": return c
    if t=="MultiLineString": return [p for line in c for p in line]
    if t=="Point": return [c]
    raise ValueError("unexpected station geometry")
def load_stations(path):
    path=Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names=[n for n in z.namelist() if "station" in n.lower() and n.lower().endswith(".geojson")]
            utf=[n for n in names if "utf" in n.lower()]
            names=utf or names
            if len(names)!=1: raise ValueError("select one Station GeoJSON explicitly")
            obj=json.loads(z.read(names[0]).decode("utf-8-sig"))
    else: obj=json.loads(path.read_text(encoding="utf-8-sig"))
    if obj.get("type")!="FeatureCollection": raise ValueError("expected FeatureCollection")
    groups=defaultdict(list); codes=set()
    for f in obj["features"]:
        p=f["properties"]; code=str(p.get("N02_005c") or "").strip()
        group=str(p.get("N02_005g") or "").strip(); name=str(p.get("N02_005") or "").strip()
        if not code or not group or not name or code in codes: raise ValueError("missing/duplicate station code")
        codes.add(code); pts=station_points(f["geometry"])
        if not pts or not all(len(x)>=2 and math.isfinite(x[0]) and math.isfinite(x[1]) and 120<=x[0]<=155 and 20<=x[1]<=46 for x in pts): raise ValueError("invalid station coordinates")
        lon=sum(x[0] for x in pts)/len(pts);lat=sum(x[1] for x in pts)/len(pts)
        groups[group].append(dict(code=code,name=name,lat=lat,lon=lon,line=str(p.get("N02_003") or ""),operator=str(p.get("N02_004") or "")))
    rows=[]
    for gid, members in groups.items():
        if len({m["name"] for m in members})!=1: raise ValueError("conflicting group names")
        center=next((m for m in members if m["code"]==gid),None)
        if center is None: raise ValueError("station group representative missing")
        if not (34.5<=center["lat"]<=37.3 and 138.0<=center["lon"]<=141.5): continue
        rows.append(dict(id=gid,name=center["name"],lat=round(center["lat"],7),lon=round(center["lon"],7),lines=sorted({m["line"] for m in members if m["line"]}),operators=sorted({m["operator"] for m in members if m["operator"]})))
    return sorted(rows,key=lambda r:(r["name"],r["id"]))

def safe_source(s):
    p=urlsplit(s)
    return p.scheme=="https" and p.hostname in {"kouseikyoku.mhlw.go.jp","www.mhlw.go.jp","www.iryou.teikyouseido.mhlw.go.jp"} and not p.username and not p.password and p.port in (None,443)

def load_entities(path,facilities):
    """Accept reviewed, normalized official-source rows only, no individual owner names."""
    bykey=defaultdict(list)
    for f in facilities: bykey[(normalize(f["prefecture"]),normalize(f["name"]),normalize(f["address"]))].append(f)
    hits=defaultdict(list)
    with open(path,encoding="utf-8-sig",newline="") as fp:
        reader=csv.DictReader(fp)
        needed={"prefecture","facility_name","address","entity_name","entity_type","source_url","source_date"}
        if not needed.issubset(reader.fieldnames or []): raise ValueError("entity CSV header mismatch")
        for r in reader:
            key=tuple(normalize(r[k]) for k in ("prefecture","facility_name","address"))
            if not all(key) or len(bykey[key])!=1: continue
            if not safe_source(r["source_url"]): raise ValueError("unapproved entity source")
            date.fromisoformat(r["source_date"])
            kind=r["entity_type"]
            if kind not in ("legal_entity","individual"): continue
            name=r["entity_name"].strip() if kind=="legal_entity" else ""
            if kind=="legal_entity" and not name: continue
            hits[bykey[key][0]["facility_id"]].append((kind,name,r["source_url"],r["source_date"]))
    count=0
    for f in facilities:
        matches=hits[f["facility_id"]]
        pairs={(r[0],normalize(r[1])) for r in matches}
        f["entity_status"]="unknown"
        if len(pairs)>1: f["entity_status"]="ambiguous";continue
        if len(pairs)!=1: continue
        kind,name,url,day=max(matches,key=lambda r:r[3])
        f.update(entity_status=kind,entity_name=name,entity_source_url=url,entity_source_date=day)
        count+=1
    return count

def enrich(data,station_path=None,entity_path=None):
    # Prepared files produced from official sources by build_v50_data.py.
    prepared=os.environ.get("MEDISCOPE_V50_PREPARED_DIR")
    if prepared:
        root=Path(prepared)
        stations=json.loads((root/"stations_v50.json").read_text(encoding="utf-8"))
        ids=set()
        for r in stations:
            if r["id"] in ids or not (20<=r["lat"]<=46 and 120<=r["lon"]<=155): raise ValueError("invalid station master")
            ids.add(r["id"])
        byid={f["facility_id"]:f for f in data["facilities"]}
        seen=set();matched=0;exact=0
        with (root/"facility_enrichment_v50.csv").open(encoding="utf-8-sig",newline="") as fp:
            for r in csv.DictReader(fp):
                fid=r["facility_id"]
                if fid in seen or fid not in byid: raise ValueError("invalid facility enrichment ID")
                seen.add(fid);f=byid[fid]
                if r["prefecture"]!=f["prefecture"] or r["facility_type"]!=f["facility_type"]: raise ValueError("enrichment scope mismatch")
                conf=r["match_confidence"]
                if conf not in ("exact","candidate","unmatched"): raise ValueError("invalid match confidence")
                f["enrichment_confidence"]=conf
                if conf=="unmatched":continue
                if not safe_source(r["source_url"]):raise ValueError("invalid source")
                date.fromisoformat(r["source_date"])
                for k in ("full_time_doctors","part_time_doctors"):
                    raw=r[k];f[k]=int(raw) if raw else None
                    if f[k] is not None and f[k]<0:raise ValueError("negative doctor count")
                f.update(entity_name=r["entity_name"],entity_status=r["entity_status"],entity_source_url=r["source_url"],entity_source_date=r["source_date"],enrichment_match_method=r["match_status"],enrichment_source_file=r["source_file"])
                matched+=1;exact+=conf=="exact"
        if seen!=set(byid):raise ValueError("incomplete enrichment snapshot")
        data["meta"].update(stations=stations,station_source=STATION_SOURCE,station_edition="2025",entity_data_loaded=True,entity_matched=matched,enrichment_exact=exact,staff_data_loaded=True)
        return data
    station_path=station_path or os.environ.get("MEDISCOPE_STATION_FILE")
    entity_path=entity_path or os.environ.get("MEDISCOPE_ENTITY_FILE")
    stations=load_stations(station_path) if station_path else []
    n=load_entities(entity_path,data["facilities"]) if entity_path else 0
    data["meta"].update(stations=stations,station_source=STATION_SOURCE if stations else "",station_edition="2025" if stations else "",entity_matched=n,entity_data_loaded=bool(entity_path))
    return data
