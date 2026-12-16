#!/usr/bin/env python3
"""Offline tests for patches/attachment_guard.py and the attachment PATCH
blocks in patches/email_tools.py (attachment-truncation fixes).

Runs INSIDE the pinned image with the patches mounted exactly as in
docker-compose.yml, --network none and dummy env (no .env, no EWS access,
no real mailbox touched):

    cd /Users/maslovve/Utils/outlook-mcp
    docker run --rm --network none \\
      -e MCP_API_KEY=test-key -e EWS_EMAIL=test@example.com \\
      -e EWS_CLIENT_ID=dummy -e EWS_CLIENT_SECRET=dummy -e EWS_TENANT_ID=dummy \\
      -e ENABLE_AI=false -e ENABLE_SEMANTIC_SEARCH=false \\
      -e DISABLED_TOOLS=delete_email,delete_contact,manage_folder \\
      -v "$PWD/patches/config.py:/app/src/config.py:ro" \\
      -v "$PWD/patches/auth.py:/app/src/auth.py:ro" \\
      -v "$PWD/patches/ews_client.py:/app/src/ews_client.py:ro" \\
      -v "$PWD/patches/main.py:/app/src/main.py:ro" \\
      -v "$PWD/patches/online_meeting.py:/app/src/online_meeting.py:ro" \\
      -v "$PWD/patches/calendar_links.py:/app/src/calendar_links.py:ro" \\
      -v "$PWD/patches/archive_email.py:/app/src/archive_email.py:ro" \\
      -v "$PWD/patches/folder_resolve_patch.py:/app/src/folder_resolve_patch.py:ro" \\
      -v "$PWD/patches/categories.py:/app/src/categories.py:ro" \\
      -v "$PWD/patches/attachment_guard.py:/app/src/attachment_guard.py:ro" \\
      -v "$PWD/patches/email_tools.py:/app/src/tools/email_tools.py:ro" \\
      -v "$PWD/patches/calendar_tools.py:/app/src/tools/calendar_tools.py:ro" \\
      -v "$PWD/scripts:/app/scripts:ro" \\
      --entrypoint python ghcr.io/azizmazrou/ews-mcp:sha-d8023be \\
      /app/scripts/test_attachment_guard.py

Exit code 0 = all tests passed, 1 = at least one failure (details printed).
"""

import asyncio
import base64
import hashlib
import io
import json
import os
import sys
import zipfile

FAILURES = []
PASSES = []


def check(name, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 — test harness
        FAILURES.append((name, f"{type(exc).__name__}: {exc}"))
        print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
    else:
        PASSES.append(name)
        print(f"ok    {name}")


def assert_eq(actual, expected, label=""):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def assert_raises(fn, exc_type, label="", contains=None):
    try:
        fn()
    except exc_type as exc:
        if contains and contains.lower() not in str(exc).lower():
            raise AssertionError(
                f"{label}: error message {str(exc)!r} does not contain {contains!r}"
            )
        return exc
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(f"{label}: wrong exception {type(exc).__name__}: {exc}")
    raise AssertionError(f"{label}: no {exc_type.__name__} raised")


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

def make_zip_bytes(payload=b"hello attachment world") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", payload)
    return buf.getvalue()


ZIP_BYTES = make_zip_bytes()
ZIP_B64 = base64.b64encode(ZIP_BYTES).decode()
# Simulate the incident: base64 clipped at a 4-char boundary (decodes cleanly
# into a short, corrupt fragment — exactly what upstream accepted).
TRUNCATED_B64 = ZIP_B64[: max(4, (len(ZIP_B64) * 44) // 1000 // 4 * 4)]
DOCX_SHA = hashlib.sha256(ZIP_BYTES).hexdigest()

# Import the mounted package (sys.path has /app; package dir is /app/src)
sys.path.insert(0, "/app")
import src.attachment_guard as guard  # noqa: E402
from src.exceptions import ToolExecutionError  # noqa: E402
from src.utils import INLINE_ATTACHMENTS_SCHEMA  # noqa: E402


class FakeMessage:
    def __init__(self):
        self.attached = []

    def attach(self, att):
        self.attached.append(att)


# --------------------------------------------------------------------------
# 1. strict_b64_decode
# --------------------------------------------------------------------------

def t_decode_valid():
    data = guard.strict_b64_decode(ZIP_B64, file_name="a.docx")
    assert_eq(data, ZIP_BYTES, "valid b64")


def t_decode_whitespace():
    spaced = "\n".join(ZIP_B64[i:i + 76] for i in range(0, len(ZIP_B64), 76))
    data = guard.strict_b64_decode(spaced, file_name="a.docx")
    assert_eq(data, ZIP_BYTES, "whitespace-wrapped b64")


def t_decode_urlsafe():
    # b'\xfb\xff\xfe' encodes as '+/8+' standard / '-_8-' url-safe
    raw = b"\xfb\xff\xfe"
    std = base64.b64encode(raw).decode()
    url = base64.urlsafe_b64encode(raw).decode()
    assert "-" in url or "_" in url, "fixture should produce URL-safe chars"
    assert_eq(guard.strict_b64_decode(url, file_name="x.bin"), raw, "url-safe b64")
    assert_eq(guard.strict_b64_decode(std, file_name="x.bin"), raw, "standard b64")


def t_decode_bad_padding():
    # Remainder 2/3 after whitespace strip = truncated payload (missing padding)
    assert_raises(
        lambda: guard.strict_b64_decode("QUJDQU", file_name="a.docx"),
        ToolExecutionError, "remainder-2", contains="truncated",
    )
    assert_raises(
        lambda: guard.strict_b64_decode("QUI", file_name="a.docx"),
        ToolExecutionError, "remainder-3", contains="truncated",
    )
    assert_raises(
        lambda: guard.strict_b64_decode("QQ", file_name="a.docx"),
        ToolExecutionError, "remainder-2 short", contains="truncated",
    )


def t_decode_invalid_chars():
    assert_raises(
        lambda: guard.strict_b64_decode("Q@#B", file_name="a.docx"),
        ToolExecutionError, "invalid chars", contains="invalid base64",
    )


def t_decode_non_string():
    assert_raises(
        lambda: guard.strict_b64_decode(12345, file_name="a.docx"),
        ToolExecutionError, "non-str content",
    )


def t_decode_empty_result():
    assert_raises(
        lambda: guard.strict_b64_decode("", file_name="a.docx"),
        ToolExecutionError, "empty payload", contains="0 bytes",
    )


# --------------------------------------------------------------------------
# 2. check_content_format
# --------------------------------------------------------------------------

def t_format_zip_ok():
    guard.check_content_format("report.docx", ZIP_BYTES)  # must not raise
    guard.check_content_format("report.XLSX", ZIP_BYTES)  # case-insensitive ext
    guard.check_content_format("archive.zip", ZIP_BYTES)


def t_format_zip_truncated_tail():
    # Leading PK magic intact, central directory cut off — the 2026-12-16 incident shape
    half = ZIP_BYTES[: len(ZIP_BYTES) // 2]
    assert half.startswith(b"PK\x03\x04"), "fixture: magic must survive truncation"
    assert_raises(
        lambda: guard.check_content_format("report.docx", half),
        ToolExecutionError, "tail-truncated docx", contains="truncated or corrupt",
    )


def t_format_zip_middle_dropped():
    # LLM elided a chunk from the MIDDLE of the base64 (4-char aligned, so it
    # still decodes): head magic + tail central directory survive, namelist()
    # passes — only the per-member CRC check (testzip) catches it.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(3):
            zf.writestr(f"word/part{i}.xml", os.urandom(8000))
    b64 = base64.b64encode(buf.getvalue()).decode()
    mid = len(b64) // 2 // 4 * 4
    data = base64.b64decode(b64[:mid] + b64[mid + 400:], validate=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.namelist()  # fixture: central directory must still parse
    assert_raises(
        lambda: guard.check_content_format("report2.docx", data),
        ToolExecutionError, "middle-dropped docx", contains="truncated or corrupt",
    )


def t_format_zip_no_magic():
    assert_raises(
        lambda: guard.check_content_format("a.docx", b"XXXX" + ZIP_BYTES[4:]),
        ToolExecutionError, "no zip magic", contains="ZIP magic",
    )


def t_format_pdf():
    guard.check_content_format("doc.pdf", b"%PDF-1.4 blah")
    assert_raises(
        lambda: guard.check_content_format("doc.pdf", b"NOT A PDF AT ALL"),
        ToolExecutionError, "bad pdf", contains="signature",
    )


def t_format_images():
    guard.check_content_format("img.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)
    assert_raises(
        lambda: guard.check_content_format("img.png", b"\x00\x01\x02\x03"),
        ToolExecutionError, "bad png",
    )
    guard.check_content_format("img.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 10)
    guard.check_content_format("anim.gif", b"GIF89a" + b"\x00" * 10)


def t_format_unknown_ext_passthrough():
    # No signature known for .txt/.html/.csv — truncation cannot be detected
    # here (that is what expected_sha256 and the size warning are for).
    guard.check_content_format("notes.txt", b"any bytes whatsoever")
    guard.check_content_format("page.html", b"<html>trunc...")
    guard.check_content_format("noext", b"\x00\xff")


def t_format_onepkg():
    guard.check_content_format("pkg.onepkg", b"\xd0\xcf\x11\xe0" + b"\x00" * 8)
    assert_raises(
        lambda: guard.check_content_format("pkg.onepkg", b"PK\x03\x04xxxx"),
        ToolExecutionError, "bad onepkg",
    )


# --------------------------------------------------------------------------
# 3. validate_entry
# --------------------------------------------------------------------------

def t_entry_skip_semantics():
    # Upstream skips entries without file_name/file_content — kept.
    assert_eq(guard.validate_entry({}), None, "empty entry")
    assert_eq(guard.validate_entry({"file_name": "a.docx"}), None, "no content")
    assert_eq(guard.validate_entry({"file_content": ZIP_B64}), None, "no name")


def t_entry_non_dict():
    assert_raises(
        lambda: guard.validate_entry(["file_name"]),
        ToolExecutionError, "non-dict entry",
    )


def t_entry_ok_and_meta():
    rec = guard.validate_entry({"file_name": "report.docx", "file_content": ZIP_B64})
    assert_eq(rec["size_bytes"], len(ZIP_BYTES), "size")
    assert_eq(rec["sha256"], DOCX_SHA, "sha256")
    assert_eq(rec["integrity_verified"], False, "unverified by default")
    assert_eq(rec["content_type"], "application/octet-stream", "default mime")


def t_entry_expected_size():
    ok = guard.validate_entry({
        "file_name": "r.docx", "file_content": ZIP_B64,
        "expected_size_bytes": len(ZIP_BYTES),
    })
    assert_eq(ok["integrity_verified"], True, "verified flag")
    assert_raises(
        lambda: guard.validate_entry({
            "file_name": "r.docx", "file_content": ZIP_B64,
            "expected_size_bytes": len(ZIP_BYTES) + 1,
        }),
        ToolExecutionError, "size mismatch", contains="does not match the file on disk",
    )


def t_entry_expected_sha():
    ok = guard.validate_entry({
        "file_name": "r.docx", "file_content": ZIP_B64,
        "expected_sha256": DOCX_SHA.upper(),  # normalization: case-insensitive
    })
    assert_eq(ok["integrity_verified"], True, "verified flag")
    assert_raises(
        lambda: guard.validate_entry({
            "file_name": "r.docx", "file_content": ZIP_B64,
            "expected_sha256": "0" * 64,
        }),
        ToolExecutionError, "sha mismatch", contains="SHA-256 mismatch",
    )


def t_entry_truncated_incident_shape():
    # The incident payload: base64 clipped at a 4-char boundary decodes
    # cleanly but the DOCX is corrupt — must be rejected.
    assert_eq(len(TRUNCATED_B64) % 4, 0, "incident fixture clips on a 4-boundary")
    assert_raises(
        lambda: guard.validate_entry({"file_name": "report.docx",
                                      "file_content": TRUNCATED_B64}),
        ToolExecutionError, "incident truncation", contains="truncated or corrupt",
    )


# --------------------------------------------------------------------------
# 4. attach_inline_files_guarded
# --------------------------------------------------------------------------

def t_attach_int_semantics():
    res = guard.attach_inline_files_guarded(FakeMessage(), [])
    assert_eq(int(res), 0, "empty list count")
    assert_eq(res + 1, 1, "int arithmetic")
    assert_eq(json.dumps({"c": res}), '{"c": 0}', "json serialization")


def t_attach_valid():
    msg = FakeMessage()
    res = guard.attach_inline_files_guarded(msg, [
        {"file_name": "r.docx", "file_content": ZIP_B64},
        {"file_name": "note.txt", "file_content": base64.b64encode(b"hi").decode()},
    ])
    assert_eq(int(res), 2, "count")
    assert_eq(len(msg.attached), 2, "attached")
    assert_eq(msg.attached[0].content, ZIP_BYTES, "bytes preserved")
    assert_eq([m["name"] for m in res.meta], ["r.docx", "note.txt"], "meta names")
    assert_eq(res.meta[0]["sha256"], DOCX_SHA, "meta sha256")
    assert_eq(res.meta[1]["size_bytes"], 2, "meta size")


def t_attach_all_or_nothing():
    msg = FakeMessage()
    assert_raises(
        lambda: guard.attach_inline_files_guarded(msg, [
            {"file_name": "ok.txt", "file_content": base64.b64encode(b"x").decode()},
            {"file_name": "bad.docx", "file_content": TRUNCATED_B64},
        ]),
        ToolExecutionError, "mixed batch",
    )
    assert_eq(msg.attached, [], "nothing attached on failure")


def t_attach_warning_large_unverified():
    big = os.urandom(60 * 1024)
    big_b64 = base64.b64encode(big).decode()
    msg = FakeMessage()
    res = guard.attach_inline_files_guarded(msg, [
        {"file_name": "page.html", "file_content": big_b64},
    ])
    assert_eq(len(res.warnings), 1, "warning raised for >50KB unverified")
    assert_eq(res.meta[0]["integrity_verified"], False, "unverified flag")

    msg2 = FakeMessage()
    res2 = guard.attach_inline_files_guarded(msg2, [
        {"file_name": "page.html", "file_content": big_b64,
         "expected_sha256": hashlib.sha256(big).hexdigest()},
    ])
    assert_eq(len(res2.warnings), 0, "no warning when hash verified")
    assert_eq(res2.meta[0]["integrity_verified"], True, "verified flag")


def t_attach_content_id():
    msg = FakeMessage()
    res = guard.attach_inline_files_guarded(msg, [
        {"file_name": "sig image.png", "file_content":
            base64.b64encode(b"\x89PNG\r\n\x1a\nxxx").decode(), "is_inline": True},
    ])
    att = msg.attached[0]
    assert att.is_inline is True
    assert att.content_id, "auto content-id generated for inline"
    assert " " not in att.content_id and "<" not in att.content_id

    msg2 = FakeMessage()
    guard.attach_inline_files_guarded(msg2, [
        {"file_name": "sig.png", "file_content":
            base64.b64encode(b"\x89PNG\r\n\x1a\nxxx").decode(),
         "is_inline": True, "content_id": "custom-cid"},
    ])
    assert_eq(msg2.attached[0].content_id, "custom-cid", "explicit content-id kept")


def t_attach_skip_entries():
    msg = FakeMessage()
    res = guard.attach_inline_files_guarded(msg, [
        {},
        {"file_name": "r.docx", "file_content": ZIP_B64},
    ])
    assert_eq(int(res), 1, "skipped entry not counted")
    assert_eq(len(res.meta), 1, "meta only for attached")


# --------------------------------------------------------------------------
# 5. apply() — rebinds, schema extension, add_attachment hardening
# --------------------------------------------------------------------------

def t_apply_rebinds():
    import src.tools.email_tools as et
    import src.tools.email_tools_draft as etd
    import src.tools.calendar_tools as ct

    guard.apply()
    for mod in (et, etd, ct):
        assert mod.attach_inline_files is guard.attach_inline_files_guarded, \
            f"{mod.__name__}.attach_inline_files not rebound"
    # Idempotent: a second apply() must not double-wrap or unbind
    guard.apply()
    for mod in (et, etd, ct):
        assert mod.attach_inline_files is guard.attach_inline_files_guarded


def t_apply_schema_extension():
    items = INLINE_ATTACHMENTS_SCHEMA["inline_attachments"]["items"]
    props = items["properties"]
    assert "expected_size_bytes" in props, "expected_size_bytes missing from shared schema"
    assert "expected_sha256" in props, "expected_sha256 missing from shared schema"


def _dummy_client():
    from src.config import Settings
    from src.auth import AuthHandler
    from src.ews_client import EWSClient
    return EWSClient(Settings(), AuthHandler(Settings()))


def t_send_email_schema_has_expected():
    import src.tools.email_tools as et
    schema = et.SendEmailTool(_dummy_client()).get_schema()
    props = schema["inputSchema"]["properties"]["inline_attachments"]["items"]["properties"]
    assert "expected_sha256" in props and "expected_size_bytes" in props, \
        "send_email schema missing expected_* params"


def t_add_attachment_hardened():
    import src.tools.attachment_tools as at
    tool = at.AddAttachmentTool(_dummy_client())
    assert getattr(at.AddAttachmentTool.execute, "_attachment_guard_wrapped", False), \
        "AddAttachmentTool.execute not wrapped"
    props = tool.get_schema()["inputSchema"]["properties"]
    assert "expected_sha256" in props and "expected_size_bytes" in props, \
        "add_attachment schema missing expected_* params"


def t_add_attachment_rejects_truncated():
    # Validation must fire BEFORE any EWS access (network is off in this
    # container — a pass-through would hang/fail on connect).
    import src.tools.attachment_tools as at
    tool = at.AddAttachmentTool(_dummy_client())
    assert_raises(
        lambda: asyncio.run(tool.execute(
            message_id="some-id", file_name="report.docx",
            file_content=TRUNCATED_B64,
        )),
        ToolExecutionError, "add_attachment truncated", contains="truncated or corrupt",
    )
    assert_raises(
        lambda: asyncio.run(tool.execute(
            message_id="some-id", file_name="r.docx", file_content=ZIP_B64,
            expected_sha256="f" * 64,
        )),
        ToolExecutionError, "add_attachment sha mismatch", contains="SHA-256 mismatch",
    )


# --------------------------------------------------------------------------
# 6. register_tools smoke (full startup wiring, no EWS connection)
# --------------------------------------------------------------------------

def t_register_tools():
    from src.main import EWSMCPServer
    server = EWSMCPServer()
    server.register_tools()
    # 69 tools registered with an empty DISABLED_TOOLS; the production
    # blocklist (delete_email, delete_contact, manage_folder — see .env.example)
    # drops 3 → 66, the count documented in CLAUDE.md.
    n = len(server.tools)
    if n != 66:
        raise AssertionError(f"expected 66 tools (with production DISABLED_TOOLS), got {n}: {sorted(server.tools)}")
    for blocked in ("delete_email", "delete_contact", "manage_folder"):
        assert blocked not in server.tools, f"{blocked} should be blocked by DISABLED_TOOLS"
    for required in ("send_email", "add_attachment", "get_email_details",
                     "create_online_meeting", "archive_email", "list_categories"):
        assert required in server.tools, f"tool {required} missing"
    # send_email schema served to clients must carry the expected_* params
    props = server.tools["send_email"].get_schema()["inputSchema"]["properties"][
        "inline_attachments"]["items"]["properties"]
    assert "expected_sha256" in props and "expected_size_bytes" in props
    # and the guarded attach must be what the registered tools use
    import src.tools.email_tools as et
    assert et.attach_inline_files is guard.attach_inline_files_guarded


# --------------------------------------------------------------------------

def main():
    tests = [
        ("decode: valid", t_decode_valid),
        ("decode: whitespace", t_decode_whitespace),
        ("decode: url-safe", t_decode_urlsafe),
        ("decode: bad padding rejected", t_decode_bad_padding),
        ("decode: invalid chars rejected", t_decode_invalid_chars),
        ("decode: non-string rejected", t_decode_non_string),
        ("decode: empty payload rejected", t_decode_empty_result),
        ("format: zip ok", t_format_zip_ok),
        ("format: zip tail-truncated rejected", t_format_zip_truncated_tail),
        ("format: zip middle-dropped rejected", t_format_zip_middle_dropped),
        ("format: zip missing magic rejected", t_format_zip_no_magic),
        ("format: pdf", t_format_pdf),
        ("format: images", t_format_images),
        ("format: unknown ext passthrough", t_format_unknown_ext_passthrough),
        ("format: onepkg", t_format_onepkg),
        ("entry: skip semantics", t_entry_skip_semantics),
        ("entry: non-dict rejected", t_entry_non_dict),
        ("entry: ok + meta", t_entry_ok_and_meta),
        ("entry: expected_size", t_entry_expected_size),
        ("entry: expected_sha256", t_entry_expected_sha),
        ("entry: incident truncation rejected", t_entry_truncated_incident_shape),
        ("attach: int semantics", t_attach_int_semantics),
        ("attach: valid batch", t_attach_valid),
        ("attach: all-or-nothing", t_attach_all_or_nothing),
        ("attach: large unverified warning", t_attach_warning_large_unverified),
        ("attach: content_id handling", t_attach_content_id),
        ("attach: skip entries", t_attach_skip_entries),
        ("apply: rebinds + idempotent", t_apply_rebinds),
        ("apply: shared schema extended", t_apply_schema_extension),
        ("schema: send_email expected_*", t_send_email_schema_has_expected),
        ("add_attachment: hardened + schema", t_add_attachment_hardened),
        ("add_attachment: rejects truncated/sha-mismatch", t_add_attachment_rejects_truncated),
        ("register_tools: 66 tools + guard wired", t_register_tools),
    ]
    for name, fn in tests:
        check(name, fn)

    print()
    print(f"passed: {len(PASSES)}/{len(PASSES) + len(FAILURES)}")
    if FAILURES:
        print("FAILED:")
        for name, err in FAILURES:
            print(f"  - {name}: {err}")
        sys.exit(1)
    print("ALL OK")


if __name__ == "__main__":
    main()