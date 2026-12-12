# V5.0 UI and browser release gate

2026-12-12: updated station name search (including 駅), glass-inspired controls, version label, and CSV sort order. Existing map and filters retained. Source inventory and older job evidence remain clearly distinguished from current vacancies.

Executed latest JavaScript match/CSV logic against 672 actual nearby Supabase facility records:
- Kanagawa clinics within 5 km of 東神奈川: 657
- reported part-time doctors >= 1: 305
- exact matches only: 163
- reported part-time >= 1 and nonexcluded V49 source: 47
- 305-row CSV, 44 columns, UTF-8 BOM, equal field count, formula escaping; passed.
- Distance sorting does not mutate original array; passed.

These are isolated code/data tests, not full browser E2E. The development branch adds selftest=1&v50=1 checks of all 25,997 facilities, 2,422 station groups, 5,619 source links, station search, radii, physician counts, corporate name filter, cluster-independent CSV and reset. Desktop 1440x900 and mobile 390x844 are checked by the existing trial-web workflow.

## Run read-only browser verification
https://github.com/0104wasa-crypto/mediscope/actions/workflows/trial-web.yml
Choose Run workflow, branch v50-filter-first, mode build_only. Confirm free allowance and disabled paid overage before setting free_confirmed=true. The private full snapshot is used only on the runner, never uploaded as an artifact. Only data-free shell files are eligible for artifact upload. No production publish or DB writes from the preview test. Do not deploy until both V50_BROWSER_PASS desktop and V50_BROWSER_PASS mobile, and locked shell test, pass.

Full browser workflow has not been run yet. No paid actions started, no production deployment changed.
