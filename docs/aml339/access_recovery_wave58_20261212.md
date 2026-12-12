# AML339 wave 58 — Existing-source access recovery

Date: 2026-12-12 UTC. Scope: existing 357 primary source IDs only. No new employers.

## Production and request-pattern evidence

- Read-only diagnostic: https://github.com/SamASGC/kyc-job-radar/actions/runs/48914291666
- As of diagnostic 01:40 UTC: latest published snapshot 00:54:28 UTC, 232 verified / 357 configured, 68 Greenhouse cooldown deferrals, 57 Workday scheduled deferrals. No newer production run shown in diagnostic. Persistent Greenhouse cooldown ledger empty in separately read main state; not a fresh successful provider response.
- Immutable parser: Greenhouse inventory uses one GET with content=false; relevant jobs require detail GET with questions=true for description, original date and form-definition evidence. HTML verification reuses the already read job page when the application URL matches. No demonstrated redundant request whose removal would preserve all existing evidence. Do not remove independent checks or use other origins to evade rate limits.
- With at most one employer reservation per hour, 24 distinct Greenhouse verifications in 24 hours is an optimistic upper bound, not a forecast. 232 + 24 = 256 before Workday recovery; at least 45 additional existing Workday sources would be needed to exceed 300 on that assumption. Core rotation, failures, or missed schedules can reduce the maximum.

## Official access options

- Greenhouse public Job Board API: https://docs.greenhouse.io/job-board . GET is documented as public but subject to rate limiting. No authorization to raise the current budget established.
- Candidate alerts: https://support.greenhouse.io/hc/en-us/articles/38047613116443-MyGreenhouse-job-alerts (updated 2026-11-02). Enabled per board by employer, account/email verification required, daily or weekly grouped email, typically up to eight titles, no republished jobs. This is candidate-side notification, not complete inventory coverage. No accounts created or subscriptions activated.
- Workday customer-configured external integrations: https://doc.workday.com/admin-guide/en-us/human-capital-management/recruiting/job-postings/ayo1575554886570.html . Requires authorized arrangement; no public full inventory permission established.
- Nasdaq: corporate careers https://www.nasdaq.com/about/careers embeds https://www.nasdaq.com/campaign/greenhouse/; branded https://job-boards.greenhouse.io/nasdaq contains real international roles including Vilnius. Existing ID nasdaq is still Workday. Candidate migration, not admitted or automatically queried; require exact scope, historical identity reconciliation and authorized Greenhouse reservation before qualification.
- Western Union: https://job-boards.greenhouse.io/westernunion shows only Talent Community (Test), not a full employer migration. Official career page https://careers.westernunion.com/ retains Workday candidate profile and alerts. Do not change route. 
- Adyen and Blockchain.com official indexed pages show candidate alert controls: https://job-boards.greenhouse.io/adyen/jobs/8303418 and https://job-boards.greenhouse.io/blockchain?gh_src=954d47451 . Availability for other boards not inferred; subscription not activated. No use of third-party index counts as source verification.

## Manual findings (not production alerts)

- bvnk: https://job-boards.greenhouse.io/bvnk/jobs/5041477101 — Corporate Onboarding Analyst, includes Spain/Malta; complex ownership, UBO and hands-on screening duties. Original date unconfirmed.
- n26: https://n26.com/en-eu/careers/positions/8456046 — Sanctions Operations Analyst, Madrid; L2/L3 escalations, quality reviews and process improvement; original date unconfirmed. Existing relevant-work experience criterion is broader than sanctions operations alone; role-specific working knowledge required.
- western-union: https://careers.westernunion.com/job-details/24013250/french-speaking-specialist-anti-money-laundering-compliance-consumer-monitoring-and-investigation-vilnius-lt/ — French speaking Specialist AML Compliance (Consumer Monitoring and Investigation), Vilnius, published 2026-12-04; training stated. Not within 72-hour novelty window. Employer estimates posting end 2027-01-15, not guarantee of continued availability.

These are publicly readable individual role observations, not live complete-source audit receipts. Do not import them into alert history or freshness counters, or infer current application completion.

## Draft request to Greenhouse — NOT SENT

Submission form: https://support.greenhouse.io/hc/en-us/requests/new

Subject: Guidance on compliant personal job monitoring using the public Job Board API

Hello Greenhouse Support,

I am an individual job seeker maintaining a non-commercial, read-only radar for publicly posted financial crime and compliance vacancies. It includes 68 existing employer boards using the Greenhouse Job Board API. I would like to check each employer's public openings approximately once every 24 hours and link back to the original job postings.

We have observed HTTP 429 responses and have reduced automated access to a shared maximum of one employer per hour, with sequential requests spaced at least two seconds apart and provider-wide Retry-After/cooldown handling. We do not submit applications automatically, access private data, or attempt to circumvent restrictions.

Could you advise whether this use is permitted, and whether there is an appropriate request budget, recommended cadence, or approved notification/feed option for this purpose? We would also welcome guidance on whether a single daily listing request per employer, followed by bounded job-specific detail/application availability checks, is acceptable.

I will maintain the conservative limits unless and until the appropriate access guidance is confirmed. If the public API is not the appropriate mechanism for this use, please let me know what alternative you recommend.

Thank you.

## Decision

No production change, no employer/provider automated requests in this diagnostic, no account signup, no external message sent, no new employer, no change to cadence, history, alerts, acceptance gates, or cost commitments. This record supports an explicit access review, not a claim of recovered access.
