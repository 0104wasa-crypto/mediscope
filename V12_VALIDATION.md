# V1.2 evidence review pilot

## Scope
The SQL in validation/v12_baseline_audit.sql is a read-only audit of the original v0.8.6 source model, not the current published snapshot or the monthly overlay. It stratifies existing evidence; it does not establish absence of a physician vacancy. The 60 frozen facility IDs are sampled deterministically: 15 hospital physician leads, 15 clinic physician leads, 15 clinics with only other-role saved evidence, and 15 clinics with ambiguous recruitment role. These are diagnostic strata, not a representative prevalence sample.

## Pilot
Run the v12-pilot workflow with limit=12 first, then limit=60 if the free allowance and site compliance permit it. Original site permissions, denied host list and bounds are respected; no PDF or external-domain crawling is added. The existing classifier remains the production default. The pilot writes a private Actions artifact, not a published dataset. Denied hosts may be registered by the existing safety guard. The artifact includes source URLs, old bounded discovery status, experimental section-local status, deadline and closure evidence. Section identity hints are not independent proof of distinct vacancies.

## Validation gate
Independently inspect the official sites for the exact cohort, without seeing the pilot's predicted statuses. Record active physician vacancies, historical/closed physician vacancies, other occupations only, no physician evidence within the checked scope, or inaccessible/uncertain, with URLs, original quotes, dates, facility attribution, and job identifiers (specialty, employment, location). Treat unknown as unknown. Compare physician positives, false negatives, false positives and unresolved rates against both the baseline and new classifier. Report per stratum and distinguish facility and individual job metrics. Do not infer population precision/recall from this diagnostic sample. Expand to a representative independent sample before public promotion. Keep prior public data unchanged until the gate passes. No automatic promotion of other-role evidence to physician-no-vacancy.

## Deployment
No new Cloudflare shell is needed for this experimental pilot. Production UI and monthly publication are unchanged. A later reviewed change will integrate verified statuses into the shared snapshot and UI.
