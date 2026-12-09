"""V2.4 portable, fail-closed evidence proof for an explicit single-job detail.
No reference labels, network or database writes. A proof supports observed
wording, not a verified vacancy. Unknown and alternatives stay in review.
"""
import re,unicodedata
from urllib.parse import urlsplit
from datetime import date,datetime
from zoneinfo import ZoneInfo

def norm(x):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",x or ""))
def host(x):
    return (urlsplit(x).hostname or "").lower().removeprefix("www.")
def addr(x):
    s=norm(x)
    def number(m):
        v=m[1]
        if "十" in v:
            a,b=v.split("十");n=(int("一二三四五六七八九".index(a))+1 if a else 1)*10+(int("一二三四五六七八九".index(b))+1 if b else 0)
        else:n="".join(str("〇一二三四五六七八九".index(c)) for c in v)
        return str(n)+m[2]
    s=re.sub(r"([〇一二三四五六七八九十]{1,3})(丁目|番地|番|号|階)",number,s)
    s=re.sub(r"^〒?\d{3}[-‐－]\d{4}","",s)
    s=re.sub(r"(?<=\d)(?:丁目|番地|番|号)(?=\d)","-",s)
    return re.sub(r"[-‐‑‒–—―−－]","-",s)
def names(f):
    original=unicodedata.normalize("NFKC",f["name"])
    vals={norm(original)}
    parts=original.split()
    if len(parts)>1 and re.search("法人|機構|組合",parts[0]):vals.add(norm(parts[-1]))
    return {v for v in vals if len(v)>=4}
EMP={"常勤","非常勤","定期非常勤","正社員","正職員"}
ROLE=re.compile(r"^医師(?:\((常勤|非常勤|定期非常勤|正社員|正職員)\))?$")
BAD=re.compile(r"歯科医師|研修医|専攻医|医師事務|医師補助|患者募集|加盟募集|開業支援")
CLOSE=re.compile(r"募集.{0,16}(?:終了|休止|停止|締切|締め切|していません|しておりません|行っておりません|ありません|なし)|受付終了|充足|採用予定なし|閉院|廃院|応募期限|募集期間|締切|締め切")
ASSIGN=re.compile(r"(?:勤務先|勤務地|就業場所|配属先).{0,35}(?:変更|未定|各院|複数|いずれか|全施設|他院)|転勤あり|派遣先")
OPEN=re.compile(r"募集(?:して|行って|を行って)(?:います|おります)|募集中|随時募集|募集いたします|ご応募ください|応募を受け付け|応募可能")
FORM=re.compile(r"(?:^|/)(?:ht_form|m_entry|d_entry|nc_entry|entry|apply|application|contact|inquiry|form)(?:[/._-]|$)",re.I)
FIELDS={"募集職種":"role","職種":"role","募集事業所":"site","勤務先":"site","勤務地":"address","勤務場所":"address","雇用形態":"employment","勤務形態":"employment"}
def checked(p):
    return datetime.fromisoformat(p["checked_at"]).astimezone(ZoneInfo("Asia/Tokyo")).date().isoformat()
def past(t,day):
    for m in re.finditer(r"(20\d{2})年(?:(\d{1,2})月(?:(\d{1,2})日)?)?(?:現在|時点)",t):
        d=date.fromisoformat(day)
        if (int(m[1]),int(m[2] or 12),int(m[3] or 31))<(d.year,d.month,d.day):return True
    # Ambiguous era dates are deliberately not accepted.
    return bool(re.search(r"(?:令和|平成|昭和).{0,15}(?:現在|時点)",t))
def path_to(obs,target):
    pages={p["url"]:p for p in obs["pages"]}
    if len(pages)!=len(obs["pages"]) or obs["result"].get("official_status")!="verified_name_match":return None
    chain=[];seen=set();p=target
    while p:
        u=p["url"]
        if u in seen or checked(p)!=checked(target):return None
        seen.add(u);chain.append(u)
        parent=p.get("from_url")
        if not parent and p.get("root_provenance")=="reviewed_external_link":
            edge=p.get("external_source_edge") or {}
            if edge.get("url")!=p.get("requested_url") or edge.get("url")!=p.get("root_url"):return None
            parent=edge.get("from_url")
            prev=pages.get(parent)
            if not prev or prev.get("root_provenance")!="master" or not prev.get("identity",{}).get("whole_page",{}).get("name"):return None
            if not any(x.get("from_url")==parent and x.get("url")==edge["url"] and x.get("link_label")==edge.get("link_label") for x in prev.get("observed_links",[])):return None
        if not parent:
            ident=p.get("identity",{}).get("whole_page",{})
            if p.get("root_provenance")!="master" or p.get("requested_url")!=obs["facility"]["website"] or not ident.get("name") or not (ident.get("phone") or ident.get("address")):return None
            return list(reversed(chain))
        prev=pages.get(parent)
        if not prev or not any(x.get("from_url")==parent and x.get("url")==p.get("requested_url") for x in prev.get("observed_links",[])):return None
        if prev.get("root_provenance")==p.get("root_provenance") and host(prev["url"])!=host(p["url"]):return None
        if prev.get("root_provenance")!=p.get("root_provenance") and not (prev.get("root_provenance")=="master" and p.get("root_provenance")=="reviewed_external_link" and not p.get("from_url")):return None
        p=prev
    return None

def literal_index(f,obs):
    if f["facility"]!=obs["facility"]:raise ValueError("facility metadata drift")
    pages={p["url"]:p for p in obs["pages"]};out={};source_ids=set();covered=set()
    if len(pages)!=len(obs["pages"]):raise ValueError("duplicate observed page")
    for s in f["sources"]:
        if s["source_id"] in source_ids:raise ValueError("duplicate source")
        source_ids.add(s["source_id"])
        p=pages[s["url"]]
        if checked(p)!=s["observation_date"]:raise ValueError("date drift")
        for e in s["evidence"]:
            i=e["source_index"]
            if not isinstance(i,int) or not 0<=i<len(p["units"]):raise ValueError("bad source offset")
            u=p["units"][i];ref=s["source_id"]+":"+e["id"]
            if ref in out or u["text"]!=e["text"] or u["kind"]!=e["unit_kind"]:raise ValueError("literal mismatch")
            out[ref]=(s,p,u,i);covered.add((p["url"],i))
    expected={(p["url"],i) for p in obs["pages"] for i in range(len(p["units"]))}
    if covered!=expected:raise ValueError("incomplete captured unit coverage")
    return out
def prove(f,answer,obs):
    """Process whole facility. Returns one record per answer job, no promotions
    on partial coverage, contradictions or missing field bindings."""
    idx=literal_index(f,obs);sources={s["source_id"] for s in f["sources"]}
    if answer["facility_id"]!=f["facility"]["facility_id"] or len(answer["reviewed_source_ids"])!=len(sources) or set(answer["reviewed_source_ids"])!=sources:raise ValueError("answer coverage")
    out=[]
    for j in answer["jobs"]:
        refs={}
        for k in ("role_refs","status_refs","scope_refs","field_refs","conflict_refs"):
            v=j[k]
            if len(v)!=len(set(v)) or not set(v)<=set(idx):raise ValueError("invalid references")
            refs[k]=set(v)
        proof=detail(f,j,obs,idx,refs)
        out.append({"proof":proof,"display":"explicit_detail_wording_review" if proof else "unchanged","auto_publish":False,"verified_vacancy":False})
    return out
def detail(f,j,obs,idx,refs):
    if j["status"] not in ("open_wording","conditional_open") or j["scope"]!="explicit_target" or refs["conflict_refs"]:return None
    if j.get("option_relation")!="single" or len(j.get("employment_options",[]))!=1:return None
    em=j["employment_options"][0]["value"]
    if em not in EMP or norm(j.get("employment"))!=em:return None
    if not j.get("workplace") or norm(j["workplace"]) not in names(f["facility"]):return None
    # Any facility-wide closure or explicit physician closure in the observation
    # is a conflict signal. Do not merge separate capture dates.
    if any(re.search(r"閉院(?:中|しました|しております)|廃院(?:しました|しております)|医師.{0,30}募集.{0,12}(?:終了|休止|停止|していません|しておりません)",norm(u["text"])) for p in obs["pages"] for u in p["units"]):return None
    role_urls={idx[r][1]["url"] for r in refs["role_refs"]}
    for url in sorted(role_urls):
        p=next(q for q in obs["pages"] if q["url"]==url)
        if p.get("root_provenance")!="reviewed_external_link" or not p.get("structure_integrity") or p.get("truncated") or p.get("fallback_mode")!="none" or FORM.search(urlsplit(url).path):continue
        chain=path_to(obs,p)
        if not chain:continue
        units=p["units"]; ns=names(f["facility"]);headings=[u for u in units if u["kind"]=="heading" and u.get("heading_path") and u["heading_path"][-1]["level"]==1]
        if len(headings)!=1:continue
        title=norm(headings[0]["text"])
        if not any(n in title for n in ns) or not re.search(r"医師|医員",title) or not re.search(r"求人|募集|採用",title) or BAD.search(title):continue
        if any(CLOSE.search(norm(u["text"])) or ASSIGN.search(norm(u["text"])) or past(norm(u["text"]),checked(p)) for u in units):continue
        # Exact adjacent label/value units in the same named requirements section.
        # Do not equate generic adjacent table rows with a DOM table.
        fields={};bad=False
        for i,u in enumerate(units[:-1]):
            k=FIELDS.get(norm(u["text"]))
            if not k:continue
            v=units[i+1];hp=u.get("heading_path",[])
            if u["kind"]!="text" or v["kind"]!="text" or not hp or hp!=v.get("heading_path") or not any(norm(h["text"])=="募集要項" for h in hp):bad=True;break
            if k in fields:bad=True;break
            fields[k]=(i,i+1,v["text"],hp)
        if bad or set(fields)!={"role","site","address","employment"} or len({str(x[3]) for x in fields.values()})!=1:continue
        if any(not units[x[0]].get("structure_integrity") or not units[x[1]].get("structure_integrity") for x in fields.values()):continue
        role=ROLE.fullmatch(norm(fields["role"][2]))
        if not role or (role[1] and role[1]!=em) or norm(fields["employment"][2])!=em:continue
        if norm(fields["site"][2]) not in ns:continue
        try:master=addr(f["facility"]["address"]);actual=addr(fields["address"][2])
        except (ValueError,TypeError):continue
        if len(master)<12 or not re.search(r"\d+-\d+",master) or master!=actual:continue
        def local(k):
            return {idx[r][3] for r in refs[k] if idx[r][1]["url"]==url}
        if fields["role"][1] not in local("role_refs") or not {fields["site"][0],fields["site"][1],fields["address"][0],fields["address"][1]}<=local("scope_refs") or fields["employment"][1] not in local("field_refs"):continue
        if not any(r in idx and idx[r][1]["url"]==url and idx[r][3]==fields["employment"][1] for r in j["employment_options"][0]["refs"]):continue
        # Specific job page application wording AND facility's own explicit
        # general physician recruitment wording; a generic apply button alone fails.
        local_open=[r for r in refs["status_refs"] if idx[r][1]["url"]==url and OPEN.search(norm(idx[r][2]["text"])) and not BAD.search(norm(idx[r][2]["text"]))]
        master_open=[r for r in refs["status_refs"] if idx[r][1].get("root_provenance")=="master" and idx[r][1]["url"] in chain and checked(idx[r][1])==checked(p) and any(n in norm(idx[r][2]["text"]) for n in ns) and "医師" in idx[r][2]["text"] and OPEN.search(norm(idx[r][2]["text"])) and not BAD.search(norm(idx[r][2]["text"])) and not CLOSE.search(norm(idx[r][2]["text"]))]
        master_open=[r for r in master_open if idx[r][1].get("fallback_mode")=="none" and not idx[r][1].get("truncated") and idx[r][0].get("source_order_verified") is not False and not past(norm(idx[r][2]["text"]),checked(p))]
        if not local_open or not master_open:continue
        return {"kind":"explicit_corporate_detail","url":url,"observed_date":checked(p),"chain":chain,"role":fields["role"][2],"workplace":fields["site"][2],"address":fields["address"][2],"employment":em,"specialty":None,"status_refs":sorted(local_open+master_open),"field_indices":{k:[v[0],v[1]] for k,v in fields.items()},"specialty_relation_verified":False,"auto_publish":False}
    return None
