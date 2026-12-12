"""Shadow discovery from frozen V4.5 captures. Never accepts reference data."""
import argparse
import gzip
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, unquote

import integrated_capture_v41 as cap
from integrated_capture_v41 import live, dr, clinic, discover, canonical, scope, kind_of
from frontier_review_v44 import STOP, paths, edges, snapshot, eligible, FOLLOW_REASONS
from frontier_followup_v44 import fresh_edges
from identity_recovery_v391 import identity_evidence, IDENTITY_LINK, SKIP, name_aliases, keyname
from inventory_priority_v382 import OTHER, PROFILE, SPECIALTY
from pilot_v15 import blind_meta
from pilot_v33 import guarded_api
from role_review_v43 import Archive, load_records, read, write, require, digest, signal
from unified_v45 import FIELDS

MOVE = re.compile(r"ホームページ移転|新(?:公式)?サイト|移転先|新ホームページ|URL変更")
WORK = re.compile(r"勤務(?:地|場所|先|施設)|配属先|就業場所|募集施設|勤務地候補")
DETAIL = re.compile(r"募集要項|詳しくはこちら|詳細|常勤|職種一覧|採用一覧|求人一覧|次へ|joblist|guidelines", re.I)
PORTAL = re.compile(r"(^|[.-])(jobs?|recruit(?:ment)?|careers?|saiyou?)([.-]|$)", re.I)
SAFE_REASONS = FOLLOW_REASONS | {"request_budget"}


def document_exception(base, u, label):
    """Exact fresh anchors only. Never authorize another host or an inferred href."""
    a, b = urlsplit(base), urlsplit(u)
    if (b.scheme != "https" or a.netloc != b.netloc or a.scheme != b.scheme
            or not eligible(u, label) or "%25" in u.lower() or b.fragment
            or canonical(u, u) != u or not rank(u, label, True)):
        return ""
    plain = b._replace(query="").geturl()
    if not scope("https://" + b.netloc + "/", plain, kind_of(u), label):
        return ""
    if b.query:
        if (kind_of(u) == "html" and re.fullmatch(r"job=[a-zA-Z0-9_-]{1,80}", b.query)
                and scope(base, plain, "html", label)
                and (dr.physician(label) or SPECIALTY.search(label))):
            return "job"
        return ""
    if (kind_of(u) == "pdf" and dr.physician(label)
            and re.fullmatch(r"/(?:wordpress/)?wp-content/uploads/\d{4}/\d{2}/[^/]+\.pdf", b.path, re.I)):
        return "linked_pdf"
    # Same portal, explicitly linked tenant listing. Require workplace proof downstream.
    if (a.hostname == "job-gear.net" and re.fullmatch(r"/[a-z0-9_-]+/", a.path)
            and b.path.startswith(a.path.rstrip("/") + "2/")
            and b.path.lower().endswith(("/mdkyujin_d.htm", "/mlkyujin_l.htm"))):
        return "linked_listing"
    return ""


def tracking_entry(u, label):
    """A linked tenant homepage with only public campaign parameters."""
    p = urlsplit(u)
    return bool(
        p.scheme == "https" and p.netloc == "r4510.jp"
        and re.fullmatch(r"/[a-zA-Z0-9_-]{1,60}/", p.path)
        and re.fullmatch(r"utm_source=[a-zA-Z0-9_-]{1,60}&utm_medium=referral(?:&utm_campaign=[a-zA-Z0-9_-]{1,60})?", p.query)
        and dr.HIRING.search(dr.norm(label)) and eligible(u, label)
        and scope(u, p._replace(query="").geturl(), "html", label)
    )


def main_office_job(f, u, label, units, body):
    """Require agreement across link, physician section, title and job table."""
    city = re.match(r"([^市区町村]{1,12}[市区町村])", f["address"].removeprefix(f["prefecture"]))
    title = dr.norm(body).split(" | ", 1)
    if (not city or len(title) != 2 or not re.search(r"/doctor/(guidelines|jobs|recruit)/.+", urlsplit(u).path)
            or not any(title[1].startswith(n + "グループドクター採用サイト") for n in name_aliases(f["name"]))
            or "本院(" + city[1] + ")" not in dr.norm(label)):
        return None
    lines = [dr.norm(x["text"]) for x in units]
    if not {"応募資格", "給与", "雇用形態"} <= set(lines) or any(WORK.match(s) for s in lines):
        return None
    for line in lines[:4]:
        if (line == title[0] and line in dr.norm(label)
                and re.fullmatch(r"【(?:常勤|定期非常勤|非常勤)】[^()]{1,32}\(本院\)", line)
                and not OTHER.search(line)):
            return line, "本院(" + city[1] + ")"
    return None


def focus_routes(plans, previous, recovered, diagnostics):
    """Choose retries without access to reference URLs or labels."""
    statuses = {}
    blocked = set()
    for e in previous["events"]:
        fid = e["facility_id"]
        statuses.setdefault(fid, set()).add(e["result"])
        if STOP.search(e["result"]) or e["result"] in ("policy_quarantine", "master_changed_review"):
            blocked.add(fid)
    ready = {x["facility_id"] for x in diagnostics if "possible_match_recheck" in x["reason"]}
    selected = {}
    for fid, routes in plans.items():
        if fid in blocked or fid in recovered:
            continue
        ext = [x for x in routes if x["route"] == "external"
               and rank(x["chain"][-1], x["label"], False)]
        change = (fid in ready or "request_or_time_budget" in statuses.get(fid, set())
                  or any(tracking_entry(x["chain"][-1], x["label"]) for x in ext))
        if change and ext:
            selected[fid] = ext
    require(len(selected) <= 12, "targeted run limit")
    return selected


def rank(u, label, inside=False):
    text = dr.norm(label) + " " + dr.location(u)
    if (
        not eligible(u, label)
        or dr.BACKGROUND.search(text)
        or OTHER.search(text)
        or dr.OTHER.search(text)
        or PROFILE.search(text)
    ):
        return 0
    if inside and re.fullmatch(r"/[a-zA-Z0-9_-]+/job_\d+\.html", urlsplit(u).path) and not dr.physician(label):
        return 4 if SPECIALTY.search(label) else 0
    hiring = dr.HIRING.search(text) or (not inside and PORTAL.search(live.host(u)))
    if dr.physician(text) and (hiring or inside):
        return 5
    if inside and (SPECIALTY.search(label) or DETAIL.search(text) or kind_of(u) == "pdf" and hiring):
        return 4
    return 3 if hiring else 0


def allowed_root(u, label):
    return tracking_entry(u, label) or (
        u.startswith("https://")
        and eligible(u, label)
        and scope(u, u, kind_of(u), label)
        and "%25" not in u.lower()
    )


def plan(z, manifest, r):
    """Read only reachable, hash-bound official anchors. Never replay a stale edge."""
    f = r["facility"]
    root = f["website"]
    if (
        f["facility_id"] in SKIP
        or r["result"]["reason"] not in SAFE_REASONS
        or r.get("identity_strength") not in ("name_contact", "literal_name_only")
        or any(STOP.search(x["reason"]) for x in r.get("issues", []))
        or any(t["status"] in (401, 403, 429) for t in r.get("transport_trace", []))
    ):
        return []
    reachable = paths(r)
    visited = {s["url"] for s in r["snapshots"]}
    results = {}
    for p in r["pages"]:
        src = p["url"]
        if src not in reachable or p.get("links_truncated"):
            continue
        proof = snapshot(z, manifest, r, p)
        for e in edges(p):
            u, label = e["url"], e.get("link_label", "")
            external = live.host(root) != live.host(u)
            if external and MOVE.search(label) and allowed_root(u, label):
                reason = "migration_manual"
            elif u in visited or not rank(u, label, bool(dr.HIRING.search(dr.location(src)))):
                continue
            elif external:
                reason = "external" if allowed_root(u, label) else "external_manual"
            elif scope(root, u, kind_of(u), label):
                reason = "internal"
            else:
                continue
            results[src, u] = dict(
                facility_id=f["facility_id"],
                route=reason,
                chain=reachable[src] + [u],
                label=label,
                sha=proof["sha256"],
            )
    return list(results.values())


class Transport(cap.Transport):
    """Limit robots redirects to robots.txt. Capture migration hints without following."""

    def allow_query(self, u):
        return getattr(self, "approved_document", None) == u

    def document_scope(self, u, kind):
        return super().document_scope(u, kind) or (
            self.allow_query(u) and kind == kind_of(u)
        )

    def allowed(self, u):
        self.check_host = urlsplit(u).hostname
        return super().allowed(u)

    def raw(self, u):
        if self.robots_mode and (
            urlsplit(u).path != "/robots.txt" or urlsplit(u).hostname != self.check_host
        ):
            raise live.Deferred("robots_redirect_review")
        if "%25" in u.lower() or dr.third_party(u):
            raise live.Deferred("url_scope_review")
        status, headers, b = super().raw(u)
        if self.robots_mode and status == 200:
            # RobotFileParser treats wildcard syntax literally. Defer ambiguous rules.
            for line in b.decode("utf-8-sig").splitlines():
                value = line.partition("#")[0].strip()
                if re.match(r"(?i)disallow\s*:", value):
                    path = unquote(value.split(":", 1)[1].strip())
                    if "*" in path or "$" in path:
                        raise live.Deferred("robots_pattern_review")
        if self.robots_mode and status in (301, 302, 303, 307, 308):
            dest = canonical(u, headers.get("Location", ""))
            if not dest or urlsplit(dest).query or urlsplit(dest).hostname != self.check_host:
                raise live.Deferred("robots_redirect_review")
        if not self.robots_mode and status in (301, 302, 303, 307, 308):
            dest = canonical(u, headers.get("Location", ""))
            if dest and live.host(dest) != live.host(u) and allowed_root(dest, ""):
                self.trace[-1]["migration_manual"] = dest
        return status, headers, b


def address_without_prefecture(f, text):
    """Keep the entire municipality and lot number. Never strip building or room."""
    from structured_evidence_v13 import address_key
    pref = f.get("prefecture", "")
    addr = address_key(f.get("address", ""))
    if not pref or not addr.startswith(pref):
        return False
    # Compare the same full floor number, with or without a prefecture.
    local = re.sub(r"(?<=\d)[fF]$", "階", addr[len(pref):])
    normalized = re.sub(r"(?<=\d)[fF](?![a-zA-Z])", "階", address_key(text))
    if len(local) < 10 or not re.search(r"[市区町村].*\d", local):
        return False
    return bool(re.search(r"(?<![都道府県])" + re.escape(local) + r"(?![\d号室-])", normalized))


def verified_home(f, text):
    ev = identity_evidence(f, text)
    return ev["name"] and (ev["supported"] or address_without_prefecture(f, text))


def new_evidence(f, units, direct, body=""):
    """A linked recruitment site establishes page relevance, never a job placement."""
    rows = [dr.norm(x.get("text")) for x in units]
    aliases = name_aliases(f["name"])
    signals = []
    for j, row in enumerate(rows):
        if WORK.match(row):
            if WORK.fullmatch(row.rstrip(" :：|")):
                # Ignore only the explicit search widget, not a different job location.
                if rows[j+1:j+4] == ["雇用形態", "キーワード", "検索する"]:
                    continue
                value = rows[j+1] if j+1 < len(rows) else ""
            else:
                value = WORK.sub("", row, count=1).lstrip(" :|")
            m = re.fullmatch(r"【([^】]+)】\s*(.+)", value)
            if not (keyname(value) in aliases or
                    (m and keyname(m[1]) in aliases and (
                        identity_evidence(f, m[2])["address"] or address_without_prefecture(f, m[2])))):
                return ""
            signals.append("勤務地 " + value)
        elif re.match(r"^(施設名|採用施設)\s*[:|]", row):
            name = keyname(re.split(r"[:|]", row, maxsplit=1)[1])
            # A joined legal name may lose the prefix only with full name + address.
            ev = identity_evidence(f, body or " ".join(rows))
            full = keyname(f["name"])
            prefix = full[:-len(name)] if name else ""
            if name not in aliases and not (
                len(name) >= 4 and full.endswith(name) and re.fullmatch(
                    r"(?:社会|特定)?医療法人(?:社団|財団)?.{1,20}会", prefix)
                and ev["name"] and ev["address"]
            ):
                return ""
            if any(re.match(r"^(応募資格|勤務形態|募集状況|職種)\s*[:|]", s) for s in rows):
                signals.append(row)
            else:
                return ""
    if signals:
        return " | ".join(signals)[:450]
    if direct and len(rows) > 1:
        for row in rows:
            m = re.fullmatch(r"(.+?)の医師採用(?:WEB|公式)?サイト(?:を開設しました。?)?", row, re.I)
            if m and keyname(m[1]) in aliases and any(
                keyname(other).startswith(m[1] + "で") for other in rows
            ):
                return row
    return ""


def route_score(priority, u, label, external, depth, tail):
    # Advance short official paths to physician portals before generic menus.
    end = dr.location(tail[-1] if tail else u)
    if not tail and external and depth == 1 and priority >= 3:
        priority = max(priority, 5)
    if not tail and dr.physician(label) and (dr.HIRING.search(end) or "/doctor/" in end):
        priority = 6
    if tail and dr.physician(end):
        priority = max(priority, 5)
    if priority == 5 and dr.physician(dr.norm(label)):
        priority = 6
    if re.search(r"問診票|人間ドック|健診申込|questionnaire|/departments?/|/rehabilitation/", end, re.I) and not dr.physician(label):
        priority = 1
    return priority, int(external), -depth


def assess(f, u, units, external, direct=False, body=""):
    """Local workplace evidence only. An organization directory cannot bind a job."""
    quote = next(
        (
            x["text"]
            for x in units
            if dr.classify_text(
                u,
                x.get("text", ""),
                x.get("kind", "text"),
                " ".join(h.get("text", "") for h in x.get("heading_path", [])),
            )[0]
            == 3
        ),
        "",
    )
    if not quote:
        quote = next(iter(signal({"units": units})["doctor_role_quotes"]), "")
    if not quote:
        return "navigation", "", ""
    if external:
        evidence = new_evidence(f, units, direct, body)
        if evidence:
            return "doctor_body", quote, evidence
        if any(re.match(r"^(施設名|採用施設)\s*[:|]", dr.norm(x["text"])) for x in units):
            return "organization_only", quote, ""
    places = []
    for i, x in enumerate(units):
        s = dr.norm(x.get("text"))
        if WORK.match(s):
            if WORK.fullmatch(s.rstrip(" :：|")) and i + 1 < len(units):
                s += " " + dr.norm(units[i + 1]["text"])
            places.append(s)

    def match(s):
        ev = identity_evidence(f, s)
        place = keyname(WORK.sub("", s)).lstrip(":|・")
        return ev["address"] or place in name_aliases(f["name"])

    if places and any(len(s) > 240 or not match(s) for s in places):
        return "conflicting_workplace", quote, " | ".join(places)[:450]
    if external and not places:
        return "organization_only", quote, ""
    return "doctor_body", quote, " | ".join(places)[:450]


def explore(f, routes, api, denied, deadline, out):
    fid, root = f["facility_id"], f["website"]
    log, docs, transports, seen, queue = [], {}, {}, set(), {}
    approved = {}
    remaining = cap.RAW_LIMIT

    def event(u, result, **extra):
        log.append(dict(facility_id=fid, url=u, result=result, **extra))

    def get(base, u):
        nonlocal remaining
        if live.host(u) in denied:
            raise PermissionError("prior_denied")
        if u in docs:
            return docs[u]
        if base not in transports:
            transports[base] = Transport(api, denied, base, deadline)
        t = transports[base]
        t.requests = sum(len(x.trace) for x in transports.values())
        # Include network failures in the facility cap by stopping on any exception.
        kind = kind_of(u)
        t.approved_document = u if (base, u) in approved else None
        try:
            dest, at, _, body, text, page = t.fetch(u, kind)
        finally:
            t.approved_document = None
        if kind == "html":
            parser = cap.HTML(text)
            if parser.base_seen or parser.overflow:
                raise live.Deferred("terms_incomplete_links_review")
            t.terms_check(dest, page)
        raw = gzip.compress(body, mtime=0)
        remaining -= len(raw)
        if remaining < 0:
            raise live.Deferred("raw_storage_budget")
        sha = digest(body)
        path = out / "raw" / digest(fid.encode())[:24] / (sha + ".gz")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        units = (
            page.structure.units
            if kind == "html"
            else [dict(text=line, kind="text") for pdf in page for line in pdf["lines"]]
        )
        links = list(fresh_edges(dest, text)) if kind == "html" else []
        doc = dict(
            url=dest,
            at=at,
            sha=sha,
            links=links,
            units=units,
            body=page.all_text if kind == "html" else "",
            page_count=len(page) if kind == "pdf" else 1,
            raw=str(path.relative_to(out)),
        )
        docs[u] = docs[dest] = doc
        return doc

    reached = set()

    def run():
        start = get(root, canonical(root, root))
        if not verified_home(f, start["body"]):
            for v, l in [
                (v, l)
                for v, l in start["links"]
                if IDENTITY_LINK.fullmatch(dr.norm(l))
                and scope(root, v, "html", l)
                and kind_of(v) == "html"
            ][:2]:
                if verified_home(f, get(root, v)["body"]):
                    break
            else:
                raise live.Deferred("fresh_identity_review")
        for item in routes:
            if item["route"] not in ("external", "internal"):
                continue
            chain = item["chain"]
            if start["url"] != chain[0]:
                event(chain[0], "changed_root_review")
                continue
            # Replay through the priority queue so deep paths cannot exhaust
            # the budget before direct physician links are visited.
            enqueue(root, start, chain[1:], False, [start["url"]])

        while queue:
            key = max(queue, key=lambda k: queue[k][0])
            _, base, prev, label, tail, chain = queue.pop(key)
            u = key[1]
            if (base, u, tuple(tail)) in seen:
                continue
            seen.add((base, u, tuple(tail)))
            if (tail and tail[-1] in reached) or (not tail and u in reached):
                continue
            try:
                doc = get(base, u)
            except live.Deferred as exc:
                if str(exc) not in (
                    "HTTP 404",
                    "HTTP 410",
                    "redirect_scope_review",
                    "content_type_review",
                ):
                    raise
                event(u, str(exc))
                continue
            if tail:
                if doc["url"] == u:
                    enqueue(base, doc, tail, False, chain + [u])
                else:
                    event(u, "changed_source_review")
                continue
            reached.update((u, doc["url"]))
            status, quote, workplace = assess(
                f, doc["url"], doc["units"], base != root,
                live.host(prev["url"]) == live.host(root), doc["body"]
            )
            if status == "navigation" and base != root and kind_of(u) == "html":
                job = main_office_job(f, doc["url"], label, doc["units"], doc["body"])
                if job:
                    status, (quote, workplace) = "doctor_body", job
            if (
                kind_of(u) == "pdf"
                and base != root
                and doc.get("page_count", 1) > 1
                and status == "doctor_body"
            ):
                status = "multipage_workplace_review"
            event(
                doc["url"],
                status,
                chain=chain + [u],
                label=label,
                source=prev["url"],
                source_sha=prev["sha"],
                sha=doc["sha"],
                raw=doc["raw"],
                at=doc["at"],
                quote=quote,
                workplace=workplace,
                external=base != root,
            )
            if (len(chain) < 6 and status != "conflicting_workplace"
                    and approved.get((base, u)) not in ("job", "linked_pdf")):
                for v, l in doc["links"]:
                    if v not in chain and live.host(v) == live.host(base) and rank(v, l, True):
                        enqueue(base, doc, [v], True, chain + [doc["url"]], [(v, l)])

    def enqueue(base, prev, steps, inside, chain, links=None):
        u = steps[0]
        cross = live.host(base) != live.host(u)
        for v, l in links if links is not None else prev["links"]:
            if v != u:
                continue
            priority = rank(u, l, inside or bool(dr.HIRING.search(dr.location(prev["url"]))))
            if inside and not cross and kind_of(u) == "pdf" and dr.physician(l) and eligible(u, l) and not OTHER.search(l):
                priority = 5
            if len(steps) > 1:
                if cross or kind_of(u) != "html":
                    continue
                priority = 4
            if cross and not rank(u, l, False):
                continue
            if not priority and cross:
                priority = rank(u, l, False)
            if not priority:
                continue
            if cross:
                if base != root or not allowed_root(u, l) or MOVE.search(l):
                    continue
                target = u
                if tracking_entry(u, l):
                    approved[target, u] = "campaign"
            else:
                if not scope(base, u, kind_of(u), l):
                    exception = document_exception(base, u, l) if inside else ""
                    if not exception:
                        if inside and cap.public_lead(u) and not urlsplit(u).query:
                            event(u, "path_manual", source=prev["url"])
                        continue
                    approved[base, u] = exception
                target = base
            if live.host(u) in denied or "%25" in u.lower():
                continue
            key = (target, u, tuple(steps[1:]))
            score = route_score(priority, u, l, target != root, len(chain), steps[1:])
            if key not in queue or queue[key][0] < score:
                queue[key] = (score, target, prev, l, steps[1:], chain)
            return
        if not inside:
            event(u, "fresh_link_missing_or_unsafe")

    try:
        run()
    except (PermissionError, live.Deferred, ValueError, OSError) as exc:
        event(
            root,
            str(exc)[:150] if isinstance(exc, (PermissionError, live.Deferred)) else type(exc).__name__,
        )
        if STOP.search(str(exc)) or isinstance(exc, PermissionError):
            for t in transports.values():
                denied.add(live.host(t.root))
            for x in log:
                if x["result"] == "doctor_body":
                    x["result"] = "policy_quarantine"
    return log, [row for t in transports.values() for row in t.trace]


def combine(out, baseline, facilities, events):
    """Retain the V45 baseline, with explicit scope for newly attributed external documents."""
    best = {(r["facility_id"], dr.eval_key(r["review_url"])): r for r in baseline}
    require(len(best) == len(baseline), "duplicate baseline")
    for e in events:
        if e["result"] != "doctor_body":
            continue
        fid = e["facility_id"]
        k = fid, dr.eval_key(e["url"])
        best[k] = dict(
            facility_id=fid,
            name=facilities[fid]["name"],
            review_url=e["url"],
            source_url=e["source"],
            link_label=e["label"],
            evidence_quote=e["quote"],
            observed_at=e["at"],
            source_sha256=e["source_sha"],
            document_sha256=e["sha"],
            evidence_type="external_workplace_v46" if e["external"] else "internal_v46",
            review_tier="doctor_body",
            scope="external_workplace_review" if e["external"] else "facility_site_review",
            captured_document=True,
            source_proofs=json.dumps(e, ensure_ascii=False),
            verified_vacancy=False,
            auto_publish=False,
        )
    rows = list(best.values())
    summary = []
    for fid, f in facilities.items():
        urls = [
            r["review_url"]
            for r in rows
            if r["facility_id"] == fid
            and r["scope"] in ("facility_site_review", "external_workplace_review")
        ]
        summary.append(dict(f, v46_autonomous_count=len(urls), v46_urls=" | ".join(urls[:10])))
    write(out / "all_facilities.csv", summary, list(summary[0]))
    write(out / "muse_review_urls.csv", rows, FIELDS)


def run(checkpoint, baseline, out, online=False, prior=None):
    if online:
        require(os.getenv("V46_FREE_CONFIRMED") == "yes", "free quota required")
    out = Path(out)
    out.mkdir(exist_ok=False)
    with Archive(baseline) as z:
        fs = read(z, "all_facilities.csv")
        old = read(z, "muse_review_urls.csv")
    facilities = {f["facility_id"]: f for f in fs}
    with Archive(checkpoint) as z:
        manifest, records = load_records(z)
        require(len(fs) == len(facilities) and facilities.keys() == records.keys(), "cohort mismatch")
        for fid, r in records.items():
            require(blind_meta(facilities[fid]) == r["facility"], "checkpoint master drift")
        plans = {fid: plan(z, manifest, r) for fid, r in records.items()}
    require(
        all(
            r["facility_id"] in records and r["auto_publish"] == r["verified_vacancy"] == "False"
            for r in old
        ),
        "invalid baseline",
    )
    inventory = plans
    prior_denied = set()
    if prior:
        before = json.loads((Path(prior) / "audit.json").read_text(encoding="utf8"))
        require(before["published"] is False and len(fs) == 200, "invalid prior run")
        with Archive(baseline) as z:
            diagnostics = read(z, "diagnostics.csv")
            replay = json.loads(z.read("replay.json"))
        require(replay["audit_sha256"] == digest((Path(prior) / "audit.json").read_bytes()), "audit drift")
        recovered = {x["facility_id"] for x in old if x["scope"] == "external_workplace_review"}
        plans = focus_routes(plans, before, recovered, diagnostics)
        for fid, trace in before["traces"].items():
            stopped = any(e["facility_id"] == fid and STOP.search(e["result"]) for e in before["events"])
            prior_denied.update(live.host(t["url"]) for t in trace
                                if stopped or t["status"] in (401,403,429))
    migrations = [
        dict(
            facility_id=fid,
            website=r["facility"]["website"],
            reason=r["result"]["reason"],
            auto_update=False,
        )
        for fid, r in records.items()
        if re.search("redirect|gaierror|404", r["result"]["reason"])
    ]
    write(out / "migration_review.csv", migrations, ["facility_id", "website", "reason", "auto_update"])
    covered = {a["facility_id"] for a in old if a["scope"] == "facility_site_review"
               and a["review_tier"] in ("doctor_body", "doctor_navigation")}
    manual = []
    for fid, r in records.items():
        reason = r["result"]["reason"]
        f = r["facility"]
        rows = [a for a in inventory.get(fid, []) if a["route"].endswith("_manual")]
        if reason and reason not in SAFE_REASONS:
            rows.append({"route": "check_official_directory" if re.search(
                "gaierror|404|^redirect_scope_review", reason) else "policy_or_identity_review",
                "chain": [f["website"]]})
        if not inventory.get(fid) and not rows and fid not in covered:
            rows.append({"route": "no_verified_route", "chain": [f["website"]]})
        for route, target in sorted({(a["route"], a["chain"][-1]) for a in rows}):
            manual.append(dict(facility_id=fid, name=f["name"], website=f["website"],
                               reason=reason, route=route, candidate=target,
                               lookup=f["name"] + " " + f.get("address", "") + " 公式サイト",
                               auto_update=False))
    write(out / "manual_review.csv", manual,
          ["facility_id","name","website","reason","route","candidate","lookup","auto_update"])
    report = dict(
        checkpoint_sha=digest((Path(checkpoint) / "manifest.json").read_bytes()),
        planned=plans,
        stops={fid: r["result"]["reason"] for fid, r in records.items()},
        online=online,
        verified_vacancy=False,
        auto_publish=False,
    )
    (out / "plan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    events, traces = [], {}
    if online:
        # The only allowed database write is the existing safety deny list.
        api = guarded_api(discover.api)
        denied = clinic.denied_hosts(api)
        denied.update(prior_denied)
        denied.update(
            live.host(r["facility"]["website"])
            for r in records.values()
            if STOP.search(r["result"]["reason"])
            or any(STOP.search(i["reason"]) for i in r.get("issues", []))
        )
        denied.update(
            live.host(t["url"])
            for r in records.values()
            for t in r.get("transport_trace", [])
            if t["status"] in (401, 403, 429)
        )
        discover.UA = "MediscopePilot/1.6"
        deadline = time.monotonic() + (12 if prior else 35) * 60

        def order(item):
            fid, rs = item
            return (not any(r["route"] == "external" for r in rs), fid)

        for fid, routes in sorted(plans.items(), key=order):
            if not any(x["route"] in ("external", "internal") for x in routes):
                continue
            f = records[fid]["facility"]
            if live.host(f["website"]) in denied or time.monotonic() >= deadline - 45:
                events.append(dict(facility_id=fid, result="denied_or_time_stop"))
                continue
            now = api(
                "facilities",
                {
                    "select": "facility_id,name,address,website,prefecture,facility_type,phone,website_url_valid",
                    "facility_id": "eq." + fid,
                },
            )
            if len(now) != 1 or not now[0]["website_url_valid"] or blind_meta(now[0]) != f:
                events.append(dict(facility_id=fid, result="master_changed_review"))
                continue
            result, traces[fid] = explore(now[0], routes, api, denied, deadline, out)
            events.extend(result)
        # A policy stop on a shared portal quarantines all its additions in this run.
        for e in events:
            if e["result"] == "doctor_body" and any(live.host(u) in denied for u in e["chain"]):
                e["result"] = "policy_quarantine"
    redirects = [
        dict(facility_id=fid, source=t["url"], destination=t["migration_manual"],
             status=t["status"], auto_update=False)
        for fid, trace in traces.items() for t in trace if t.get("migration_manual")
    ]
    write(out / "redirect_review.csv", redirects,
          ["facility_id", "source", "destination", "status", "auto_update"])
    audit = dict(
        events=events,
        traces=traces,
        requests=sum(map(len, traces.values())),
        planned_facilities=sum(bool(rs) for rs in plans.values()),
        automatic_facilities=sum(any(a["route"] in ("internal","external") for a in rs)
                                 for rs in plans.values()),
        manual_facilities=len({x["facility_id"] for x in manual}),
        attempted=len(traces),
        published=False,
    )
    (out / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if online:
        combine(out, old, facilities, events)
    print({k: v for k, v in audit.items() if k not in ("events", "traces")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("checkpoint", "baseline", "out"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--prior")
    parser.add_argument("--online", action="store_true")
    run(**vars(parser.parse_args()))
