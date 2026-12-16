# Operation 300 / wave114 — matrix expansion rehearsal

GitHub Actions documentation: https://docs.github.com/en/actions/reference/limits and https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations. A single matrix is bounded to 256 jobs. max-parallel controls simultaneous jobs within that matrix, not across unrelated matrices.

Current: 147 fixed + 214 dynamic = 361 configured; cap 400 (253 dynamic). Existing external matrix max-parallel 6, plus existing other matrices with separate limits. The selected Noah qualification is a separate synthetic reservation, not an enrolled source.

Proposed design scenario only: 147 fixed + 303 dynamic = 450. First external block 253 production rows + at most one qualification-only row; second 50 production rows. Each block has at most 6 concurrent external jobs, and the second must wait for the first to finish and for shared cooldown receipts to be reconciled. This does not claim that 450 employers can be scanned within an hour or that the extra 89 sources exist. With no change to constrained routes and all additional sources independent and verified, 450 configured would offer enough arithmetic headroom for 300; actual coverage depends on verified receipts.

## Deployment gates

- One durable scan admission, one immutable revision, one shared provider schedule and cooldown state. No additional reservation to run a second block. A deferred provider cannot become allowed by sharding.
- Sequential blocks, no duplication of source/driver rows or qualification, exact source-specific artifacts retained. Use first-block receipts to update the effective cooldown guard before any subsequent block; preserve both cooldown ledgers and fail closed on missing/conflicting evidence.
- Publication and final cooldown persistence wait for every applicable block; optional failures stay unverified. Empty second block must skip without preventing publication; stale revision, cancellation, timeout, worker failure, and missing evidence must be tested. No extra retries or runs.
- Review actual run-time distribution, runner quota and cadence before enabling additional capacity; a structural partition is not an operational benchmark.
- Only a reviewed source with actual verification may be admitted. Synthetic IDs in the rehearsal are not persisted to any registry.

This wave adds a pure offline partition and validation against the existing registry, not live workflow wiring, a cap increase, or network activity. Current production continues unchanged. Subsequent implementation needs to satisfy the deployment gates above before a cap change.
