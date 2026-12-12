# AML339 wave 61 — recovery of existing blocked sources
Reviewed 2026-12-12 UTC. No new employer, automated provider request, application, account signup, or provider-budget change.

## Western Union (existing ID western-union)
- Employer's Lithuania page: https://careers.westernunion.com/lithuania/ — relevant jobs list is only a selection.
- Search page: https://careers.westernunion.com/job-search-results/ — initial readable content says "0 Live Results" despite published individual roles. Dynamic listing not established; never accept as verified zero.
- Two individual official job pages are recorded in data/aml339_blocked_observations.json, with requisition ID, employer-stated date and estimated end, separately from application verification. Spanish Agent Compliance JR0132564 is dated 2026-12-11. French CMI JR0132376 is dated 2026-12-04.
- Application-status and candidate alerts link to Workday. No automated fallback or alternate host polling. Employer alerts are an optional consent-based channel, not full inventory.
- Separate manual display only while this source is suspended, bounded 72h from observation, no changes to primary registry, desktop, RSS, alert history or novelty. These observations are not complete source verification.

## ING (existing ID ing)
- https://careers.ing.com/en/search-jobs — public job inventory has a count and pagination; indexed snapshots differ (582/592 jobs), so no single live count established. Next link in public web retrieval redirected to the employer home page, not an independently proven next page.
- https://careers.ing.com/en/job/madrid/murex-front-office-ba/3121/47687432000 — actual public job detail path, non-AML control only.
- https://careers.ing.com/de/stellenbeschreibung/madrid/financial-crime-prevention-analyst-temporary/3121/46971862784 — prior PTM vacancy dated 2026-11-16, not established current; not imported.
- Employer uses Radancy assets, but no verified independent inventory feed or authorized route established. Existing Workday route unchanged. No automated tests against this host pending access review.

## Other providers
FIS official alert option reconfirmed: https://careers.fisglobal.com/us/en/search-results/ . Fiserv public search exists: https://careers.fiserv.com/us/en/search-results?from=330&s=1 . Neither demonstrates a complete permissible automated inventory; no subscriptions or route changes.

## Wave60 status
Existing manual discovery workflow run 48978865705 succeeded after PR251 merge. Four complementary candidates remain cadence-gated; no full live qualification asserted.
