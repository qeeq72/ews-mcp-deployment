#!/usr/bin/env python3
"""Smoke test for the patched ews-mcp deployment (stdlib only).

Read-only by default. --mutate also sends ONE test email to yourself, moves it
(by path, then by folder id), adds/removes a category, drafts a reply, archives
it, and finally moves the email, its Sent Items copy and the draft to Deleted
Items. Nothing is hard-deleted.

Needs a test folder created by hand in Outlook: Inbox/MCP-Smoke/Nested
(override with SMOKE_FOLDER; its first segment must be a standard folder).

    set -a; source .env; set +a      # MCP_API_KEY, plus EWS_EMAIL for --mutate
    python3 scripts/smoke.py [--mutate]

Calls the REST surface (POST /api/tools/<name>) at SMOKE_BASE_URL (default
http://127.0.0.1:8000), which runs the same tools as MCP. Never prints the API
key. Exit code 1 if any check FAILs. Run after every image bump.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8000")
SMOKE_FOLDER = os.environ.get("SMOKE_FOLDER", "Inbox/MCP-Smoke/Nested")
failures = 0


def report(status, name, detail=""):
    global failures
    failures += status == "FAIL"
    print(f"{status:<4} {name}" + (f": {detail}" if detail else ""))


def check(name, ok, detail=""):
    report("PASS" if ok else "FAIL", name, detail)
    return ok


def call(tool, **args):
    """POST /api/tools/<tool> -> the tool's result dict (also on HTTP 4xx/5xx)."""
    req = urllib.request.Request(
        f"{BASE}/api/tools/{tool}",
        data=json.dumps(args).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ['MCP_API_KEY']}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
    data = json.loads(body or b"{}")
    return data.get("data", data)


def disabled(res):
    """REST's unknown-tool reply (e.g. removed by DISABLED_TOOLS) lists the available tools."""
    return "available_tools" in res


def err(res):
    return str(res.get("error") or res.get("message") or "")


def new_id(res):
    ok = res.get("succeeded") or [{}]
    return ok[0].get("new_message_id")


def folder_id(path):
    """Id of ``path`` (e.g. Inbox/MCP-Smoke) via list_folders under its standard head."""
    head, *rest = path.split("/")
    node = call("list_folders", parent_folder=head.lower(), depth=len(rest) + 1).get("folder_tree") or {}
    for part in rest:
        node = next((c for c in node.get("children", []) if c.get("name", "").lower() == part.lower()), None)
        if node is None:
            return None
    return node.get("id")


def readonly():
    ctx = {}
    try:
        with urllib.request.urlopen(f"{BASE}/health", timeout=10) as r:
            check("health", r.status == 200, str(r.status))
    except Exception as e:
        report("FAIL", "health", str(e))
        sys.exit(1)

    res = call("list_folders", depth=2)
    check("list_folders sees subfolders", res.get("success") and res.get("total_folders", 0) > 1,
          f"{res.get('total_folders')} folders {err(res)}")

    rel = SMOKE_FOLDER.split("/", 1)[1].lower()  # "mcp-smoke/nested"
    res = call("find_folder", query=SMOKE_FOLDER.rsplit("/", 1)[1], match_mode="exact")
    if disabled(res):
        report("SKIP", "find_folder", "disabled in DISABLED_TOOLS")
    else:
        paths = [m.get("path", "") for m in res.get("matches", [])]
        check("find_folder finds the test folder", any(p.lower().endswith(rel) for p in paths),
              f"matches={paths} {err(res)}")

    ctx["parent_id"] = folder_id(SMOKE_FOLDER.rsplit("/", 1)[0])
    if check("test folder exists", bool(ctx["parent_id"]), SMOKE_FOLDER):
        res = call("list_folders", parent_folder_id=ctx["parent_id"], depth=1)
        check("folder lookup by id", res.get("success"), err(res))

    res = call("list_categories")
    ctx["categories"] = res.get("categories") or []
    check("list_categories", res.get("success"), f"{len(ctx['categories'])} categories {err(res)}")

    res = call("read_emails", folder="inbox", max_results=1, include_body=False)
    emails = res.get("emails") or []
    if not emails:
        report("SKIP", "search_by_conversation", "inbox is empty")
    else:
        res = call("search_by_conversation", message_id=emails[0]["message_id"], max_results=5)
        if disabled(res):
            report("SKIP", "search_by_conversation", "disabled in DISABLED_TOOLS")
        else:
            check("search_by_conversation finds the thread",
                  res.get("success") and len(res.get("items") or []) >= 1, err(res))

    # Input validation — rejected before any mailbox access.
    res = call("move_email", destination_folder="inbox")
    check("move_email requires message_ids", not res.get("success") and "message_ids" in err(res), err(res))
    res = call("move_email", message_ids=[f"bogus-{i}" for i in range(11)], destination_folder="inbox")
    check("batch cap of 10", not res.get("success") and "Too many" in err(res), err(res))
    res = call("update_email", message_ids=["bogus"], add_categories=["__smoke_no_such_category__"])
    if res.get("warning"):
        report("WARN", "category validation", res["warning"])
    else:
        check("unknown category rejected", "Unknown categories" in err(res), err(res))
    return ctx


def mutate(ctx):
    me = os.environ.get("EWS_EMAIL")
    if not me:
        report("FAIL", "mutate", "EWS_EMAIL not set (source .env first)")
        return
    subject = f"[MCP-SMOKE] {time.strftime('%Y-%m-%d %H:%M:%S')}"
    res = call("send_email", to=[me], subject=subject, body="MCP smoke test. Safe to delete.")
    if not check("send test email to self", res.get("success"), err(res)):
        return

    first = None
    for _ in range(12):
        time.sleep(5)
        emails = call("read_emails", folder="inbox", max_results=20, include_body=False).get("emails") or []
        first = next((e["message_id"] for e in emails if e.get("subject") == subject), None)
        if first:
            break
    if not check("test email arrived", bool(first), subject):
        return
    sent = call("read_emails", folder="sent", max_results=20, include_body=False).get("emails") or []
    sent_copy = next((e["message_id"] for e in sent if e.get("subject") == subject), None)
    mid, draft = first, None
    try:
        res = call("move_email", message_ids=[mid], destination_folder=SMOKE_FOLDER)
        if check("move by path", res.get("success") and new_id(res), err(res)):
            mid = new_id(res)
        if ctx.get("parent_id"):
            res = call("move_email", message_ids=[mid], destination_folder_id=ctx["parent_id"])
            if check("move by folder id", res.get("success") and new_id(res), err(res)):
                mid = new_id(res)

        if ctx.get("categories"):
            cat = ctx["categories"][0]["name"]
            res = call("update_email", message_ids=[mid], add_categories=[cat.upper()])
            got = ((res.get("succeeded") or [{}])[0]).get("categories") or []
            check("add category (case-insensitive)", res.get("success") and cat in got, f"{got} {err(res)}")
            res = call("update_email", message_ids=[mid], remove_categories=[cat])
            got = ((res.get("succeeded") or [{}])[0]).get("categories")
            check("remove category", res.get("success") and cat not in (got or []), f"{got} {err(res)}")
        else:
            report("SKIP", "categories", "master list empty or unreadable")

        res = call("create_reply_draft", message_id=mid, body="MCP smoke draft. Safe to delete.")
        if check("create_reply_draft", res.get("success"), err(res)):
            draft = res.get("message_id")

        res = call("archive_email", message_ids=[mid])
        if check("archive_email", res.get("success") and new_id(res), err(res)):
            mid = new_id(res)
    finally:
        # Cleanup doubles as the partial-failure check: `first` is the email's
        # original id, gone since the first move -> exactly one per-item failure.
        live = [i for i in (mid, draft, sent_copy) if i and i != first]
        res = call("move_email", message_ids=live + [first], destination_folder="deleted")
        moved = {s["message_id"] for s in res.get("succeeded") or []}
        check("batch partial failure is per-item",
              res.get("success") is False and moved == set(live) and len(res.get("failed") or []) == 1,
              f"succeeded={len(moved)} failed={len(res.get('failed') or [])} {err(res)}")
        for i in set(live) - moved:  # leftovers if the batch call misbehaved
            call("move_email", message_ids=[i], destination_folder="deleted")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mutate", action="store_true", help="also run the checks that change the mailbox")
    args = ap.parse_args()
    if not os.environ.get("MCP_API_KEY"):
        sys.exit("MCP_API_KEY not set: run `set -a; source .env; set +a` first")
    ctx = readonly()
    if args.mutate:
        mutate(ctx)
    print("FAILED" if failures else "OK", f"({failures} failure(s))")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
