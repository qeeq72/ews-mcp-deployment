#!/usr/bin/env python3
"""Live attachment-integrity test against a running ews-mcp deployment.

Runs ON the deployment machine (reads MCP_API_KEY from the environment,
which the caller loads from .env). Talks to the REST surface
(POST /api/tools/<name>) — the same tool implementations as MCP.

Flow: guard rejection (truncated + sha-mismatch) -> send self-mail with
2 attachments (expected_size/sha provided) -> find it in Inbox ->
get_email_details (attachment_details sha256) -> list_attachments ->
download_attachment (byte sha256) -> read_attachment (text) ->
get_email_mime -> add_attachment (3rd file) -> delete_attachment (back
to 2). Test mail is LEFT in the mailbox (delete_email is disabled);
the subject is printed for manual cleanup.
"""
import base64
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("BASE", "http://127.0.0.1:8000")
KEY = os.environ["MCP_API_KEY"]
MAILBOX = os.environ["TEST_MAILBOX"]
# IMPERSONATE=1 -> pass target_mailbox=MAILBOX on every call (personal-account
# test). Unset -> run as the deployment's own service mailbox.
IMPERSONATE = os.environ.get("IMPERSONATE") == "1"


def tm():
    return {**tm()} if IMPERSONATE else {}

RESULTS = []


def check(name, ok, info=""):
    RESULTS.append((name, ok, info))
    print(("PASS " if ok else "FAIL ") + name + ((" — " + info) if info else ""), flush=True)


def call(tool, args, timeout=120):
    req = urllib.request.Request(
        BASE + "/api/tools/" + tool,
        data=json.dumps(args).encode(),
        headers={"Authorization": "Bearer " + KEY,
                 "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw[:500]}
    except Exception as e:
        return -1, {"error": f"{type(e).__name__}: {e}"}


def find_key(obj, key):
    """Recursive search for the first occurrence of key in nested JSON."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def b64(b):
    return base64.b64encode(b).decode()


def main():
    ts = time.strftime("%Y%m%d-%H%M%S")
    subject = f"MCP-ATTACH-TEST-{ts}"

    txt = f"attachment integrity test {ts}\nsecond line\n".encode()
    txt_sha = hashlib.sha256(txt).hexdigest()
    # Minimal but structurally valid PDF (passes magic check).
    pdf = (b"%PDF-1.4\n"
           b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
           b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
           b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
           b"trailer<</Root 1 0 R/Size 4>>\n%%EOF\n")
    pdf_sha = hashlib.sha256(pdf).hexdigest()
    extra = f"extra attachment (add_attachment test {ts})\n".encode()
    extra_sha = hashlib.sha256(extra).hexdigest()

    # 0. health
    try:
        with urllib.request.urlopen(BASE + "/health", timeout=10) as r:
            health = json.loads(r.read().decode())
        check("health", health.get("status") == "ok", f"tools={health.get('tools')}")
    except Exception as e:
        check("health", False, str(e))
        sys.exit(1)

    # 1. Guard: truncated base64 must be rejected. Cut so the length is NOT
    # a multiple of 4 — a cut at a 4-char boundary stays structurally valid
    # base64 (decodes to garbage) and the guard correctly passes it for
    # extension-less types without expected_size/sha.
    good = b64(txt)
    truncated = good[: len(good) - 5]
    st, body = call("send_email", {
        "to": [MAILBOX], "subject": subject + "-TRUNC", "body": "x",
        **tm(),
        "inline_attachments": [{"file_name": "trunc.txt", "file_content": truncated}],
    })
    blob = json.dumps(body).lower()
    check("guard rejects truncated payload",
          st >= 400 and ("trunc" in blob or "corrupt" in blob),
          f"HTTP {st}")

    # 2. Guard: sha mismatch must be rejected
    st, body = call("send_email", {
        "to": [MAILBOX], "subject": subject + "-SHAMISMATCH", "body": "x",
        **tm(),
        "inline_attachments": [{
            "file_name": "mismatch.txt", "file_content": good,
            "expected_size_bytes": len(txt),
            "expected_sha256": "0" * 64,
        }],
    })
    check("guard rejects sha256 mismatch", st >= 400, f"HTTP {st}")

    # 3. Real send with two attachments + expected_* fields
    st, body = call("send_email", {
        "to": [MAILBOX], "subject": subject,
        "body": "Attachment integrity test — safe to delete. (auto-generated)",
        **tm(),
        "inline_attachments": [
            {"file_name": "test.txt", "file_content": b64(txt),
             "content_type": "text/plain",
             "expected_size_bytes": len(txt), "expected_sha256": txt_sha},
            {"file_name": "test.pdf", "file_content": b64(pdf),
             "content_type": "application/pdf",
             "expected_size_bytes": len(pdf), "expected_sha256": pdf_sha},
        ],
    })
    check("send_email with 2 attachments", st == 200, f"HTTP {st}")

    # 4. Find the sent message (poll up to 90 s). Primary folder is Sent
    # Items — when TEST_MAILBOX is the recipient (not the sender) the copy
    # lands only there; the sender's own Inbox copy is the fallback.
    mid = None
    for _ in range(30):
        for folder in ("sent", "inbox"):
            st, body = call("read_emails", {
                "folder": folder, "max_results": 50,
                "include_body": False, **tm()})
            items = find_key(body, "emails") or find_key(body, "items") or []
            for it in items:
                if isinstance(it, dict) and it.get("subject") == subject:
                    mid = it.get("message_id")
                    break
            if mid:
                break
        if mid:
            break
        time.sleep(3)
    check("message found via read_emails (sent/inbox)", bool(mid), mid or "not found in 90 s")
    if not mid:
        print(f"\nLEFTOVER: subject '{subject}' may have been sent; check mailbox.")
        sys.exit(1)

    # 5. get_email_details -> attachment_details with real sizes + sha256
    st, body = call("get_email_details", {"message_id": mid, **tm()})
    details = find_key(body, "attachment_details") or []
    by_name = {d.get("name"): d for d in details if isinstance(d, dict)}
    ok_txt = (by_name.get("test.txt", {}).get("sha256") == txt_sha
              and by_name.get("test.txt", {}).get("size") == len(txt))
    ok_pdf = (by_name.get("test.pdf", {}).get("sha256") == pdf_sha
              and by_name.get("test.pdf", {}).get("size") == len(pdf))
    check("get_email_details: test.txt size+sha256", ok_txt,
          json.dumps(by_name.get("test.txt")))
    check("get_email_details: test.pdf size+sha256", ok_pdf,
          json.dumps(by_name.get("test.pdf")))

    # 6. list_attachments -> ids
    st, body = call("list_attachments", {"message_id": mid, **tm()})
    atts = find_key(body, "attachments") or []
    att_by_name = {}
    for a in atts:
        if isinstance(a, dict) and a.get("name"):
            att_by_name[a["name"]] = a
    txt_id = (att_by_name.get("test.txt") or {}).get("attachment_id") or (att_by_name.get("test.txt") or {}).get("id")
    check("list_attachments: 2 attachments with ids",
          len(att_by_name) >= 2 and bool(txt_id),
          f"names={sorted(att_by_name)}")

    # 7. download_attachment -> byte-exact sha256
    st, body = call("download_attachment", {
        "message_id": mid, "attachment_id": txt_id,
        "return_as": "base64", **tm()})
    content_b64 = find_key(body, "content_base64")
    downloaded = base64.b64decode(content_b64) if content_b64 else b""
    check("download_attachment: bytes match (sha256)",
          hashlib.sha256(downloaded).hexdigest() == txt_sha,
          f"{len(downloaded)} bytes")

    # 8. read_attachment -> extracted text contains the marker
    st, body = call("read_attachment", {
        "message_id": mid, "attachment_name": "test.txt", **tm()})
    blob = json.dumps(body)
    check("read_attachment: text content extracted", ts in blob, f"HTTP {st}")

    # 9. get_email_mime -> raw MIME (base64-encoded) mentions the attachment
    st, body = call("get_email_mime", {"message_id": mid, **tm()})
    mime_b64 = find_key(body, "mime_content_base64")
    mime_text = base64.b64decode(mime_b64).decode(errors="replace") if mime_b64 else ""
    check("get_email_mime: decoded MIME contains attachment name",
          "test.txt" in mime_text, f"HTTP {st}, mime {len(mime_text)} chars")

    # 10. add_attachment -> third file on the received mail
    st, body = call("add_attachment", {
        "message_id": mid, "file_name": "extra.txt", "file_content": b64(extra),
        "expected_size_bytes": len(extra), "expected_sha256": extra_sha,
        **tm()})
    added_ok = st == 200
    check("add_attachment: 3rd file accepted", added_ok,
          "" if added_ok else json.dumps(body)[:300])

    extra_id = None
    if added_ok:
        st, body = call("list_attachments", {"message_id": mid, **tm()})
        atts = find_key(body, "attachments") or []
        for a in atts:
            if isinstance(a, dict) and a.get("name") == "extra.txt":
                extra_id = a.get("attachment_id") or a.get("id")
        st, body = call("get_email_details", {"message_id": mid, **tm()})
        details = find_key(body, "attachment_details") or []
        by_name = {d.get("name"): d for d in details if isinstance(d, dict)}
        check("add_attachment: visible in details with sha256",
              by_name.get("extra.txt", {}).get("sha256") == extra_sha,
              json.dumps(by_name.get("extra.txt")))

        # 11. delete_attachment -> back to two
        if extra_id:
            st, body = call("delete_attachment", {
                "message_id": mid, "attachment_id": extra_id, **tm()})
            st2, body2 = call("get_email_details", {"message_id": mid, **tm()})
            details = find_key(body2, "attachment_details") or []
            names = sorted(d.get("name") for d in details if isinstance(d, dict))
            check("delete_attachment: removed, back to 2",
                  st == 200 and "extra.txt" not in names, f"HTTP {st}, names={names}")
        else:
            check("delete_attachment: removed, back to 2", False, "extra.txt id not found")

    # Summary
    fails = [r for r in RESULTS if not r[1]]
    print(f"\n== {len(RESULTS) - len(fails)}/{len(RESULTS)} passed ==")
    print(f"LEFTOVER test mail (delete manually; delete_email is disabled): "
          f"subject='{subject}', message_id={mid}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()