---
name: microsoft-outlook
description: >-
  Work with a Microsoft Outlook / Exchange mailbox via MCP tools — read, send,
  reply, forward and search email; manage calendar, contacts, tasks, folders
  and attachments; plus agent-secretary features (memory, commitments,
  approvals, automation rules, briefings, meeting prep). Includes the base64
  attachment workaround for the agent↔MCP filesystem boundary.
triggers:
  - outlook
  - email
  - inbox
  - calendar
  - meeting
  - appointment
  - contact
  - mailbox
  - reply
  - forward
---

# Microsoft Outlook (MCP)

Drive a Hermes-managed Exchange mailbox through the Outlook MCP server (the
`ews-mcp` bridge over Exchange Web Services).

- All tools are called as **`mcp_outlook_<name>`** — e.g. `mcp_outlook_send_email`.
- The catalog below is the index — scan it to pick a tool, then open the
  matching reference file for exact parameters, required fields, and enum
  values (extracted from the running server — authoritative):
  - [references/tools-email.md](references/tools-email.md) — email + attachments
  - [references/tools-calendar.md](references/tools-calendar.md) — calendar + meetings
  - [references/tools-contacts-tasks-folders.md](references/tools-contacts-tasks-folders.md) — contacts, people, tasks, folders
  - [references/tools-secretary.md](references/tools-secretary.md) — memory, commitments, approvals, rules, OOF, briefing
  - [references/file-transfer-workflows.md](references/file-transfer-workflows.md) — file transfer between Hermes, Outlook, and Telegram
  - [references/research-and-broadcast-workflows.md](references/research-and-broadcast-workflows.md) — research→HTML-artifact→email-attachment and mass-send broadcast patterns

## ⚠️ The one thing that always trips agents up: the filesystem boundary

The MCP server runs in a **separate runtime** from the agent. It **cannot see
the agent's files by path.** Any `file_path` / `attachments` (path) argument
will fail with `File not found`.

**Always send file bytes as base64** via `inline_attachments` (email/calendar)
or `file_content` + `file_name` (`add_attachment`). Read the file on the agent
side, base64-encode it, and pass the string — see the attachment workflow below.

## Tool catalog

**Email — read & search**
- `read_emails` — list a folder (default inbox); supports `unread_only`, `format`, `trim_quoted`.
- `search_emails` — `mode`: `quick` | `advanced` (multi-folder, sort, categories) | `full_text` (subject/body/attachments).
- `search_by_conversation` — every message in a thread (by `message_id` or `conversation_id`), across all mail folders. Use it to archive or move a whole thread: collect its `message_id`s, then pass them to `archive_email` / `move_email`.
- `semantic_search_emails` — natural-language similarity search. **Disabled in this deployment** (AI is off); only registered when the server runs with AI enabled.
- `get_email_details` — full single message by id.
- `get_emails_bulk` — many messages by id in one round-trip (cheap).
- `get_email_mime` — raw RFC822 MIME as base64.

**Email — write & manage**
- `send_email` — send now (supports `dry_run`).
- `reply_email` / `forward_email` — thread-preserving reply / forward.
- `create_draft` / `create_reply_draft` / `create_forward_draft` — leave a draft for human review (no send).
- `update_email` — read flag, follow-up flag, importance, and categories via `add_categories` / `remove_categories` (merged into each email's existing categories, never replaced). `add_categories` accepts only names from `list_categories`.
- `list_categories` — the mailbox's Outlook master categories (name + colour).
- `move_email` / `copy_email`. Destination by name/path (`Inbox/Projects`) or by `destination_folder_id` from `list_folders` / `find_folder`. (`delete_email` is **disabled by default** in this deployment via `DISABLED_TOOLS` — safety policy; move to the Deleted Items folder instead.)
- **Batches:** `move_email`, `archive_email` and `update_email` take `message_ids` (a list, 1–10 per call; one email = one-element list) and report per email: `succeeded` / `failed`, with `success=false` if any email failed. Retry only the `failed` ones.

**Calendar**
- `get_calendar` — events for a range (default 7 days ahead, max 90). Each event includes `is_online_meeting` + `join_url` (the Teams call link, or `null`).
- `create_appointment` / `update_appointment` / `delete_appointment`.
- `create_online_meeting` — like `create_appointment` but mints a real **Microsoft Teams** join link (`join_url`). Use whenever the meeting needs a Teams link. Every meeting records and transcribes automatically from the start (`record_automatically` defaults to true; pass `false` to opt out) — check the result's `transcription` field for what was applied.
- `respond_to_meeting` — Accept / Tentative / Decline an invite.
- `check_availability` — free/busy for a list of people.
- `find_meeting_times` — suggest slots that fit attendees.

**Contacts & people**
- `find_person` — search GAL / personal contacts / email history / domain.
- `analyze_contacts` — communication history, top contacts, VIPs, dormant, by-domain.
- `create_contact` / `update_contact`. (`delete_contact` is **disabled by default** via `DISABLED_TOOLS` — safety policy.)

**Tasks**
- `get_tasks`, `create_task`, `update_task`, `complete_task`, `delete_task`.

**Attachments**
- `list_attachments`, `download_attachment` (base64 or save_path).
- `add_attachment` — base64 `file_content`; supports inline images via `content_id`.
- `read_attachment` — extract text from PDF/DOCX/XLSX/PPTX/MSG/EML/HTML/CSV/etc.
- `delete_attachment`, `attach_email_to_draft` (embed one email inside a draft).

**Folders**
- `list_folders` — the mailbox folder tree (default from the top of the mailbox, `depth` 2; each folder has `id`, `name`, `children`).
- `find_folder` — find a folder by name (exact/prefix/contains/fuzzy) and get its full `path` and `id`. Use it to move into a nested folder: a bare name only resolves at the top level or directly under Inbox, deeper folders need the path.
- `manage_folder` (create/delete/rename/move folders) is **disabled by default** in this deployment: under app-only OAuth each action succeeds and then reports an error, and its "soft" delete is permanent.
- `archive_email` — archive messages out of the Inbox into the mailbox's **standard Archive folder** (the one Outlook's one-click Archive uses; resolved by its EWS distinguished id, so it's correct on any mailbox language — e.g. `Архив`). This is the correct way to archive here — **do not** fall back to marking-read + a category and leaving the message in the Inbox. Read it back with `read_emails folder=Archive`.

**Out-of-office**
- `oof_settings` — get/set Exchange auto-reply (Enabled/Scheduled/Disabled).

**Agent-secretary layer** (state stored per-mailbox on the server)
- Memory: `memory_set` / `memory_get` / `memory_list` / `memory_delete`.
- Commitments (follow-up tracking): `track_commitment` / `list_commitments` / `resolve_commitment`.
- Approvals (human-in-the-loop for side effects): `submit_for_approval` → `approve`/`reject` → `execute_approved_action`; `list_pending_approvals`.
- Rules: `rule_create` / `rule_list` / `rule_delete` / `rule_simulate` / `evaluate_rules_on_message`.
- OOF policy: `configure_oof_policy` / `get_oof_policy` / `apply_oof_policy`.
- `get_voice_profile` — stored tone profile for drafting.
- `generate_briefing` — structured digest (inbox delta, meetings, commitments, overdue tasks, VIPs).
- `prepare_meeting` — read-only brief for one appointment (attendees, recent threads, attachments).

## Conventions

- **IDs are opaque.** `message_id`, `item_id`, `folder_id`, `attachment_id`,
  `conversation_id` come from a prior list/search/create call. Never construct them.
- **Dates & time zones.** All datetimes are ISO 8601. The server runs in **UTC**:
  naive values (no offset) are interpreted as UTC, and returned times carry a
  `+00:00` offset. The user **roams across time zones**, so:
  - **Sending** (`create_appointment`, `update_appointment`, `create_task`,
    due/reminder times): pass an explicit offset for the user's *current* local
    time — e.g. `2026-06-10T09:00:00+05:00` — never a naive value left to the
    server default.
  - **Displaying** server times back to the user: convert the `+00:00` value to
    their current local zone (e.g. `08:00Z` → "11:00 your time").
  - **Don't reflexively ask for the time zone.** Infer it from context — your
    own environment / system clock, or what the user just said. Ask **only** when
    the exact local time matters *and* the zone genuinely can't be inferred
    (e.g. booking a specific "9 a.m." with no signal for which zone). For
    read-only views, or once the offset is already known, don't ask.
- **Body format** (`send_email`, replies, forwards, drafts): `body_format`
  defaults to `html`. Use `markdown` to write GFM (converted server-side) or
  `text` for plain. The user's signature is appended downstream either way.
- **Cut tokens on reads:** `format='markdown'` + `trim_quoted=true` is ~12×
  cheaper than raw HTML on long Outlook threads. Use `fields` projection (e.g.
  `["message_id","subject","from","received_time","snippet"]`) and
  `include_body=false` for list-style scans, then fetch full bodies only for
  the messages you actually open.
- **Another mailbox:** pass `target_mailbox` (needs impersonation/delegate access).

## Common workflows

**Triage the inbox**
```
mcp_outlook_read_emails(max_results=15, unread_only=true,
                        format='markdown', trim_quoted=true, include_body=false)
# open the ones that matter:
mcp_outlook_get_email_details(message_id=..., format='markdown', trim_quoted=true)
```

**Send / reply**
```
mcp_outlook_send_email(to=[...], subject="...", body="...", body_format='markdown')
mcp_outlook_reply_email(message_id=..., body="...", reply_all=false, body_format='markdown')
```
Prefer `create_draft` / `create_reply_draft` when the human should review before it goes out.

**Attach a file (the base64 way) — see [references/file-transfer-workflows.md](references/file-transfer-workflows.md) for full workflows**
1. Read the file on the agent side and base64-encode it.
2. Pass it inline — never as a path:
```
mcp_outlook_add_attachment(message_id="<draft/msg id>", file_name="report.pdf",
                           file_content="<base64>", content_type="application/pdf")
# or, at compose time:
mcp_outlook_send_email(to=[...], subject="...", body="...",
                       inline_attachments=[{file_name, file_content, content_type}])
```

**Schedule a meeting**
```
mcp_outlook_find_meeting_times(attendees=[...], duration_minutes=30,
                               date_range_start=..., date_range_end=...)
mcp_outlook_create_appointment(subject="...", start_time=..., end_time=..., attendees=[...])
```

**Note on external attendees (Gmail, Yahoo etc.):** `find_meeting_times` only returns suggestions for attendees within the same Exchange organization. For external email addresses, it returns an empty `suggestions` array. **Do not skip creating the appointment** — still proceed with `create_appointment` with a reasonable time slot (e.g. next business day morning). The invitation will be sent and the external attendee can accept/decline from their side.

**Human-in-the-loop for risky sends**
```
id = mcp_outlook_submit_for_approval(action="send_email", arguments={...}, reason="...")
# human reviews →
mcp_outlook_approve(approval_id=id); mcp_outlook_execute_approved_action(approval_id=id)
```

## Pitfalls

- **File paths don't work** — always base64 (`inline_attachments` / `file_content`). This is the most common failure.
- **Base64 attachment size limit** — the `file_content` parameter in tool calls accepts base64 strings up to roughly the tool-call-parameter size limit (~50KB base64 ≈ ~37KB raw). Files up to ~5KB raw text are reliable. For larger files, consider splitting or use the web-download→compact-text pipeline below.
- **When `read_attachment` returns empty content after base64 attach:** the base64 was either truncated mid-stream (parameter cap) or the HTML included scripts/images that don't extract as text. Always verify with `read_attachment` after attaching.
- **Downloading web content to attach** — the MCP server cannot see agent-local file paths. Workflow: fetch content via `terminal` (curl) or `browser_console` → write as compact text locally → read + base64-encode in `execute_code` → pass `file_content` to `add_attachment`. Keep attachments under ~3KB base64 (~2KB raw text).
- `approve` does **not** execute — you must call `execute_approved_action` afterward (two-step by design).
- `delete_email` / `delete_contact` are **disabled by default** (`DISABLED_TOOLS`) and return 404 — to remove a message, `move_email` it to Deleted Items.
- **Moving changes the id.** After `move_email` / `archive_email` the old `message_id` is dead; use `new_message_id` from `succeeded` for any follow-up call.
- Max **10** ids per `move_email` / `archive_email` / `update_email` call; split bigger selections. Select with `search_emails` first so the human can see what will be touched.
- `configure_oof_policy` only *stores* a policy; it does not turn OOF on — pair with `oof_settings(action='set')`.
- Reserved memory namespaces (`approval`, `rule`, `oof.policy`) are refused by `memory_set`/`memory_delete` — use the dedicated tools.
- Don't fabricate IDs or folder paths; resolve them first with a `search_emails` / `read_emails` / `list_folders` call.
