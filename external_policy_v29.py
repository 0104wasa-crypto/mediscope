"""V2.9 development-only external root authorization.
An exact, previously observed official edge must be freshly re-observed on a verified master page.
This does not certify a job or authorize another host.
"""
from urllib.parse import urlsplit
import re,unicodedata

APPROVED_EDGE=("hospital:1111126080700","https://saikazo.org","https://recruit.saikazo.org","採用情報")
def host(url):
    try:
        p=urlsplit(url)
        if p.scheme not in ("https","http") or p.username or p.password or p.port not in (None,80,443):return ""
        return (p.hostname or "").lower().removeprefix("www.")
    except ValueError:return ""
def approved_edge(fid,page,edge,denied):
    if (fid,page.get("url"),edge.get("url"),edge.get("link_label"))!=APPROVED_EDGE:return False
    if edge.get("from_url")!=page.get("url"):return False
    if page.get("root_provenance")!="master" or page.get("fallback_mode")!="none" or page.get("truncated") is not False:return False
    whole=page.get("identity",{}).get("whole_page",{})
    if not whole.get("name") or not (whole.get("phone") or whole.get("address")):return False
    src,dst=host(page["url"]),host(edge["url"])
    if not src or not dst or src==dst or src in denied or dst in denied:return False
    if not page.get("checked_at"):return False
    return any(x==edge for x in page.get("observed_links",[]))
def select_root(fid,pages,base,denied):
    if base.get("status") in ("blocked","error") or base.get("official_status")!="verified_name_match" or base.get("reason") in ("terms_not_checked","multiple_terms_manual_review"):return None
    for page in pages:
        for edge in page.get("observed_links",[]):
            if approved_edge(fid,page,edge,denied):
                return {k:edge[k] for k in ("from_url","url","link_label")}
    return None
PROFILE=re.compile(r"(?:医師|医員|医局)(?:の)?(?:ご|御)?紹介|医師一覧|担当医表|医師プロフィール")
def profile_only(label):
    s=unicodedata.normalize("NFKC",label)
    return bool(PROFILE.search(s) and not re.search(r"採用|募集|求人",s))
