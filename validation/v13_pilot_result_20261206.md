# V1.3 structured pilot — 2026-12-06

Run: https://github.com/0104wasa-crypto/mediscope/actions/runs/47657622662
Input cohort: exactly the same 60 IDs as V1.2 run 47654555816. Both downloaded artifacts were compared by facility ID. 105 offline tests passed, 60 live attempts completed, no publication.

| V1.2 classification | V1.3 physician section | V1.3 other role | V1.3 role unresolved | V1.3 source/identity unavailable |
|---|---:|---:|---:|---:|
| physician_possible | 14 | 1 | 5 | 0 |
| other_roles_observed | 0 | 12 | 1 | 0 |
| role_unresolved | 1 | 3 | 12 | 1 |
| discovery_incomplete | 7 | 1 | 0 | 1 |
| access_or_technical | 0 | 0 | 0 | 1 |
| Total | 22 | 17 | 18 | 3 |

These classifications use different evidence criteria and are not vacancy verification or precision/recall. Eight new physician-section facilities, six former physician-possible facilities no longer in that bucket. 169 structured pages, 11,878 units, no recorded truncation. V1.2 saved 105 recruitment/extra page records (different recording scope; not directly a capture-rate comparison). Homepage attribution: 56 name match, 1 phone+address candidate, 3 uncertain. Of 169 page records, 33 body identity candidates, 136 require facility-specific review; even a body identity candidate is not proof of job attribution.

Strict physician-only section evidence: 5 facilities with positive wording, 9 with closure/historical wording, 5 with detailed requirements status, 14 with lead-only status; overlapping categories. Two have both positive and closed wording. Only one has positive wording in a page with body identity candidate. 8 facilities have extracted table fields in physician or mixed sections. None verified independently as currently active.

Observed improvement: explicit role-local distinctions in Mutou Kids (full-time sought, short-hours/part-time not sought); Toyosu physician conditions preserved alongside closed overview; Tamagawa Hospital full/part-time health-check doctor requirements separated; Tokyo group recruitment list yields role-local rows but the destination clinic may be closed. Remaining problems: physician-related interview/headings, staff count and resident-training headings are treated as leads; mixed nurse-job wording mentioning physicians; preview duplicates; some lists and role rows split conditions; strict attribution misses body-light facility-specific pages. Do not infer closure of all roles from one closure.

Next recommended gate: improve actual recruiting-role boundaries (not any physician mention), exclude residency and profile/staff counts, preserve inline labeled conditions and row association, deduplicate preview/identical pages without merging distinct jobs, reconcile list vs detail per vacancy, and validate facility attribution locally. Use AI only after evidence quality gates; compare with independent official-site adjudication of all 60, then fresh held-out sample. No precision or recall claim and no production change.
