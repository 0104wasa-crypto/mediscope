# V1.4.4 offline evidence audit — 2026-12-08
Goal: develop a portable adjudication contract for Muse. Groq is an experimental reference, not a future Mediscope production dependency.

Sources: V1.3 run 47657622662 (60 facilities, checked 2026-12-06); V1.4.3 run 47938288274 (39 facilities, 143 supplied sections, 39 cache entries). Exact facility IDs matched. No additional API or website requests. The V1.4 input marked 22/39 facilities incomplete; 142/143 section attributions unknown, one other_facility. The offline prototype replayed 223 distinct saved V1.3 sections for the same 39 IDs (not full web pages; not 223 verified jobs). 19 local synthetic regression tests passed. The prototype and detailed results were delivered as a local archive; production code/data unchanged.

## Saved-evidence outcomes
| V1.4.3 | Count | V1.4.4 evidence-only class | Count |
|---|---:|---|---:|
| positive wording | 1 | positive/conditional wording only | 5 |
| requirements | 1 | detailed requirements only | 4 |
| non-target | 18 | non-target observed | 18 |
| historical/closed | 4 | closed/historical evidence | 4 |
| conflict | 8 | positive and closed in separate sections | 3 |
| unknown | 7 | requirements and closed evidence | 1 |
| | | lead/context unresolved | 4 |

Eight prior conflicts split into one historical, one requirements+closed, two requirements, three separate positive+closed, one positive. Four of seven previous unknowns yielded more specific evidence (two positive, two requirements); three remain lead/context unresolved. Another previous requirements classification regressed to lead/context because the excerpt did not support a detailed job. One previous closure was corrected to positive wording (conditional application text, not closure).
Neither distribution is an independently adjudicated truth set. Reclassification and additional input change the definitions and coverage. No claim of precision, recall, active job confirmation or reduction in production review. 21 facilities lack AI sections. All 26 positive/conditional/requirements section records remain without confirmed target workplace: 25 scope_unverified, one named_workplace_needs_match (みなみ野病院 vs 永生病院). Explicit target workplace was found in seven other/historical records, not in these 26. No job deduplication across sources has been validated.

## Observed failure cases
- むとう小児科クリニック: 常勤 positive and 非常勤/時短 closed are different terms; no blanket conflict.
- 府中診療所: distinct specialties and other facilities on a corporate listing; never assign every job to the target.
- 銀座まいにちクリニック: September 2022 wording is dated evidence; current status unknown, not proof of closure.
- エンゼルクリニック: ご応募可能です is positive wording; adjacent nurse-aide row does not close a physician job.
- 奏の杜耳鼻咽喉科津田沼北口院: 耳鼻咽喉科医師募集中！ present but AI quoted only heading; exact location remains unresolved.
- しろひげ在宅診療所: job conditions versus daily routine/interview; retain requirements without proving active.
- きずときずあとのクリニック豊洲院: index closure vs detail conditions; require same job and date before resolving.
- 国立障害者リハビリテーションセンター病院: 採用者決定次第締切 is conditional, not expired; 令和8年8月3日 deadline is expired as of observation date for the orthopedics listing only.
- 東京高輪病院 and 玉川病院: preserve separate full-time/part-time and condition rows; exclude trainee material. Work ending at completion is not application closing.
- みなみ野病院: explicit workplace 永生病院; do not assign job to the target without alias/address match.

Next: test an evidence-bundled, job-level prompt and structured output against a fixed development corpus; then blinded held-out official-source labels and a Muse-specific evaluation. Do not deploy Groq as a production dependency.
