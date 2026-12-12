# V4.8 source recovery, review only

V4.7 live follow-up (run 48918378306) made 39 requests for 5 facilities, without adding a doctor-body candidate. Use frozen V4.5 checkpoint and V4.7 artifacts offline.

    python3 -m unittest -v test_source_recovery_v48
    python3 source_recovery_v48.py --checkpoint v45-private-checkpoint.zip --followup v47-private-followup.zip --out v48_report
    python3 directory_recovery_v48.py --followup v47-private-followup.zip --roster validation/directory_roster_v48.json --out v48_report

Local 200-facility replay: 12 new review-only URLs in 6 facilities, 138 facilities in official-source review, 43 prior-stop facilities. Directory matching: 5 matches, 4 proposed roots, 0 authorized for fetch. The roster contains 13 JCHO and 5 NHO members, not a full NHO roster. Review-only routes are not confirmed recruitment pages; academic documents need physician-role and workplace attribution, even if an independent reviewer counted them. Keep all prior access stops. No automatic master update, crawl permission, confirmed vacancy or production publication. A new host proposal is not permission to bypass restrictions. Verify current directory identity, robots, terms and denial history separately before any bounded shadow crawl. The 200-facility cohort has already been evaluated, so no fresh-blind accuracy claim.