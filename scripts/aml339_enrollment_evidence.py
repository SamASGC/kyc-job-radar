"""Verify new/changed registry rows against real archived qualification evidence.

No employer network calls, no production writes. The GitHub token is read-only.
An artifact from a different run, source, route, or failed/incomplete audit is
never accepted. A changed existing row also requires explicit fresh evidence.
"""
import base64
import io
import json
import os
import re
import subprocess
from zipfile import ZipFile
from aml339_enrollment_scope import read_at, changed_ids

MAX_ARCHIVE = 16 * 1024 * 1024
MAX_EXPANDED = 64 * 1024 * 1024

def require(condition, message):
    if not condition:
        raise ValueError(message)

def api(repo, suffix, raw=False):
    result = subprocess.check_output(
        ["gh", "api", f"repos/{repo}/{suffix}"], timeout=45
    )
    require(len(result) <= MAX_ARCHIVE, "Evidence API response exceeds bound")
    return result if raw else json.loads(result)

def manifest_path_allowed(row):
    path = row.get("audit_manifest", "")
    return (re.fullmatch(r"experiments/aml339/[a-z0-9_]+\.json", path) is not None
            or (row.get("id") == "external-novicap"
                and path == "docs/aml339/wave38_personio_candidates.json"))

def validate_manifest(row, manifest):
    sid = row["id"]
    groups = ("catalog", "external")
    # The Novicap qualification used this immutable candidate file directly.
    # Do not accept a replacement manifest written after the audited commit.
    if sid == "external-novicap" and row.get("audit_manifest") == "docs/aml339/wave38_personio_candidates.json":
        require(manifest.get("schema") == "aml339_family_candidates_v1"
                and isinstance(manifest.get("candidates"), list)
                and "catalog" not in manifest and "external" not in manifest,
                "Novicap: invalid original qualification manifest")
        groups = ("candidates",)
    candidates = [
        candidate
        for group in groups
        for candidate in manifest.get(group, [])
        if candidate.get("id") == sid and candidate.get("decision") == "audit"
    ]
    require(len(candidates) == 1, f"{sid}: missing unique audited candidate")
    candidate = candidates[0]
    for key in ("route", "careers_url", "name"):
        if key in row:
            require(row[key] == candidate.get(key), f"{sid}: {key} mismatch")
    if row.get("route", [None])[0] == "site_jobs":
        require(row.get("job_pattern") == row["route"][2], f"{sid}: job pattern mismatch")

def validate_envelope(row, evidence):
    sid = row["id"]
    require(evidence.get("verified") is True, f"{sid}: audit failed")
    require(evidence.get("mode") == "READ_ONLY_ISOLATED_NO_PRODUCTION_DATA",
            f"{sid}: unexpected audit mode")
    require(evidence.get("total_configured_sources") == 339, f"{sid}: wrong original catalog")
    sources = evidence.get("sources")
    require(isinstance(sources, list) and len(sources) == 1, f"{sid}: ambiguous evidence")
    source = sources[0]
    require(source.get("source_id") == sid, f"{sid}: wrong evidence identity")
    n = source.get("total_listed")
    keys = source.get("listing_role_keys")
    leads = source.get("relevant_leads")
    details = source.get("audited")
    require(source.get("state") == "listing_extracted" and source.get("list_complete") is True,
            f"{sid}: incomplete listing")
    require(type(n) is int and n > 0 and isinstance(keys, list)
            and all(isinstance(k, str) and k for k in keys)
            and len(keys) == len(set(keys)) == n, f"{sid}: incomplete or duplicate identities")
    require(type(leads) is int and 0 <= leads <= n and isinstance(details, list)
            and len(details) == leads and all(isinstance(d.get("evaluation"), dict) for d in details),
            f"{sid}: incomplete detail assessment")
    require(source.get("unverified_in_scope") == 0 and source.get("listing_untrackable_count") == 0,
            f"{sid}: unverified detail or untrackable ID")
    return n

def artifact_evidence(raw, sid):
    with ZipFile(io.BytesIO(raw)) as archive:
        files = archive.infolist()
        require(sum(x.file_size for x in files) <= MAX_EXPANDED and len(files) <= 300,
                "Evidence archive exceeds expanded size/file bound")
        matches = []
        for f in files:
            if f.is_dir() or not f.filename.endswith(".json") or f.filename.endswith(".cooldown.json"):
                continue
            obj = json.loads(archive.read(f))
            if isinstance(obj, dict) and any(
                isinstance(s, dict) and s.get("source_id") == sid
                for s in obj.get("sources", [])
            ):
                matches.append(obj)
        require(len(matches) == 1, f"{sid}: no unique qualification envelope")
        return matches[0]

def verify_row(repo, row):
    sid = row["id"]
    require(row.get("driver") in ("generic", "catalog"),
            f"{sid}: new admission driver needs explicit evidence adapter")
    run, artifact = row.get("audit_run"), row.get("audit_artifact")
    require(type(run) is int and run > 0 and type(artifact) is int and artifact > 0,
            f"{sid}: missing run/artifact receipt")
    manifest = row.get("audit_manifest", "")
    require(manifest_path_allowed(row),
            f"{sid}: invalid audit manifest path")
    meta = api(repo, f"actions/artifacts/{artifact}")
    workflow = meta.get("workflow_run") or {}
    require(meta.get("id") == artifact and meta.get("expired") is False
            and workflow.get("id") == run and 0 < meta.get("size_in_bytes", 0) <= MAX_ARCHIVE,
            f"{sid}: artifact does not belong to stated run")
    execution = api(repo, f"actions/runs/{run}")
    head = execution.get("head_sha", "")
    require(execution.get("status") == "completed" and execution.get("conclusion") == "success"
            and head == workflow.get("head_sha") and re.fullmatch(r"[a-f0-9]{40,64}", head),
            f"{sid}: run incomplete or artifact commit mismatch")
    source = api(repo, f"contents/{manifest}?ref={head}")
    require(source.get("encoding") == "base64" and source.get("path") == manifest,
            f"{sid}: invalid audit manifest object")
    validate_manifest(row, json.loads(base64.b64decode(source["content"])))
    raw = api(repo, f"actions/artifacts/{artifact}/zip", raw=True)
    total = validate_envelope(row, artifact_evidence(raw, sid))
    print("ENROLLMENT_EVIDENCE_VERIFIED", sid, total, run, artifact, flush=True)

def main():
    before, after = read_at(os.environ["BASE_SHA"]), read_at(os.environ["HEAD_SHA"])
    require(not (before.keys() - after.keys()), "Source removal needs separate explicit review")
    repo = os.environ["GITHUB_REPOSITORY"]
    require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "Invalid repository")
    changes = changed_ids(before, after)
    for sid in sorted(changes):
        verify_row(repo, after[sid])
    print("Verified changed rows:", len(changes))

if __name__ == "__main__":
    main()
