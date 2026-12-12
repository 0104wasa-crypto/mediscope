"""Offline paired evaluation. No discovery imports or live actions."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

from evaluate_v45 import csvrows, evaluate, getfile, need, save, sha


def encode_path(url):
    # Encode literal Unicode only. Do not decode escapes, alter reserved
    # separators, reorder query params, or collapse different paths.
    parts = urlsplit(url)
    path = re.sub(r"[^\x00-\x7f]+", lambda m: quote(m.group()), parts.path)
    return parts._replace(path=path).geturl()


def normalize(rows, key):
    return [dict(row, **{key: encode_path(row[key])}) for row in rows]


def compare(cohort, baseline, prediction, reference, out):
    files = {}

    def load(directory, name, prefix=""):
        b = getfile(directory, name)
        files[prefix + name] = sha(b)
        return csvrows(b)

    c = getfile(cohort, "cohort.json")
    files["cohort.json"] = sha(c)
    data = json.loads(c)
    need(data["seed"] == "mediscope-v45-blind-20261212", "cohort version")
    refs = load(reference, "independent_facilities.csv")
    pages = normalize(load(reference, "independent_pages.csv"), "reference_url")
    out = Path(out)
    out.mkdir(exist_ok=False)
    result = {}
    hits = {}
    for label, directory in [("v45", baseline), ("v46", prediction)]:
        fs = load(directory, "all_facilities.csv", label + "/")
        urls = normalize(load(directory, "muse_review_urls.csv", label + "/"), "review_url")
        for row in urls:
            if row["scope"] == "external_workplace_review":
                need(
                    label == "v46"
                    and row["evidence_type"] == "external_workplace_v46"
                    and row["captured_document"] == "True"
                    and row["review_tier"] == "doctor_body"
                    and row["document_sha256"]
                    and json.loads(row["source_proofs"])["workplace"],
                    "external attribution missing",
                )
                # Project into the old evaluator's autonomous set only here.
                row["scope"] = "facility_site_review"
        s, f, q, m = evaluate(data["facilities"], fs, urls, refs, pages)
        result[label] = s
        hits[label] = {x["facility_id"] for x in f if x["autonomous_exact_hits"]}
        save(out, (label + "_facilities.csv"), f, list(f[0]))
        save(out, (label + "_misses.csv"), m, list(m[0]) if m else ["facility_id", "reference_url"])
        save(out, (label + "_adjudication.csv"), q, list(q[0]) if q else ["facility_id", "review_url"])
    result.update(
        input_sha256=files,
        gained=sorted(hits["v46"] - hits["v45"]),
        lost=sorted(hits["v45"] - hits["v46"]),
        evaluation="development replay, not a fresh holdout",
    )
    (out / "comparison.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("cohort", "baseline", "prediction", "reference", "out"):
        parser.add_argument("--" + name, required=True)
    compare(**vars(parser.parse_args()))
