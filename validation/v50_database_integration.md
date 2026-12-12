# V5.0 adopted data and verification — 2026-12-12

User accepted OR matching at 88.9%; no further matching expansion required.
- public.facility_enrichment_v50: 25,997 rows (14,521 exact, 8,593 accepted candidates, 2,883 unmatched); 13,589 named operators; 23,030 reported full-time counts; 11,402 reported positive part-time counts. No blank value converted to zero.
- public.stations_v50: 2,422 unique station groups. MLIT N02 2025.
- Both new tables have RLS enabled and no anon/authenticated/PUBLIC table grants. Original facilities unchanged.
- V49 inventory: 5,619 nonexcluded facility/URL pairs; source states are not vacancy states.
- Database check: 神奈川県 / 東神奈川 / 5 km / clinic: 657 with valid coordinates; 305 part-time >=1 (163 exact, 142 accepted candidates); 47 of 305 have at least one V49 nonexcluded source. 352 have unknown part-time count. No specialty filter applied.
- JS syntax and 14 isolated predicate tests passed on latest app.js; 40-column CSV fixture tested including candidate/confidence, blocked and candidate URL separation, UTF-8 BOM, formula injection escaping.
- Default export uses all filtered rows regardless of map clusters; viewport scope explicitly opt-in.
- No production publish or browser E2E run yet. No GitHub Actions or paid API jobs started.

## Private build
Use existing authorized service-role execution environment (never public shell).
```sh
MEDISCOPE_V50_DB=1 MEDISCOPE_INCLUDE_V49=1 python3 map_export.py --output map_preview_v50
```
Both flags must be set for the complete V5.0 preview. The database loader fails closed on count mismatches.
Run the browser test against the private preview, verify station/entity/staff filtering and actual CSV rows and UI mobile, then build data-free web shell. Keep current trial manifest and Cloudflare deployment intact until these tests pass. Do not distribute the private dataset in a public shell. Do not fetch URLs with blocked/manual-only states automatically.
