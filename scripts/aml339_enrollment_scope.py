"""Scope historical admission canaries to changes to their own registry rows.

Unchanged rows are not requalified by this workflow; they are still audited
by the production scan and exercised by the full offline regression suite.
Manual dispatch explicitly requests the original live canary, with its
existing HTTP guards. Never treat a skipped canary as a successful audit.
"""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path

REGISTRY = "experiments/aml339/external_live_registry.json"

def index_rows(document):
    if document.get("schema") != "aml339_external_live_registry_v1":
        raise ValueError("Unexpected registry schema")
    rows = document["sources"]
    result = {}
    for row in rows:
        sid = row["id"]
        if not isinstance(sid, str) or sid in result:
            raise ValueError("Duplicate or invalid registry identity")
        result[sid] = row
    return result

def changed_ids(before, after):
    return {sid for sid in before.keys() | after.keys()
            if before.get(sid) != after.get(sid)}

def read_at(revision):
    if not re.fullmatch(r"[a-f0-9]{40,64}", revision):
        raise ValueError("Invalid commit SHA")
    raw = subprocess.check_output(["git", "show", f"{revision}:{REGISTRY}"])
    return index_rows(json.loads(raw))

def scope_required(event, changes, group, forced=False):
    if event == "workflow_dispatch":
        return True
    if event != "pull_request":
        raise ValueError("Unsupported event")
    return forced or bool(set(group) & changes)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sources", nargs="+")
    parser.add_argument("--force-path", action="append", default=[])
    args = parser.parse_args()
    event = os.environ["EVENT_NAME"]
    changes = set()
    forced = False
    if event == "pull_request":
        base, head = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
        changes = changed_ids(read_at(base), read_at(head))
        files = subprocess.check_output(
            ["git", "diff", "--name-only", base, head], text=True
        ).splitlines()
        forced = bool(set(files) & set(args.force_path))
    required = scope_required(event, changes, args.sources, forced)
    print("ENROLLMENT_SCOPE", json.dumps({
        "group": args.sources, "changed_ids": sorted(changes),
        "required": required, "manual": event == "workflow_dispatch",
        "forced_path_changed": forced,
        "meaning": "live audit required" if required else "unchanged group; NOT reverified",
    }))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        out.write("required=" + str(required).lower() + "\n")

if __name__ == "__main__":
    main()
