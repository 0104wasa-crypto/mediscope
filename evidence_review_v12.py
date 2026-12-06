"""V1.2 conservative evidence review, no network or DB mutations."""
import re
import hospital_review as h

OTHER_ROLE = re.compile(r"看護師|准看護師|医療事務|受付スタッフ|薬剤師|理学療法士|作業療法士|臨床工学技士|臨床検査技師|放射線技師|看護助手|歯科医師|研修医|専攻医|介護職")
OTHER_HIRING = re.compile(r"募集|求人|採用")
PHYSICIAN = re.compile(r"医師|診察医|読影医|ドクター|医員")
ALIAS_HEADING = re.compile(r"^(?:(?:常勤|非常勤|スポット)\s*)?(?:ドクター|医員)\s*(?:募集(?:要項|中)?|採用(?:情報)?|求人(?:情報)?)(?:[：:]\s*)?$")
ROLE_BOUNDARY = re.compile(r"^(?:看護師|准看護師|受付|医療事務|SNS運用|広報|事務スタッフ|薬剤師|臨床検査技師|理学療法士).{0,30}(?:募集|採用|求人)")
TECHNICAL = re.compile(r"robots|HTTP |redirect|timeout|unavailable|blocked|terms_not_checked|non_html|error|denied", re.I)

def review_saved(row, pages, leads):
    """Classify the available evidence only; never infer no vacancy from missing blocks."""
    old = row.get("map_evidence_state")
    reason = row.get("discovery_reason") or ""
    matched = [p for p in pages if p.get("facility_name_match") and not p.get("refresh_retained")]
    blocks = [b for p in matched for b in p.get("blocks", [])]
    positive = [p for p in matched if (p.get("page_status") or p.get("status")) == "live_positive_candidate"
                and any(b.get("status") == "live_positive_candidate" and b.get("status_quote") for b in p.get("blocks", []))]
    closed = [p for p in matched if (p.get("page_status") or p.get("status")) == "historical_or_closed"
              and (p.get("closure_quotes") or p.get("historical_quotes") or p.get("deadline_expired_quotes"))]
    def result(status, why, proof=()):
        return dict(status=status, reason=why, evidence_urls=list(dict.fromkeys(p["url"] for p in proof if p.get("url"))))
    if old == "recent_positive_candidate":
        return result("physician_observed", "existing_positive_evidence", positive)
    if TECHNICAL.search(reason):
        return result("access_or_technical", reason)
    if positive:
        # Different pages can refer to the same vacancy; do not promote without
        # comparing identities and dates on a fresh review.
        return result("physician_possible", "positive_page_requires_job_identity_review", positive)
    if blocks:
        return result("physician_possible", "physician_block_needs_review", matched)
    alias_pages = [p for p in matched if any(ALIAS_HEADING.fullmatch(h.norm(q)) for q in p.get("recruitment_evidence", [])) or p.get("experimental_v12",{}).get("sections")]
    if alias_pages:
        return result("physician_possible", "physician_alias_or_section_evidence", alias_pages)
    if closed and not leads and len(matched)==len(pages) and all((p.get("page_status") or p.get("status")) == "historical_or_closed" for p in matched):
        return result("physician_history", "explicit_historical_or_closed_in_observed_scope", closed)
    if leads or len(matched)!=len(pages):
        return result("discovery_incomplete", "unresolved_links_or_facility_scope")
    if matched:
        other = []
        for p in matched:
            quotes = p.get("recruitment_evidence", [])
            if any(OTHER_ROLE.search(q) and OTHER_HIRING.search(q) for q in quotes) and not any(PHYSICIAN.search(OTHER_ROLE.sub("", q)) for q in quotes):
                other.append(p)
        if len(other)==len(matched):
            return result("other_roles_observed", "other_role_evidence_only_in_saved_scope", other)
        return result("role_unresolved", "recruitment_page_without_sufficient_role_evidence")
    if old=="no_evidence_in_scope":
        return result("no_evidence_in_scope", "existing_bounded_search_no_evidence")
    if old=="unknown_or_unavailable":
        return result("source_unavailable", reason or "source_unavailable")
    return result("discovery_incomplete", reason or "insufficient_saved_evidence")

def review_blocks(url, lines, year, scope):
    """Keep closure and active evidence local to individual physician sections.
    A repeated or generic anchor is ambiguous; retain conservative page-level review."""
    sections=[]
    for i,line in enumerate(lines):
        if not h.anchor(line):
            continue
        block=[line]
        for nxt in lines[i+1:i+9]:
            if h.anchor(nxt) or h.OTHER.search(h.norm(nxt)) or h.PROFILE.search(h.norm(nxt)):
                break
            block.append(nxt)
        p=h.review_page(url,block,year,scope)
        sections.append(dict(anchor=line, status=p["status"], blocks=p["blocks"],
                             closure_quotes=p["closure_quotes"],historical_quotes=p["historical_quotes"]))
    return sections

def review_live_page(url, text, all_text, facility_name, checked):
    """Experimental per-section evidence. No facility-level positive promotion."""
    from types import SimpleNamespace
    import hospital_live_review as live
    lines=h.source_lines(text)
    sections=[]
    for i,line in enumerate(lines):
        alias=bool(ALIAS_HEADING.fullmatch(h.norm(line)))
        if not h.anchor(line) and not alias:
            continue
        block=[line]
        for nxt in lines[i+1:i+9]:
            if h.anchor(nxt) or ALIAS_HEADING.fullmatch(h.norm(nxt)) or ROLE_BOUNDARY.search(h.norm(nxt)) or h.OTHER.search(h.norm(nxt)) or h.PROFILE.search(h.norm(nxt)):
                break
            block.append(nxt)
        # Use a normalized heading only internally; evidence preserves source text.
        normalized=[re.sub(r"ドクター|医員","医師",line,count=1) if alias else line]+block[1:]
        p=live.classify(url,SimpleNamespace(text="\n".join(normalized),all_text=all_text),facility_name,checked)
        if alias:
            for b in p["blocks"]:
                if b.get("anchor")==normalized[0]: b["anchor"]=line
                if b.get("status_quote")==normalized[0]: b["status_quote"]=line
            for key in ("closure_quotes","historical_quotes","deadline_expired_quotes"):
                p[key]=[line if q==normalized[0] else q for q in p[key]]
        sections.append({"anchor":line,"status":p["status"],"blocks":p["blocks"],
                         "closure_quotes":p["closure_quotes"],"historical_quotes":p["historical_quotes"],
                         "deadline_expired_quotes":p["deadline_expired_quotes"]})
    # Generic or duplicate anchors may refer to the same job; conflicting
    # section states must not be promoted automatically.
    states={s["status"] for s in sections}
    mixed="live_positive_candidate" in states and "historical_or_closed" in states
    distinct=False
    if mixed:
        def identity(s):
            a=h.norm(s["anchor"])
            return (tuple(sorted(set(h.SPECIALTIES.findall(a)))),tuple(sorted(set(h.TYPES.findall(a)))))
        positives=[identity(s) for s in sections if s["status"]=="live_positive_candidate"]
        closures=[identity(s) for s in sections if s["status"]=="historical_or_closed"]
        distinct=all(a[0] and b[0] and set(a[0]).isdisjoint(b[0]) for a in positives for b in closures)
    return {"sections":sections,"mixed_status":mixed,"distinct_specialty_hint":distinct,
            "verification":"experimental_requires_identity_and_cross_page_review"}
