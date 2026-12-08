# V1.6.1 offline facility scope refinement

This is an experimental overlay on the V1.6 verified report. It preserves the existing strict predictions and does not promote page identity alone to a job-local workplace. Neither tier is an employer-confirmed vacancy. No new crawling, AI API calls, Supabase writes, or map publication.

```sh
python3 muse_scope_v161.py --packet muse_input.json --report verified_v16.json --out verified_v161.json
python3 -m unittest discover -s tests -p 'test_muse_scope_v161.py' -v
```

The overlay checks the packet digest, bundle IDs and verbatim referenced quotes. It recognizes exact full workplace addresses, contiguous named recruitment subjects, adjacent named department statements, and explicit group workplace options. Generic page identity remains a separate review tier. An explicit conflicting workplace prevents named-subject or named-department promotion. Recruitment wording repairs are restricted to specific observed expressions and exclude explicit dated/closed statements. These are conservative development rules, not general legal-entity identification or semantic proof.

On the inspected 24-facility, 122-bundle development cohort, the supplied reference has 13 positive, 9 negative, and 2 unknown labels. Original strict: 2/13; new direct evidence candidates: 5/13; direct plus explicit group options: 7/13; adding page-identity review: 11/13. All three new candidate tiers had zero positives among the nine negative reference labels. Strict baseline remains unchanged. The 11/13 figure includes review candidates and is not confirmed workplace recall. The new module operates on 46 already validated job records; it does not recover records discarded by previous validators or resolve contradictory postings across pages. The cohort was used to design the new rules and the supplied independent labels have unresolved definition differences. Do not use these results as release-quality precision/recall estimates. Fresh held-out validation and semantic review are required.

Next: resolve disputed recruitment-continuation labels and distinguish explicit job-local evidence from contextual candidate evidence; test on an untouched development-excluded facility sample, with separate review of false positives and false negatives. Keep page-identity review and multi-facility options visibly distinct in eventual product UI.
