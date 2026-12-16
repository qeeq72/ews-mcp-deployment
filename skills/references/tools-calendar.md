# Outlook MCP — Calendar & meetings

> All tools are called as **`mcp_outlook_<name>`**. Shared conventions: IDs
> are opaque strings from prior list/search/create calls (never invent them);
> dates are ISO 8601 and the server runs in **UTC** (naive values are read as
> UTC; returned times carry `+00:00`) — see the "Dates & time zones" convention
> in [SKILL.md](../SKILL.md) for the send-with-offset / display-in-local rules;
> `target_mailbox` targets another mailbox via impersonation. Schemas extracted
> from `ews-mcp` v3.4 — authoritative.

---

### `mcp_outlook_create_appointment`

Create a calendar appointment or meeting with attendees.

| param | type | req | notes |
|---|---|---|---|
| `subject` | string | ✓ | Appointment subject |
| `start_time` | string | ✓ | Start time (ISO 8601 format) |
| `end_time` | string | ✓ | End time (ISO 8601 format) |
| `location` | string |  | Meeting location (optional) |
| `body` | string |  | Appointment body (optional) |
| `attendees` | array |  | Attendee email addresses (optional) |
| `is_all_day` | boolean |  | All day event (optional) |
| `reminder_minutes` | integer |  | Reminder minutes before (optional) |
| `categories` | array |  | Outlook categories to attach to the appointment (Issue #114). Strings; matched case-insensitively against the user's category list. |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_create_online_meeting`

Create a calendar appointment that **is a Microsoft Teams online meeting** and
returns a real Teams join link. **Use this instead of `create_appointment`
whenever the meeting needs a Teams link** — `create_appointment` (EWS) cannot
generate one. Backed by Microsoft Graph; times handled as UTC. The join link is
returned as `join_url` in the result.

The returned `item_id` is an **EWS** id (resolved automatically after creation),
so it works directly with `update_appointment` / `delete_appointment` /
`respond_to_meeting` — same as `create_appointment`. The raw Graph id is also
returned as `graph_event_id`, and `id_format` tells you which form `item_id` took
(`ews`, or `graph` as a fallback if EWS resolution failed).

| param | type | req | notes |
|---|---|---|---|
| `subject` | string | ✓ | Meeting subject |
| `start_time` | string | ✓ | Start time (ISO 8601, e.g. `2026-06-15T10:00:00+00:00`) |
| `end_time` | string | ✓ | End time (ISO 8601) |
| `body` | string |  | Meeting body/agenda (optional). Graph appends the Teams join block to it. |
| `location` | string |  | Physical location (optional; the Teams link is added regardless) |
| `attendees` | array |  | Attendee email addresses (optional). **Graph emails invites on creation.** |
| `target_mailbox` | string |  | Mailbox to create the meeting in (defaults to the configured mailbox) |
| `allow_transcription` | boolean |  | Sets the meeting's `allowTranscription` (whether transcription may be used). Omit to keep Teams defaults. Does not auto-start transcription; use `record_automatically` for that. |
| `record_automatically` | boolean |  | The meeting's **"Record and transcribe automatically"** option (`onlineMeeting.recordAutomatically`): recording **and** transcription start when the meeting begins. Forces `allowTranscription=true`. **Defaults to `true` in this deployment** — every meeting created here records automatically; pass `false` to opt out for a single meeting. Also records video (organizer's OneDrive, ~120-day expiry). If the tenant meeting policy blocks auto recording it may be ignored; the result's `transcription` field reports what was applied (`… applied`, `… applied; NOT HONORED: <field>`, or `not applied: <reason>`). A failure never undoes the meeting. |

> If the deployment's Azure app lacks the Graph `OnlineMeetings.ReadWrite.All`
> permission + application access policy, this tool fails with an explicit error
> (and rolls the event back) rather than creating a link-less meeting. In that
> case fall back to `create_appointment` or surface the error to the operator.

### `mcp_outlook_get_calendar`

Retrieve calendar events for a date range.

| param | type | req | notes |
|---|---|---|---|
| `start_date` | string |  | Start date (ISO 8601 format, optional, defaults to today) |
| `end_date` | string |  | End date (ISO 8601 format, optional, overrides days_ahead) |
| `days_ahead` | integer |  | Number of days ahead to retrieve (default: 7, max: 90) |
| `max_results` | integer |  | Maximum number of events to retrieve |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

Each returned event includes `is_online_meeting` (bool) and `join_url` (the
`https://teams.microsoft.com/…` link, or `null`). The link is extracted from the
event body, so it works for **any** Teams meeting — created via
`create_online_meeting`, via Outlook, or by anyone else. Use this to read the
call link of an *already-created* meeting.

### `mcp_outlook_update_appointment`

Update an existing calendar appointment.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Appointment item ID |
| `subject` | string |  | New subject (optional) |
| `start_time` | string |  | New start time (ISO 8601 format, optional) |
| `end_time` | string |  | New end time (ISO 8601 format, optional) |
| `location` | string |  | New location (optional) |
| `body` | string |  | New body (optional) |
| `categories` | array |  | Replace the appointment's Outlook categories with this list (Issue #114). Pass an empty list to clear. |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_delete_appointment`

Delete a calendar appointment.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Appointment item ID to delete |
| `send_cancellation` | boolean |  | Send cancellation to attendees (for meetings) |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_respond_to_meeting`

Respond to a meeting invitation (accept, tentative, or decline).

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Meeting invitation item ID |
| `response` | string | ✓ | Response type  **enum:** Accept, Tentative, Decline |
| `message` | string |  | Optional response message |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_check_availability`

Check free/busy availability for users in a time range.

| param | type | req | notes |
|---|---|---|---|
| `email_addresses` | array | ✓ | List of email addresses to check |
| `start_time` | string | ✓ | Start time (ISO 8601 format) |
| `end_time` | string | ✓ | End time (ISO 8601 format) |
| `interval_minutes` | integer |  | Time slot granularity in minutes |
| `include_self` | boolean |  | Include the current mailbox/user in the availability check, similar to Outlook Scheduling Assistant |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_find_meeting_times`

Find optimal meeting times based on attendee availability.

| param | type | req | notes |
|---|---|---|---|
| `attendees` | array | ✓ | List of attendee email addresses |
| `duration_minutes` | integer |  | Meeting duration in minutes |
| `date_range_start` | string | ✓ | Start of date range to search (ISO 8601 format) |
| `date_range_end` | string | ✓ | End of date range to search (ISO 8601 format) |
| `max_suggestions` | integer |  | Maximum number of time suggestions |
| `preferences` | object |  | Scheduling preferences |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

`preferences` includes `working_hours_only`, `earliest_hour` / `latest_hour`
(0–23), `prefer_morning` / `prefer_afternoon`, `avoid_back_to_back`,
`min_break_minutes`. **⚠️ Working hours are interpreted in the server's UTC, not
the user's local zone.** Since the user roams, shift the bounds to their current
offset before passing them — e.g. local working hours 09:00–17:00 at UTC+5 →
`earliest_hour: 4, latest_hour: 12`. Then convert the returned UTC suggestions
back to local time when presenting them.

### `mcp_outlook_prepare_meeting`

Build a deterministic meeting brief for a given appointment_id: attendees + last emails with each + related thread + stored notes + attachment previews. Read-only.

| param | type | req | notes |
|---|---|---|---|
| `appointment_id` | string | ✓ |  |
| `depth` | string |  |   **enum:** quick, deep |
| `history_per_attendee` | integer |  |  |
| `extract_attachment_text` | boolean |  | When true, extract text from PDF/DOCX/XLSX attachments (slow) |
| `target_mailbox` | string |  |  |

