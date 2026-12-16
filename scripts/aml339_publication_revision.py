"""Reject stale scan code while allowing a fresh checkout of published history.

A queued run may start after an earlier scan has published. Read main's latest
history, but require identical scan/eligibility/publication code. Never use a
new registry with artifacts produced by a different registry. No network calls.
"""
import re
import subprocess
import sys

# Conservative: all experiment source/config files, including audit manifests,
# the workflow and scripts affecting acceptance, site or provider scheduling.
# State/output files and documentation are intentionally NOT scan contract.
PATHS = (
    "experiments/aml339/",
    ".github/workflows/aml339_main18.yml",
    "scripts/aml339_source_manifest.py",
    "scripts/aml339_site.py",
    "scripts/aml339_second_look.py",
    "scripts/aml339_blocked_observations.py",
    "scripts/aml339_last_verified.py",
    "scripts/aml339_workday_schedule.py",
    "scripts/aml339_greenhouse_schedule.py",
    "scripts/aml339_scan_cadence.py",
    "scripts/aml339_admitted_matrix.py",
    "scripts/aml339_manual_review.py",
    "scripts/aml339_manual_discovery.py",
    "scripts/aml339_publication_revision.py",
)

def assert_compatible(scan_sha, cwd=None):
    if not re.fullmatch(r"[a-f0-9]{40,64}", scan_sha):
        raise ValueError("Invalid scan revision")
    subprocess.run(["git", "merge-base", "--is-ancestor", scan_sha, "HEAD"],
                   cwd=cwd, check=True, capture_output=True)
    changes = subprocess.check_output(
        ["git", "diff", "--name-only", scan_sha, "HEAD", "--", *PATHS],
        cwd=cwd, text=True).splitlines()
    if changes:
        raise ValueError("Scan contract changed; refuse stale publication: " + ", ".join(changes))
    print("AML339_SCAN_CONTRACT_CURRENT", scan_sha, flush=True)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Expected immutable scan SHA")
    assert_compatible(sys.argv[1])
