# V1.7 prospective validation protocol (frozen before viewing holdout results)

100 fixed facilities, known prior 284 IDs and their current exact normalized hosts excluded; 100 distinct normalized hosts. All have recorded valid website URLs. Each prefecture has 25 facilities, with 50 clinics and 50 hospitals overall. Prior DB labels are used only for sampling (32 candidate, 32 review, 24 no evidence, 12 unavailable); never shown to the independent reviewer or Muse. Exclusion is not proof that related corporations or all previous off-repository research were excluded. This is enriched and non-representative, not a release-quality population sample.

Freeze existing V1.6 discovery, V1.5.1 verification, V1.6 scope and V1.6.1 tier overlay. No tuning on the new results until the first evaluation is recorded. No paid AI API, no production database or map publication, existing deny-host safety writes only. Same HTML, terms and robots restrictions, PDF/external leads remain manual. Capture at most 40 minutes; retain all 100 IDs even if pages are inaccessible. Do not replace failures. 

## Workflow
Manually run v17-holdout.yml on main with free_confirmed only after checking remaining GitHub free allowance. Artifact includes independent/ (send only those files to a separate reviewer), capture/ (raw parsed evidence and manifest), muse_batches/ (complete facility-grouped source packets), muse_extract.txt and muse_judge.txt. Batches are limited by a soft target of 36 bundles and 180,000 compact JSON bytes; an oversized individual facility is explicitly flagged and retained. The 100-facility run may require multiple Muse submissions; no automatic paid API. Do not send selection cohort or model predictions to independent reviewer.

Independent reference: complete facility CSV and job CSV according to independent_instructions.txt. Freeze both before comparing. Candidate exact scope, explicit options and page-only review must remain distinct. 
Muse phase 1 and phase 2 use the existing envelope and preserve packet digests. Prepare phase 2 per packet:
```
python3 muse_handoff_v15.py prepare-judge --packet packet_01.json --answers facts_01.json --out judge_01.json
```
Keep final judgments named like each input packet. Missing/invalid items are recorded as unresolved; malformed files must be corrected without changing the original predictions.
```
python3 evaluate_v17.py collect --packets v17_report/muse_batches --answers judgments --out verified
python3 evaluate_v17.py evaluate --report verified/verified.json --reference independent_review.csv --out evaluation.json
```
Predeclared facility metrics: strict baseline, direct-evidence candidates, direct or explicit option, and including page review; precision and recall conditional on known reference, unknown references counted separately, missing positives are FN including abstentions. Strict unresolved and any unresolved scope both reported. Page-review recall is not workplace recall. 
Job-level audit: use predicted_job_records.csv and frozen independent_jobs.csv to manually match the same job by facility, scope, source and evidence; deduplicate same listing across pages/languages before counts. Unmatched reference positives are misses, unmatched predicted positives are false positives unless genuinely unresolvable (record separately). Compare recruitment status, specialty, employment, and workplace scope independently, report exact correct/assessable and unknown counts, without assuming a multi-specialty list is a single job or counting unsupported inferences as correct. This pairing is a separate adjudication step, not implemented as automatic fuzzy matching. Report disagreement and source time differences before any label corrections. The original reference and first-pass predictions remain immutable. A subsequent independently sampled 300–500 facilities is required before generalizing to product quality.
