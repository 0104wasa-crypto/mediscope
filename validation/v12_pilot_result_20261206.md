# V1.2 pilot result — 2026-12-06

Run: https://github.com/0104wasa-crypto/mediscope/actions/runs/47654555816
Commit: 9a7f2b1aae5492575ff48b7ba7dd33f204b81836

The 60 selected facilities all completed; 93 offline tests passed. Source: the run's private observations.jsonl and summary.json. All were originally needs_review; the baseline live scanner returned 50 recruitment_found and 10 manual_review, no doctor_candidate. Experimental review returned 20 physician_possible, 13 other_roles_observed, 17 role_unresolved, 9 discovery_incomplete, 1 access_or_technical. No result was published.

## Transition by frozen sampling stratum

| Original stratum | Physician possible | Other role observed | Role unresolved | Discovery incomplete | Technical |
|---|---:|---:|---:|---:|---:|
| Clinic, physician possible | 10 | 0 | 1 | 4 | 0 |
| Hospital, physician possible | 9 | 0 | 0 | 5 | 1 |
| Clinic, other-role evidence | 1 | 13 | 1 | 0 | 0 |
| Clinic, role unresolved | 0 | 0 | 15 | 0 | 0 |
| Total | 20 | 13 | 17 | 9 | 1 |

## Observations

- Matsurika (clinic:1322136900720): the new alias evidence found ドクター募集要項, changing the saved other-role stratum to physician_possible. Current status remains uncertain.
- Minato (clinic:1322136900344): physician section explicitly not recruiting; other-role section exists; experimental aggregate incorrectly remains physician_possible because it counts any section before distinguishing closure. Preserve scope and classify the closed evidence separately.
- Ginza Mainichi (clinic:1322136900409): dated 2022 physician text and generic menu headings coexist. Generic headings are not active jobs.
- Kizu Toyosu (clinic:1322136800114): individual physician job terms and list-level closure coexist. Retain conflict until matching job identities and source recency.
- Saitama Cardiovascular and Respiratory Center (hospital:1111102381300): two positive sections on near-duplicate URLs (one preview query) refer to a group site. Do not count two jobs or assume facility-specific vacancy.
- Okudo (clinic:1322135023370): staff profile headings were treated as job evidence. Improve page intent and section classification.
- Tounai (clinic:1221230000148): generic staff recruitment text retrieved; independent preliminary review found non-physician roles. Improve role extraction from complete relevant page, including job cards and headings.
- Experimental sections across cohort: 79 needs_review, 9 historical_or_closed, 2 live_positive_candidate. These occur in 23, 8 and 1 distinct facilities respectively; overlapping and duplicate sections, not vacancy counts.
- Some preliminary manual web checks differ from later direct fetches (e.g., Shinju​ku East and Yoneda). Preserve both dates/sources; do not treat preliminary checks as complete ground truth.

## Next gate

Separate page intent (recruitment vs profile/navigation), role status (active wording, dated historical, closure, undated detailed requirements, unknown), and facility attribution. Preserve separate closure evidence even when generic headings remain. Extract relevant full role sections instead of relying on five saved recruitment quotes; distinguish lists, details, previews and conflicting pages by job identity. Do not promote any group listing or other-role-only fragment to a verified facility-specific positive/negative. Compare updated pilot against independent official-source adjudication of the same 60 facilities. No precision/recall claim yet. No production publish yet.
