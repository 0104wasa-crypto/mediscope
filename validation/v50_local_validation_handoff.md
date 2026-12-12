# V5.0 read-only validation handoff — 2026-12-12

## Local checks completed
The local Node validation used the exact current station/matching/CSV code excerpts with the earlier private map snapshot (25,997 facilities, generated 2026-12-06), the adopted 2026-12-12 OR enrichment, and the real 63 V49 candidate URLs for the 47 East Kanagawa sample facilities. 15 checks passed: 657 clinics within 5 km, 305 positive part-time headcounts, 163 exact matches, 142 candidate matches, unknown retained, V49 sample 47/63, entity filter, 25,997 unique master, valid distances, existing specialty filter 798, 44 CSV fields, formula injection, restricted URL separation, same-job constraint. This does not establish full V49 completeness or browser E2E.

The 47-row Muse test CSV was generated locally using actual candidate URLs; the source observations are 2026-12-05. It is not a vacancy list. Other older job fields were omitted in that sample rather than presented as newly verified.

## Full integration validation
The branch's existing trial-web workflow has a V5.0 read-only browser validation step. Select branch v50-filter-first, mode build_only, and free_confirmed only after checking free Actions allowance and disabling paid overage. This checks the entire authorized private snapshot and desktop/mobile in temporary runner files, then builds only the data-free public shell. V5.0 development-branch publishing is blocked. No automatic deployment or snapshot write in build_only.

Local Chromium navigation was blocked by the execution environment (ERR_BLOCKED_BY_ADMINISTRATOR for file and loopback navigation). Therefore browser E2E, live login, map tiles, and the production switch have NOT been verified. No Actions run was dispatched in this chat and the production manifest remains unchanged.

Next acceptance: V50_BROWSER_PASS desktop and mobile, old regression marker, locked shell check; review runner result and the private snapshot publishing path before any release.
