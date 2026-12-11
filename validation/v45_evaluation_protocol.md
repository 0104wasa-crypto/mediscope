# V4.5 independent discovery evaluation

## Phase A: reference freeze
Give only the `v45-independent-input` artifact to the independent reviewer. Do not expose any prediction or prior registry. The 200 IDs must be preserved. Return:
- `independent_facilities.csv`: facility_id, reference_status (page_found / no_page_in_checked_scope / unknown), scope_notes, reviewed_at (YYYY-MM-DD JST).
- `independent_pages.csv`: facility_id, reference_url, page_type, evidence_quote, workplace_evidence, reviewed_at, notes.
- page_type must be doctor_page / official_pdf / general_entry / organization_entry / excluded / unknown. Only doctor_page and official_pdf with general physician recruitment and facility attribution are positives. Old/closed recruitment pages are in scope. Generic entry and group landing pages alone do not prove a positive. If facility attribution unclear, use unknown.
- Each page_found facility needs >=1 positive URL and literal role and workplace evidence. No duplicate facility/URL pair. Unknown is not negative.

## Phase B: measure
After both artifacts and the independent reference are fixed:
```sh
python3 evaluate_v45.py --cohort v45-independent-input.zip --prediction v45-blind-prediction.zip --reference independent.zip --out evaluation
```
Read summary.json and missed_reference_pages.csv. The autonomous all-review tier is the primary evaluation; doctor-priority, acquired documents and external manual-inclusive tiers are reported separately. Facility recall requires at least one reference URL match, not merely any candidate on the same facility. Page recall requires exact normalized URL matches (scheme/www/trailing slash and percent-escape case normalized; query retained). Redirect/alias equivalence is not assumed.

Unmatched candidates are not automatically false positives. The output candidate_adjudication_template.csv is a second-stage review packet, only after phase A is frozen. For each row, fill candidate_status (relevant / irrelevant / unknown), evidence_quote, workplace_evidence (required for relevant), reviewed_at and notes. Save as candidate_adjudication.csv and rerun with --adjudication candidate_adjudication.csv and a new --out directory. Precision is complete only when no candidate remains unknown. Before that, report reviewed precision, bounds, and unknown counts, not a point claim of overall precision.

Do not retroactively change phase A recall because of phase B discoveries. Additional positives found by candidate adjudication are reported as precision evidence; if an augmented reference is constructed, label it as non-blind and separately evaluate. Hashes in summary.json identify frozen inputs. Report per-prefecture/type results, not a population-weighted national estimate. No production publication or vacancy decision.
