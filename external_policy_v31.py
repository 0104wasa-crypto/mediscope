"""V3.1 reviewed recruitment navigation, development only.
Exact previously observed edges; never infer authority from host similarity.
Source must be freshly recaptured, verified and untruncated.
Navigation authorization does not certify workplace or open status.
"""
from urllib.parse import urlsplit
import re,unicodedata
from external_policy_v29 import host,profile_only,homepage_gate
from discovery_v27 import kind,PHYS,TRAIN,OTHER,NONJOB,FORM,GATE_PATH,RECRUIT,norm

# Reviewed against V3.0 captured observations, not guessed from reference URLs.
# One entry per facility; the directly observed physician-specific route is preferred.
ROUTES=(
 ("hospital:1211201361700","https://www.chibanishi-hp.or.jp/department/gastroenterology/recruit","https://recruit.chibanishi-hp.or.jp/doctor/","医師採用情報ページ"),
 ("hospital:1411409285900","https://souseikai.net/asao-hosp/index.html","https://recruit.souseikai.net/","採用情報"),
 ("clinic:1121125151400","https://omiyajibika.com/","https://keiyukai-saiyou.com/","採用について   Recruit"),
 ("clinic:1121126049100","https://mirai-clinic-toda.com/","https://recruit.sho-sei-kai.com/","採用情報"),
)
def reviewed_route(fid):
    matches=[x for x in ROUTES if x[0]==fid]
    if len(matches)!=1:return None
    _,source,dest,label=matches[0]
    return {"from_url":source,"url":dest,"link_label":label}

def usable_master(base):
    return bool(base and base.get("status") not in ("blocked","error","needs_official_url") and base.get("official_status")=="verified_name_match" and base.get("reason") not in ("terms_not_checked","multiple_terms_manual_review","homepage_facility_attribution_uncertain","upstream_application_error"))

def approved_edge(fid,page,edge,denied):
    route=reviewed_route(fid)
    if not route or any(edge.get(k)!=v for k,v in route.items()):return False
    if page.get("url")!=route["from_url"] or page.get("root_provenance")!="master" or page.get("fallback_mode")!="none" or page.get("truncated") is not False or not page.get("checked_at"):return False
    whole=page.get("identity",{}).get("whole_page",{})
    if not whole.get("name") or not (whole.get("phone") or whole.get("address")):return False
    src,dst=host(route["from_url"]),host(route["url"])
    if not src or not dst or src==dst or src in denied or dst in denied:return False
    return any(x==edge for x in page.get("observed_links",[]))

def select_root(fid,pages,base,denied):
    if not usable_master(base):return None
    for p in pages:
        for e in p.get("observed_links",[]):
            if approved_edge(fid,p,e,denied):return reviewed_route(fid)
    return None

def can_navigate_reviewed_root(fid,root,edge,pages,base,denied):
    fresh=select_root(fid,pages,base,denied)
    return fresh is not None and fresh==edge and root==fresh["url"]

# Navigation only, on a root already authorized above. Never create synthetic URLs.
# Generic links are admitted only when explicitly recruiting-related; doctor-section
# links are admitted only on the dedicated recruitment host, and never forms/PDFs.
EMP=re.compile(r"(?:常勤|非常勤|中途|キャリア)(?:医師|採用|募集)?$")
SPECIALTY=re.compile(r"^(?:[一-龯々ぁ-んァ-ヶー・]{0,24}(?:内科|外科|診療科|救急科|眼科|精神科|皮膚科|小児科|麻酔科|婦人科|泌尿器科|耳鼻咽喉科|放射線科|整形外科|病理診断科))(?:(?:医師)?(?:募集|採用|求人|募集要項))?$")
DOCTOR_PATH=re.compile(r"(?:^|/)(?:doctors?|physicians?|ishi)(?:/|$)",re.I)
def external_links(page,base,root,legacy,*,clean,valid,approved,is_form):
    if not host(root) or host(base)!=host(root):return []
    out={}
    for href,label in page.links:
        u=clean(base,href);label=norm(label)
        if not u or u==base or not valid(u) or host(u)!=host(root) or not approved(u,root) or is_form(u,label):continue
        path=norm(urlsplit(u).path); parent=norm(urlsplit(base).path); txt=label+" "+path
        if FORM.search(txt) or NONJOB.search(txt) or profile_only(label):continue
        if OTHER.search(txt) or TRAIN.search(txt):continue
        k=kind(u,label,base)
        physician=bool(PHYS.search(txt)) and (bool(RECRUIT.search(txt)) or bool(DOCTOR_PATH.search(path)) or label in ("医師","医師の方","医師採用","医師募集"))
        explicit_doctor_section=bool(DOCTOR_PATH.search(parent) and DOCTOR_PATH.search(path))
        if k=="physician" or physician:score=100
        elif explicit_doctor_section and (SPECIALTY.fullmatch(label) or EMP.fullmatch(label) or RECRUIT.search(label)):score=95
        elif k=="gateway":score=65
        elif EMP.fullmatch(label) and explicit_doctor_section:score=90
        else:continue
        item={"url":u,"from_url":base,"link_label":label[:200],"score":score}
        if u not in out or score>out[u]["score"]:out[u]=item
    return sorted(out.values(),key=lambda x:(-x["score"],x["url"]))
