# Wave103 — dynamic regulator50 inventory verification

## Evidence and scope

The completed 2026-12-14 21:38 UTC scan (49399202288) published at 21:47:18 UTC. Wave102 archived the exact five public job identities, artifact IDs and SHA-256 receipts in production_reconciliation_wave102_20261214.json: two NomuPay and three MiFinity listings. The old workers failed because their static floors were 3 and 6, but the written receipts still appeared complete to the manifest. Both sources were already counted as verified in that publication; this is a correctness improvement, not two new sources.

Public employer boards reviewed again 2026-12-14:
- https://nomupay.jobs.personio.com/ — two roles; Head of Relationship Management (Asia, Singapore/Hong Kong) and Senior Analyst / Assistant Manager - General Ledger (Malaysia). Public web retrieval of https://nomupay.jobs.personio.com/xml?language=en did not establish its content. No current live XML reconciliation claimed. Existing reviewed Personio adapter is reused on the already configured host, subject to robots checks and exact HTML/XML/Board identities; no other host, route guessing or alternate fallback.
- https://mifinity.com/careers/ — three role cards within the visible Open roles section, before Benefits That Support Your Life: QA Engineer (Dublin), Marketing Lead (Belfast), Marketing Lead (Dublin). Distinct URLs, not distinct titles, are the identity. No suitable AML lead found in these observed inventories.

## Changes

The existing regulator50 worker invokes the shared audited Personio or direct-board adapter. NomuPay compares the current positive bounded XML and visible HTML requisition IDs with the original Board extraction; MiFinity compares all exact visible job links within the reviewed bounded role section and original Board job paths, refuses missing boundaries, pagination, conflicting titles and unmatched links. Both require robots policy and all relevant in-scope details under existing audited methods. No historical fixed floor; empty or unverifiable inventories still fail closed.

The shared receipt contract records exact canonical public URLs, independently derived stable listing identity hashes, source, reconciliation method and count. Acceptance requires equality to the actual extraction's stable keys and complete relevant detail evidence. Failure before or after extraction writes a failed receipt. The manifest uses the same contract and explicit verified flag; legacy complete-looking receipts without this proof are excluded from future production acceptance, without altering old publications. No change to source ID, historical keys, dates, eligibility, alerts, provider reservations, schedule or configured roster.

Validation is offline: reconstructed fixtures from the archived five identities, smaller positive inventory, count-only/identity mismatch, robots and missing-receipt rejection, MiFinity card boundaries and two distinct same-title jobs, worker failure consistency and actual manifest ingestion. The current XML/HTML and board reconciliation must still succeed in an ordinary run before claiming current verification under the strengthened contract. No extraordinary employer requests or automatic retry.
