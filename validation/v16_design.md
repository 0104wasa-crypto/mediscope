# V1.6 development-cohort experiment

The 24 V1.5 facilities and their independent labels were inspected during development. This is not an untouched test set. The submitted labels are provisional: e.g. headcount alone (Osada) and a recruitment heading (Fujisaki) may not meet explicit-current-wording criteria. No employer-confirmed vacancy claims.

## Changes
- Priority ranking of observed physician-specific recruitment links before generic and other-role links, preserving existing default production crawler behavior. Bounded to ten HTML pages per root and the existing request/time/robots constraints. Unvisited links remain leads.
- Two reviewed exact external recruitment links, from saved V1.5 observations, may be followed only if reobserved on the designated facility page. At most one additional root per facility; new external domains and PDFs remain manual. Review is not proof of workplace or permission to ignore terms.
- Every parsed body unit from every captured page enters an ordered evidence window; windows overlap by six units, with a byte-based limit unless a single unit is larger. Navigation, hidden material, link-only labels, PDF, unvisited pages and parser truncation remain limitations. Separate identity context is not job evidence.
- Preserve the prior two-stage model output format. Add source boundary and multi-facility instructions; do not combine jobs across windows. Run V1.5, V1.5.1 and then scope annotation on the same new packet. Scope tiers: explicit job-local target, direct named recruiter, explicit target option, page identity review, other facility, unresolved. The extra tiers are not promoted into the prior strict metric; explicit target options do not establish allocation. Page identity never establishes workplace.
- No AI API, no production publication or recruitment database writes. Existing deny-host safety writes are retained.
- Offline replay demonstrates preservation of previously saved text and reranking of known leads, not new website discovery or accuracy. Live experiment then reruns the same 24 facilities, followed by Muse and reference comparison. Freeze next version and use new untouched sample for release validation.

## Live run
Open v16-discovery.yml, branch main, free_confirmed only after checking remaining free allowance. Use v16_report/muse_input.json and its two prompt files for Muse (not replay_v16 unless testing saved evidence). For the first step append the existing V1.5 handoff envelope instructions. After STEP 2 run:
```sh
python3 muse_handoff_v15.py verify --packet muse_input.json --answers judgments.json --out verified.json
python3 muse_verify_v151.py --packet muse_input.json --answers judgments.json --baseline verified.json --out verified_v151.json
python3 muse_scope_v16.py --packet muse_input.json --report verified_v151.json --out verified_v16.json
```
Compare strict metric and separate review tiers; do not claim scope tiers are verified vacancies. Keep evidence URLs, observation dates, literal IDs, and unresolved cases. Compare each cause of misses to submitted official-site reference, explicitly mark disputes and time differences. For release use a fresh stratified development-excluded sample and independent adjudication of all uncertain and positive cases.
