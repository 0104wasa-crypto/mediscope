# V4.9 private recruitment source inventory

Deployed in existing Mediscope Supabase project. Existing public job data untouched. The schema SQL documents deployed migrations; do not rerun it on an existing deployment. The legacy seed SQL is idempotent, verified by rerun.

- recruitment_sources_v49: facility/URL identity, first and last observed times, source review, policy approval and next-check schedule.
- recruitment_source_evidence_v49: append-only evidence provenance and optional archived SHA-256; legacy candidate, historical and doctor body are evidence categories, not confirmed current recruitment.
- recruitment_source_checks_v49: future check history.
- recruitment_sources_due_v49: security-invoker worklist, only verified pages with nonexpired explicit policy approval and not in denial registry. This does not perform a crawl. All current approvals are absent.

RLS on all new tables; no client-role grants, server role minimum privileges. No automatic vacancy promotion or public listing. Default future interval 30 days; actual policy approval and crawler implementation still needed. Direct URL fetch must independently enforce SSRF/scope, current robots, terms and stop policies. Source review must not alter policy state by default.

Initial legacy import: 2449 facility/URL records, 1198 facilities. Added literal archived legacy body evidence. Separately cross-checked 13 V4.5 saved doctor pages (hash verified and literal role unit) with the user-provided independent page review, matching the master facility/host. Seeded these in the inventory as verified *pages*, not vacancies, with both evidence sources and no automatic crawl permission. Four were additional URL records. Final 2453 URLs, 1200 facilities, 13 verified pages (11 facilities), 2798 evidence records, 60 blocked URL records, zero due checks. These 200 development-cohort reference labels must never enter a fresh holdout evaluation. The actual reference CSV is not committed to GitHub. The remaining V4.5–4.8 candidates still need controlled import and review. 
