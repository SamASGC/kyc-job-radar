# Wave 89 — production incident and recovery (2026-12-14)

Last successful publication: 2026-12-14T11:16:49Z, run 49272193511, commit 662f4ddb7905807e279bedb7cc1598580fc98be4. Three later completed production runs failed at the same publication step "Test the two-lane rules, previous state policy and site", before manifest retrieval or production history writes.

| Run | Publication job | Failure time UTC |
|---|---|---|
| 49293455077 | 151672204145 | 13:16:54 |
| 49317635989 | 151758764943 | 15:17:09 |
| 49334493516 | 151819107100 | 16:34:01 |

Root cause: wave84 introduced an unconditional sibling import of promoted_daily_schedule in hourly_http_guard.main. The isolated development validation exported PYTHONPATH=experiments/aml339:scripts:.; the production test subprocess used runpy.run_path(file) without that path. The file's directory is not automatically inserted for run_path on an ordinary Python file. All three publication logs show test_cli_without_plan_does_not_contact_workday failing with ModuleNotFoundError: No module named 'promoted_daily_schedule'. The provider reservation and cooldown persistence jobs succeeded. Expected quarantinable provider deferrals are not the publication root cause.

Fix: resolve the guard's own checked-in directory before its sibling import. Keep exact Workday, Greenhouse and promoted daily reservation checks. Explicitly remove PYTHONPATH in the subprocess regression; add clean-runpy regression for promoted mandatory plan, missing receipt refusal and early deferral. In production, run the exact full clean-environment suite and alert history self-test before committing any due reservation or accessing providers (Python 3.12), retaining the post-scan publication gate. No scheduling budget changes, history edit or provider retry.

Evidence: paginated diagnosis 49342232387, job 151840382212. Validation 49343081601 passed all 608 tests and self-test, then full historical artifact download was blocked by GitHub API secondary rate limit; did not retry that bulk download. Full manifest/site replay not completed. Final validation 49343582115, job 151845214584: 608 tests and self-test successful without PYTHONPATH; exact original plan and prior cooldown data extracted from artifact 16778957804 for run 49334493516 replayed successfully; three promoted sources remain deferred. No writes to data/ or public/ in validation. Final repair can be integrated, but live restoration is not proven until the next ordinary guarded publication succeeds. No forced scan, no external employer access, no old artifact publication.
