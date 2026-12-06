# V1.2.1 offline replay (2026-12-06)
Input: the complete 60-facility artifact from [run 47654555816](https://github.com/0104wasa-crypto/mediscope/actions/runs/47654555816), not a new live fetch.
The experimental local replay (13 regression tests passed) separates role evidence, page intent, closure, dated historical text, attribution, and preview-URL duplication. No new site requests, no production changes, no independent accuracy claim.

| Status | Facilities |
|---|---:|
| physician_lead_unverified | 8 |
| historical_or_closed_evidence | 3 |
| historical_or_closed_with_unresolved_leads | 3 |
| conflicting_or_mixed_physician_evidence | 1 |
| other_roles_observed | 13 |
| role_unresolved | 18 |
| facility_attribution_unresolved | 6 |
| discovery_incomplete | 7 |
| access_or_technical | 1 |
| Total | 60 |

The 20 prior physician_possible rows became 8 unverified leads, 7 rows containing historical/closure or mixed evidence, and 5 other unresolved rows. No confirmed active vacancy. Closure evidence does not imply all physician roles at a facility are closed. E.g. Muto's closure is limited to short-hours/part-time physicians. Other-role evidence does not establish absence of physician vacancies.
The replay retained 47 distinct extracted evidence records; these are not 47 distinct jobs. The local replay script and detailed results are delivered separately as a ZIP; the production classifier is not modified.
Next: refetch complete authorized role sections, preserve table rows, resolve facility attribution (address/telephone corroboration and facility-specific detail page), reconcile list/details and date scopes, independently adjudicate all 60 facilities before promotion.