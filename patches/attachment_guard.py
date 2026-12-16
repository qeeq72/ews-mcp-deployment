"""Attachment integrity guard for the EWS MCP deployment.

Fixes the "silent success" failure mode from the 2026-12-16 incident: upstream ``attach_inline_files`` (src/utils.py) and
``AddAttachmentTool`` (src/tools/attachment_tools.py) run ``base64.b64decode``
with no validation, so a base64 payload truncated in transit — e.g. clipped
while passing through an LLM's tool-call arguments (stdout/argument limits cut
~95% of an 81 KB payload in the incident) — decodes into a short, corrupt
file. Exchange accepts it, the tool reports ``success: true``, and the
recipient gets an unopenable attachment.

What ``apply()`` installs (monkey-patches only; no upstream file is replaced):

1. ``attach_inline_files`` is rebound (in every loaded ``src.*`` module that
   imported it — tools/email_tools.py, tools/email_tools_draft.py,
   tools/calendar_tools.py) to a validating drop-in replacement that:
   - strict-decodes each ``file_content`` (whitespace stripped, URL-safe
     alphabet normalised; invalid characters and broken padding are rejected
     with an explicit "truncated or corrupt" error instead of silently
     decoding — note a payload clipped at a 4-char boundary still decodes
     cleanly, which is why the checks below exist);
   - checks the decoded bytes against the file extension where a format has a
     signature: OOXML (DOCX/XLSX/PPTX …) and ZIP must be readable archives —
     every member is CRC-checked (``testzip``), so this catches tail-truncation
     even when the leading ``PK`` magic survived, and a chunk dropped from the
     middle even when the central directory survived;
     PDF/PNG/JPEG/GIF magic-checked;
   - verifies optional ``expected_size_bytes`` / ``expected_sha256`` per entry
     when the caller supplies them (the caller computes both from the file on
     disk, so the server proves end-to-end integrity);
   - validates every entry BEFORE attaching any (all-or-nothing);
   - returns an ``int`` subclass (``AttachResult``) carrying per-attachment
     ``meta`` (name/size_bytes/sha256/is_inline/integrity_verified) and
     ``warnings`` — existing callers keep using it as a plain count; the
     patched send_email surfaces the metadata in its response.
2. ``AddAttachmentTool.execute`` is wrapped: a ``file_content`` payload goes
   through the same strict decode + format + expected-hash checks before the
   original runs; its ``get_schema`` is wrapped to expose the optional
   ``expected_size_bytes`` / ``expected_sha256`` parameters.
3. The shared ``INLINE_ATTACHMENTS_SCHEMA`` (src/utils.py) gains the two
   optional ``expected_*`` item properties, so every tool that spreads it
   (send_email, reply_email, forward_email, draft tools, calendar tools)
   documents them.

Attachments above ``UNVERIFIED_LARGE_BYTES`` (50 KB decoded — the practical
limit for base64 passed through tool-call arguments) that carry no expected
size/hash are sent but flagged in ``warnings``: no server-side check can
prove their integrity (a truncated .txt/.html has no magic bytes to fail on).

Standalone new module — survives image bumps. After a bump confirm:
``attach_inline_files`` and ``_safe_content_id`` still exist in src/utils.py
with the same signatures, ``INLINE_ATTACHMENTS_SCHEMA`` is still a dict with
``inline_attachments.items.properties``, ``AddAttachmentTool`` still lives in
src/tools/attachment_tools.py with a ``file_content`` kwarg, and the modules
that import ``attach_inline_files`` (email_tools, email_tools_draft,
calendar_tools) still bind it at module level.
"""

import base64
import binascii
import hashlib
import io
import logging
import os
import re
import sys
import zipfile
import zlib

from exchangelib import FileAttachment

from .exceptions import ToolExecutionError
from .utils import (
    INLINE_ATTACHMENTS_SCHEMA,
    _safe_content_id,
    attach_inline_files as _orig_attach_inline_files,
)

logger = logging.getLogger(__name__)

# Practical limit for base64 passed through tool-call arguments (LLM context /
# stdout clipping cuts anything larger — see the 2026-12-16 incident). Attachments above this
# that carry no expected_size_bytes/expected_sha256 cannot be proven intact
# server-side and are flagged in the response warnings.
UNVERIFIED_LARGE_BYTES = 50 * 1024

# Extensions whose decoded bytes must form a readable ZIP (Office Open XML).
_ZIP_EXTENSIONS = {
    ".docx", ".docm", ".dotx", ".dotm",
    ".xlsx", ".xlsm", ".xlsb", ".xltx", ".xltm",
    ".pptx", ".pptm", ".ppsx", ".ppsm", ".ppam",
    ".zip",
}

_MAGIC_SIGNATURES = {
    ".pdf": b"%PDF-",
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".gif": b"GIF8",
    ".onepkg": b"\xd0\xcf\x11\xe0",  # OLE compound file
}

_URLSAFE_TABLE = str.maketrans({"-": "+", "_": "/"})

_EXPECTED_SIZE_SCHEMA = {
    "type": "integer",
    "description": (
        "Optional. Expected decoded size in bytes. Verified server-side before "
        "attaching; a mismatch is rejected (catches payloads truncated in "
        "transit). Compute it from the file on disk."
    ),
}
_EXPECTED_SHA_SCHEMA = {
    "type": "string",
    "description": (
        "Optional. Expected SHA-256 hex digest of the decoded file. Verified "
        "server-side before attaching; a mismatch is rejected. Compute it from "
        "the file on disk."
    ),
}


def strict_b64_decode(content, *, file_name):
    """Decode base64 strictly, with an explicit truncation/corruption error.

    Upstream used lenient ``base64.b64decode``: it silently dropped
    non-alphabet characters and only failed when the remainder happened to
    break the padding rules — a payload clipped at a 4-character boundary
    decoded "successfully" into truncated bytes (the 2026-12-16 failure). This
    variant strips whitespace, normalises the URL-safe alphabet, and rejects
    anything that is not clean, correctly-padded base64.
    """
    if not isinstance(content, str):
        raise ToolExecutionError(
            f"Attachment '{file_name}': file_content must be a base64 string, "
            f"got {type(content).__name__}"
        )
    cleaned = re.sub(r"\s+", "", content).translate(_URLSAFE_TABLE)
    remainder = len(cleaned) % 4
    if remainder == 1:
        raise ToolExecutionError(
            f"Attachment '{file_name}': file_content is not valid base64 "
            "(length incompatible with any encoding) — the payload is corrupt."
        )
    if remainder in (2, 3):
        raise ToolExecutionError(
            f"Attachment '{file_name}': file_content is truncated or corrupt — "
            "base64 length is not a multiple of 4 (missing padding). Re-encode "
            "the full file and resend; do not pass base64 through clipped tool "
            "arguments."
        )
    try:
        data = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ToolExecutionError(
            f"Attachment '{file_name}': invalid base64 content ({exc}). The "
            "payload is corrupt or was truncated in transit — re-encode the "
            "full file and resend."
        )
    if not data:
        raise ToolExecutionError(
            f"Attachment '{file_name}': file_content decoded to 0 bytes."
        )
    return data


def check_content_format(file_name, data):
    """Reject decoded bytes that contradict the file extension.

    Catches truncation/corruption that base64 decoding cannot see (a payload
    clipped at a 4-character boundary decodes cleanly into short bytes).
    ZIP-based OOXML is opened as an archive — a tail-truncated DOCX fails here
    even though its leading ``PK\\x03\\x04`` magic survived.
    """
    ext = os.path.splitext(file_name or "")[1].lower()
    if ext in _ZIP_EXTENSIONS:
        if not data.startswith(b"PK\x03\x04"):
            raise ToolExecutionError(
                f"Attachment '{file_name}' ({len(data)} bytes decoded) does not "
                f"start with the ZIP magic bytes required for {ext} files — the "
                "base64 payload was truncated or corrupt. Re-encode the full "
                "file and resend."
            )
        # testzip() reads and CRC-checks every member; namelist() alone only
        # parses the central directory, so a chunk cut from the MIDDLE of the
        # payload (central directory intact) would pass.
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                bad_member = zf.testzip()
        except (zipfile.BadZipFile, ValueError, EOFError, OSError, zlib.error):
            bad_member = ""
        if bad_member is not None:
            raise ToolExecutionError(
                f"Attachment '{file_name}' ({len(data)} bytes decoded) is not a "
                f"readable ZIP archive — the {ext} file is truncated or corrupt "
                "(missing central directory or a member failed its CRC check — "
                "part of the payload was cut off or dropped). Re-encode the "
                "full file and resend."
            )
        return
    magic = _MAGIC_SIGNATURES.get(ext)
    if magic and not data.startswith(magic):
        raise ToolExecutionError(
            f"Attachment '{file_name}' ({len(data)} bytes decoded) does not "
            f"match the binary signature of a {ext} file — the base64 payload "
            "was truncated or corrupt. Re-encode the full file and resend."
        )


def _check_expected(file_name, data, size, sha256, expected_size, expected_sha):
    """Verify optional expected_size_bytes / expected_sha256 against decoded data."""
    if expected_size is not None:
        try:
            expected_size = int(expected_size)
        except (TypeError, ValueError):
            raise ToolExecutionError(
                f"Attachment '{file_name}': expected_size_bytes must be an integer"
            )
        if size != expected_size:
            raise ToolExecutionError(
                f"Attachment '{file_name}': expected {expected_size} bytes, "
                f"decoded {size} — the base64 payload does not match the file "
                "on disk (truncated or wrong file). Re-encode the full file and "
                "resend."
            )
    if expected_sha:
        expected_sha = str(expected_sha).strip().lower()
        if expected_sha != sha256:
            raise ToolExecutionError(
                f"Attachment '{file_name}': SHA-256 mismatch — expected "
                f"{expected_sha}, decoded content hashes to {sha256} "
                f"({size} bytes). The payload was truncated, corrupt, or is the "
                "wrong file. Re-encode the full file and resend."
            )


def validate_entry(entry):
    """Validate one ``inline_attachments`` entry.

    Returns the validated record (dict with decoded bytes + integrity
    metadata), or ``None`` when the entry should be skipped — upstream skips
    entries without file_name/file_content, and that behaviour is kept for
    compatibility.
    """
    if not isinstance(entry, dict):
        raise ToolExecutionError(
            f"inline_attachments entries must be objects, got {type(entry).__name__}"
        )
    file_name = entry.get("file_name")
    file_content = entry.get("file_content")
    if not file_name or not file_content:
        return None

    data = strict_b64_decode(file_content, file_name=file_name)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    _check_expected(
        file_name, data, size, sha256,
        entry.get("expected_size_bytes"), entry.get("expected_sha256"),
    )
    check_content_format(file_name, data)

    return {
        "file_name": file_name,
        "content": data,
        "content_type": entry.get("content_type", "application/octet-stream"),
        "is_inline": bool(entry.get("is_inline", False)),
        "content_id": entry.get("content_id"),
        "size_bytes": size,
        "sha256": sha256,
        "integrity_verified": bool(
            entry.get("expected_size_bytes") is not None or entry.get("expected_sha256")
        ),
    }


class AttachResult(int):
    """int subclass returned in place of upstream's attachment count.

    Existing callers compare/add/serialize it as a plain int; the patched
    send_email additionally reads ``.meta`` / ``.warnings``.
    """

    def __new__(cls, count, meta=None, warnings=None):
        obj = super().__new__(cls, count)
        obj.meta = list(meta or [])
        obj.warnings = list(warnings or [])
        return obj


def attach_inline_files_guarded(message, inline_attachments):
    """Drop-in replacement for ``src/utils.attach_inline_files`` with integrity
    validation.

    Mirrors upstream semantics (skip nameless/contentless entries, auto
    content-ids for inlines, same FileAttachment fields) but validates every
    entry BEFORE attaching any, and returns an ``AttachResult`` carrying
    per-attachment metadata + warnings.
    """
    if not inline_attachments:
        return AttachResult(0)

    # Pass 1: validate every entry BEFORE attaching anything — a corrupt
    # entry must not leave a half-attached message behind (all-or-nothing).
    records = []
    for index, entry in enumerate(inline_attachments):
        rec = validate_entry(entry)
        if rec is not None:
            records.append((index, rec))

    # Pass 2: attach (original enumerate indices are preserved so auto
    # content-ids match upstream numbering even with skipped entries).
    count = 0
    used_cids = set()
    meta = []
    warnings = []
    for index, rec in records:
        file_name = rec["file_name"]
        is_inline = rec["is_inline"]
        content_id = rec["content_id"] or (
            _safe_content_id(file_name, index, used_cids) if is_inline else None
        )
        if is_inline and content_id:
            used_cids.add(content_id)

        attachment = FileAttachment(
            name=file_name,
            content=rec["content"],
            content_type=rec["content_type"],
            is_inline=is_inline,
            content_id=content_id,
        )
        message.attach(attachment)
        count += 1
        meta.append({
            "name": file_name,
            "size_bytes": rec["size_bytes"],
            "sha256": rec["sha256"],
            "is_inline": is_inline,
            "integrity_verified": rec["integrity_verified"],
        })
        if not rec["integrity_verified"] and rec["size_bytes"] > UNVERIFIED_LARGE_BYTES:
            warnings.append(
                f"Attachment '{file_name}' ({rec['size_bytes']} bytes) exceeds "
                f"the {UNVERIFIED_LARGE_BYTES // 1024} KB practical limit for "
                "base64 passed through tool-call arguments and was sent without "
                "expected_sha256/expected_size_bytes — its integrity could not "
                "be verified server-side. Pass expected_sha256 (computed from "
                "the file on disk) to prove the bytes arrived intact."
            )

    if warnings:
        for warning in warnings:
            logger.warning(warning)
    return AttachResult(count, meta=meta, warnings=warnings)


def _harden_add_attachment():
    """Wrap AddAttachmentTool so its file_content path gets the same checks."""
    from .tools import attachment_tools

    cls = attachment_tools.AddAttachmentTool
    if getattr(cls.execute, "_attachment_guard_wrapped", False):
        return

    original_execute = cls.execute

    async def execute(self, **kwargs):
        file_content = kwargs.get("file_content")
        if file_content:
            file_name = kwargs.get("file_name") or "attachment"
            data = strict_b64_decode(file_content, file_name=file_name)
            size = len(data)
            sha256 = hashlib.sha256(data).hexdigest()
            _check_expected(
                file_name, data, size, sha256,
                kwargs.get("expected_size_bytes"), kwargs.get("expected_sha256"),
            )
            check_content_format(file_name, data)
        return await original_execute(self, **kwargs)

    execute._attachment_guard_wrapped = True
    cls.execute = execute

    original_get_schema = cls.get_schema
    if not getattr(original_get_schema, "_attachment_guard_wrapped", False):
        def get_schema(self):
            schema = original_get_schema(self)
            try:
                props = schema["inputSchema"]["properties"]
                props.setdefault("expected_size_bytes", dict(_EXPECTED_SIZE_SCHEMA))
                props.setdefault("expected_sha256", dict(_EXPECTED_SHA_SCHEMA))
            except (KeyError, TypeError):
                pass
            return schema

        get_schema._attachment_guard_wrapped = True
        cls.get_schema = get_schema


def _extend_shared_schema():
    """Add the optional expected_* properties to the shared inline schema.

    Every tool that spreads INLINE_ATTACHMENTS_SCHEMA into its inputSchema
    (send_email, reply_email, forward_email, draft and calendar tools) picks
    the addition up automatically — get_schema() is evaluated per request.
    """
    items = INLINE_ATTACHMENTS_SCHEMA.get("inline_attachments", {}).get("items", {})
    props = items.setdefault("properties", {})
    props.setdefault("expected_size_bytes", dict(_EXPECTED_SIZE_SCHEMA))
    props.setdefault("expected_sha256", dict(_EXPECTED_SHA_SCHEMA))


def _rebind(old, new):
    """Point every attribute in this package that is ``old`` at ``new``."""
    pkg = __name__.rpartition(".")[0] + "."
    this = sys.modules[__name__]
    for name, mod in list(sys.modules.items()):
        if mod is None or mod is this or not name.startswith(pkg):
            continue
        for attr, val in list(vars(mod).items()):
            if val is old:
                setattr(mod, attr, new)


def apply():
    """Install the guard (idempotent).

    Called from the patches/main.py register_tools block, after every tool
    module has been imported — apply() rebinds names in already-loaded
    modules, so the import order matters.
    """
    _extend_shared_schema()
    _rebind(_orig_attach_inline_files, attach_inline_files_guarded)
    _harden_add_attachment()
    logger.info(
        "attachment_guard: validating attach_inline_files installed "
        "(strict base64 + format checks + optional expected_sha256/"
        "expected_size_bytes)"
    )