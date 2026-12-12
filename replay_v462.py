"""Offline re-review of withheld external HTML, preserving the V4.6.1 acquisition set."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

import external_v46 as v


def raw_doc(root, fid, sha):
    folder = root / "raw" / v.digest(fid.encode())[:24]
    path = folder / (sha + ".gz")
    v.require(len(sha) == 64 and set(sha) <= set("0123456789abcdef"), "bad digest")
    with gzip.open(path, "rb") as fp:
        b = fp.read(v.cap.MAX_BODY + 1)
    v.require(len(b) <= v.cap.MAX_BODY and v.digest(b) == sha, "changed raw document")
    return b


def run(shadow, out):
    root, out = Path(shadow), Path(out)
    audit = json.loads((root / "audit.json").read_text(encoding="utf8"))
    v.require(audit["published"] is False, "published run")
    with v.Archive(root) as z:
        fs = v.read(z, "all_facilities.csv")
        old = v.read(z, "muse_review_urls.csv")
    master = {r["facility_id"]: r for r in fs}
    v.require(len(master) == len(fs), "duplicate facility")
    out.mkdir(exist_ok=False)
    events, diagnostics = [], []
    for e in audit["events"]:
        fid = e["facility_id"]
        f = master[fid]
        if e["result"] not in ("organization_only", "conflicting_workplace", "navigation"):
            continue
        if not e.get("external") or v.kind_of(e["url"]) != "html":
            continue
        if e["source"] == e["url"] or e["chain"][-1] != e["url"]:
            continue  # no promotions from self-links or redirects
        v.require(e["chain"][-2:] == [e["source"], e["url"]], "source mismatch")
        src = raw_doc(root, fid, e["source_sha"])
        b = raw_doc(root, fid, e["sha"])
        try:
            page = v.cap.StructuredPageV23(b.decode("utf-8-sig"))
        except UnicodeDecodeError:
            continue
        if e["result"] == "navigation":
            job = v.main_office_job(f, e["url"], e["label"], page.structure.units, page.all_text)
            if job:
                links = v.fresh_edges(e["source"], src.decode("utf-8-sig"))
                v.require((e["url"], e["label"]) in links, "unverified job label")
                events.append(dict(e, result="doctor_body", quote=job[0], workplace=job[1],
                                   prior_result=e["result"], source_run="v461"))
            continue
        proof = v.new_evidence(f, page.structure.units,
                               v.live.host(f["website"]) == v.live.host(e["source"]), page.all_text)
        if not proof or not e["quote"] or not v.dr.physician(e["quote"]):
            continue
        if v.dr.norm(e["quote"]) not in [v.dr.norm(x["text"]) for x in page.structure.units]:
            continue
        events.append(dict(e, result="doctor_body", workplace=proof,
                           prior_result=e["result"], source_run="v461"))
    for fid, trace in audit["traces"].items():
        reasons = {e["result"] for e in audit["events"] if e["facility_id"] == fid}
        if "fresh_identity_review" in reasons:
            flags = set()
            for p in (root / "raw" / v.digest(fid.encode())[:24]).glob("*.gz"):
                b = raw_doc(root, fid, p.stem)
                try:
                    body = v.cap.StructuredPageV23(b.decode("utf-8-sig")).all_text
                except UnicodeDecodeError:
                    flags.add("encoding_review")
                    continue
                ev = v.identity_evidence(master[fid], body)
                flags.update(k for k in ("name", "address") if ev[k])
                if v.verified_home(master[fid], body):
                    flags.add("possible_match_recheck")
            reason = "identity:" + ",".join(sorted(flags))
        elif "request_or_time_budget" in reasons:
            reason = "budget"
        else:
            continue
        diagnostics.append(dict(facility_id=fid, name=master[fid]["name"], reason=reason,
                                requests=len(trace), repeated=len(trace)-len({t["url"] for t in trace})))
    v.write(out / "diagnostics.csv", diagnostics, ["facility_id","name","reason","requests","repeated"])
    v.combine(out, old, master, events)
    summary = dict(changes=events, reasons=Counter(x["reason"] for x in diagnostics),
                   audit_sha256=v.digest((root / "audit.json").read_bytes()),
                   published=False, requests=0)
    (out / "replay.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
    print(len(events), summary["reasons"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--shadow", required=True)
    p.add_argument("--out", required=True)
    run(**vars(p.parse_args()))
