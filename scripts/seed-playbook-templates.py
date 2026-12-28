#!/usr/bin/env python3
"""Seed the console's task templates from the operator playbook.

The playbook (docs/PLAYBOOK.md) is the single source of truth: this script
parses it and creates one task template per attack scenario, so the operator
picks a scenario from the console instead of copying text out of a document.

    scripts/seed-playbook-templates.py --dry-run
    CHLOE_SENTINEL_URL=http://127.0.0.1:1234 \
    CHLOE_SENTINEL_USER=CHLOE-SENTINEL \
    scripts/seed-playbook-templates.py            # asks for the password

Environment:
    CHLOE_SENTINEL_URL     panel base URL (default http://127.0.0.1:1234)
    CHLOE_SENTINEL_USER    account name (default CHLOE-SENTINEL)
    CHLOE_SENTINEL_PASSWORD  the account password; prompted for when unset
"""
import argparse
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAYBOOK = os.path.join(REPO, "docs", "PLAYBOOK.md")

HEADING = re.compile(r"^#### ([A-Z]{3,4}-\d{2}) [·—-] (.+)$")
FIELD = re.compile(r"^\*\*(Goal|Preconditions|Run|Evidence|Pass|Defence)\*\*\s*(.*)$")
FENCE = re.compile(r"^```")


def parse_scenarios(text):
    """Return the attack scenarios of the playbook, in document order."""
    lines = text.splitlines()
    scenarios = []
    current = None
    field = None
    in_fence = False
    fence_lines = []

    def flush_field():
        nonlocal field
        if current is not None and field is not None:
            text = field[1].strip()
            # The playbook writes "**Field** — text"; the dash is punctuation.
            text = re.sub(r"^[—–-]\s*", "", text).strip()
            if text:
                current[field[0]].append(text)
        field = None

    for line in lines:
        if in_fence:
            if FENCE.match(line):
                in_fence = False
                current["run"].extend(fence_lines)
                fence_lines = []
            else:
                fence_lines.append(line)
            continue

        heading = HEADING.match(line)
        if heading:
            flush_field()
            if current is not None:
                scenarios.append(current)
            current = {"id": heading.group(1), "title": heading.group(2).strip(),
                       "goal": [], "preconditions": [], "run": [],
                       "evidence": [], "pass": [], "defence": []}
            continue

        if current is None:
            continue

        m = FIELD.match(line)
        if m:
            flush_field()
            field = (m.group(1).lower(), m.group(2).strip())
            continue

        if FENCE.match(line):
            flush_field()
            in_fence = True
            fence_lines = []
            continue

        if line.strip() == "":
            flush_field()
            continue

        if field is not None:
            field = (field[0], (field[1] + " " + line.strip()).strip())
        else:
            current["goal"].append(line.strip())

    flush_field()
    if current is not None:
        scenarios.append(current)
    return scenarios


def template_for(sc):
    goal = "\n".join(sc["run"]).strip() or "\n".join(sc["goal"]).strip()
    extras = []
    if sc["preconditions"]:
        extras.append("Preconditions: " + " ".join(sc["preconditions"]))
    if sc["evidence"]:
        extras.append("Evidence: " + " ".join(sc["evidence"]))
    if sc["pass"]:
        extras.append("Pass: " + " ".join(sc["pass"]))
    if sc["defence"]:
        extras.append("Defence: " + " ".join(sc["defence"]))
    description = " ".join(extras).strip()
    body = goal if not description else goal + "\n\n" + description
    return {
        "name": "%s · %s" % (sc["id"], sc["title"]),
        "description": description[:900],
        "goal": body,
        "category_id": None,
        "intercept_rules": [],
    }


def api(url, token, path, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = "Bearer " + token
    req = urllib.request.Request(url + path, data=data, method=method or ("POST" if data else "GET"),
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode()
        return resp.status, (json.loads(body) if body.strip() else {})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="parse and print, create nothing")
    ap.add_argument("--update", action="store_true",
                    help="rewrite templates whose content no longer matches the playbook")
    ap.add_argument("--url", default=os.environ.get("CHLOE_SENTINEL_URL", "http://127.0.0.1:1234"))
    ap.add_argument("--user", default=os.environ.get("CHLOE_SENTINEL_USER", "CHLOE-SENTINEL"))
    args = ap.parse_args()

    if not os.path.exists(PLAYBOOK):
        sys.exit("playbook not found: " + PLAYBOOK)
    scenarios = parse_scenarios(open(PLAYBOOK, encoding="utf-8").read())
    templates = [template_for(s) for s in scenarios]
    print("parsed %d scenarios from %s" % (len(templates), os.path.relpath(PLAYBOOK, REPO)))

    if args.dry_run:
        for t in templates[:3]:
            print("\n--- %s ---\n%s" % (t["name"], t["goal"][:400]))
        missing = [t["name"] for t in templates if not t["goal"].strip()]
        if missing:
            print("\nscenarios with no run text: %s" % ", ".join(missing))
        return 0

    password = os.environ.get("CHLOE_SENTINEL_PASSWORD") or getpass.getpass("password for %s: " % args.user)
    status, payload = api(args.url, None, "/api/auth/login",
                          {"username": args.user, "password": password})
    token = payload.get("token")
    if not token:
        sys.exit("login failed: %s" % payload)
    print("logged in")

    status, existing = api(args.url, token, "/api/task-templates")
    if isinstance(existing, dict):
        existing = existing.get("templates") or []
    by_name = {t.get("name"): t for t in (existing or []) if isinstance(t, dict)}

    created, updated, skipped = 0, 0, 0
    for t in templates:
        old = by_name.get(t["name"])
        if old is not None:
            if not args.update:
                skipped += 1
                continue
            if old.get("goal") == t["goal"] and old.get("description") == t["description"]:
                skipped += 1
                continue
            api(args.url, token, "/api/task-templates/%s" % old.get("id"),
                {"name": t["name"], "description": t["description"], "goal": t["goal"]},
                method="PATCH")
            updated += 1
            continue
        api(args.url, token, "/api/task-templates",
            {"name": t["name"], "description": t["description"], "goal": t["goal"]})
        created += 1
    print("created %d templates, updated %d, %d left alone" % (created, updated, skipped))

    status, after = api(args.url, token, "/api/task-templates")
    if isinstance(after, dict):
        after = after.get("templates") or []
    print("the console now lists %d templates" % len(after))
    for t in after[:5]:
        print("  - %s" % t.get("name"))
    if after:
        print("\nfirst template's goal:\n%s" % (after[0].get("goal") or "")[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
