# Outlook MCP — Email & attachments

> All tools are called as **`mcp_outlook_<name>`**. Shared conventions: IDs
> are opaque strings from prior list/search/create calls (never invent them);
> dates are ISO 8601 in the mailbox timezone (Europe/Moscow); `target_mailbox`
> targets another mailbox via impersonation. Schemas extracted from `ews-mcp`
> v3.4 — authoritative.

---

### `mcp_outlook_create_draft`

Create a draft email in the Drafts folder for review before sending. The draft appears in OWA/Outlook and can be edited and sent manually.

| param | type | req | notes |
|---|---|---|---|
| `to` | array | ✓ | Recipient email addresses |
| `subject` | string | ✓ | Email subject |
| `body` | string | ✓ | Email body (HTML supported) |
| `cc` | array |  | CC recipients (optional) |
| `bcc` | array |  | BCC recipients (optional) |
| `importance` | string |  | Email importance level (optional)  **enum:** Low, Normal, High |
| `attachments` | array |  | Attachment file paths (optional) |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `categories` | array |  | Outlook categories to attach to the draft (Issue #114). |
| `target_mailbox` | string |  | Email address to create draft on behalf of (requires impersonation/delegate access) |

### `mcp_outlook_create_reply_draft`

Create a reply draft in the Drafts folder for review before sending.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | The Exchange message ID of the email to reply to |
| `body` | string |  | Optional reply body to include in the draft |
| `reply_all` | boolean |  | If true, create a reply-all draft; otherwise create a reply draft |
| `attachments` | array |  | File paths to attach to the draft reply (optional) |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `cc` | array |  | Additional CC recipients to add to the reply draft. These are saved on the draft as cc_recipients alongside the auto-derived to_recipients (sender, plus original to/cc when reply_all=true). Issue #119. |
| `bcc` | array |  | Additional BCC recipients to add to the reply draft. Mirrors create_forward_draft for parity. |
| `categories` | array |  | Outlook categories to attach to the reply draft (Issue #114). |
| `body_format` | string |  | Format of the supplied 'body' field. 'html' (default) — body is raw HTML, passed straight to EWS (v3.4 behaviour). 'markdown' — body is GFM markdown, converted to HTML server-side before EWS. 'text' — body is plain text, wrapped minimally so Outlook renders newlines. The user's signature is appended by EWS downstream regardless of format — it is NOT touched here.  **enum:** html, markdown, text |
| `target_mailbox` | string |  | Email address to create the draft on behalf of (requires impersonation/delegate access) |

### `mcp_outlook_create_forward_draft`

Create a forward draft in the Drafts folder for review before sending.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | The Exchange message ID of the email to forward |
| `to` | array | ✓ | List of recipient email addresses |
| `body` | string |  | Optional message to add before the forwarded content |
| `cc` | array |  | CC recipients (optional) |
| `bcc` | array |  | BCC recipients (optional) |
| `attachments` | array |  | Additional file paths to attach to the draft (optional) |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `categories` | array |  | Outlook categories to attach to the forward draft (Issue #114). |
| `body_format` | string |  | Format of the supplied 'body' field. 'html' (default) — body is raw HTML, passed straight to EWS (v3.4 behaviour). 'markdown' — body is GFM markdown, converted to HTML server-side before EWS. 'text' — body is plain text, wrapped minimally so Outlook renders newlines. The user's signature is appended by EWS downstream regardless of format — it is NOT touched here.  **enum:** html, markdown, text |
| `target_mailbox` | string |  | Email address to create the draft on behalf of (requires impersonation/delegate access) |

### `mcp_outlook_send_email`

Send an email with optional attachments and CC/BCC.

> **Attachment integrity (this deployment):** every `inline_attachments[].file_content`
> payload is validated server-side before anything is sent — strict base64 decode,
> ZIP/magic-byte format checks for DOCX/XLSX/PPTX/PDF/images, and optional
> `expected_size_bytes` / `expected_sha256` verification per entry. A payload
> truncated in transit (e.g. clipped while passing through LLM tool arguments —
> the 2026-12-16 truncation incident) is **rejected with an explicit error**, never
> silently sent as a corrupt file. When attachments are present, the response
> carries an `attachments` array with each file's `name`, `size_bytes`, `sha256`,
> `is_inline` and `integrity_verified` — compare it against the file on disk to
> prove end-to-end integrity. Attachments over 50 KB sent without
> `expected_sha256`/`expected_size_bytes` additionally produce a `warnings`
> entry (integrity could not be proven server-side).

| param | type | req | notes |
|---|---|---|---|
| `to` | array | ✓ | Recipient email addresses |
| `subject` | string | ✓ | Email subject |
| `body` | string | ✓ | Email body. Format determined by body_format (default: html). |
| `cc` | array |  | CC recipients (optional) |
| `bcc` | array |  | BCC recipients (optional) |
| `importance` | string |  | Email importance level (optional)  **enum:** Low, Normal, High |
| `attachments` | array |  | Attachment file paths (optional — server-side filesystem only, not the caller's sandbox) |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). Each entry: `file_name`, `file_content` (base64), optional `content_type`, `is_inline`, `content_id`, `expected_size_bytes`, `expected_sha256`. |
| `body_format` | string |  | Format of the supplied 'body' field. 'html' (default) — body is raw HTML, passed straight to EWS (v3.4 behaviour). 'markdown' — body is GFM markdown, converted to HTML server-side before EWS. 'text' — body is plain text, wrapped minimally so Outlook renders newlines. The user's signature is appended by EWS downstream regardless of format — it is NOT touched here.  **enum:** html, markdown, text |
| `target_mailbox` | string |  | Email address to send on behalf of (requires impersonation/delegate access) |
| `dry_run` | boolean |  | When true, validate inputs and build the Message object but DO NOT send. Returns the computed subject/recipients/body preview (plus the `attachments` integrity metadata when attachments are present). Useful for AI agents that want to 'what would this send' before committing. |

### `mcp_outlook_read_emails`

Read emails from a folder (default: inbox).

| param | type | req | notes |
|---|---|---|---|
| `folder` | string |  | Folder name (standard names: inbox, sent, drafts; paths: Inbox/CC; or folder ID) |
| `max_results` | integer |  | Maximum number of emails to retrieve |
| `unread_only` | boolean |  | Only return unread emails |
| `target_mailbox` | string |  | Email address to read from (requires impersonation/delegate access) |
| `format` | string |  | Body representation in the response. 'html' (default) returns the raw Outlook HTML — backward compatible with v3.4. 'markdown' converts the HTML to GFM markdown server-side (~12x fewer tokens on Outlook MSO bodies; result is cached). 'text' returns plain text only (lossy — drops links and inline images).  **enum:** html, markdown, text |
| `trim_quoted` | boolean |  | When true and format='markdown' or 'text', strip the 'On ..., X wrote:' / '----Original Message----' history glued onto the bottom of the body. Massive savings on long threads. |
| `include_body` | boolean |  | When false, drop the body field entirely from the response. Useful for list-style calls where the agent only needs subject + from + received_time + snippet. |

### `mcp_outlook_search_emails`

Search emails with quick, advanced, or full-text modes.

| param | type | req | notes |
|---|---|---|---|
| `mode` | string |  | Search mode: quick (filter by subject/sender/date), advanced (multi-folder with sort/categories/importance), full_text (search across subject/body/attachments)  **enum:** quick, advanced, full_text |
| `folder` | string |  | Folder to search (quick mode). Standard names: inbox, sent, drafts; paths: Inbox/CC; or folder ID |
| `subject_contains` | string |  | Filter by subject containing text |
| `from_address` | string |  | Filter by sender email address |
| `sender` | string |  | Alias of from_address |
| `to_address` | string |  | Filter by recipient email (quick + advanced mode) |
| `recipient` | string |  | Alias of to_address |
| `query` | string |  | Quick mode: subject-OR-body substring. Full-text mode: search text (also accepted as search_query). |
| `search_query` | string |  | Legacy alias for 'query' in full_text mode. |
| `fields` | array |  | Result projection. Returned items include only the named fields. Default: message_id, subject, from, received_time, is_read, has_attachments, snippet. Include 'body' / 'body_html' to opt into heavy fields. |
| `offset` | integer |  | Skip this many matches before returning results. Pair with the response's ``next_offset`` for paging. |
| `has_attachments` | boolean |  | Filter by attachment presence |
| `is_read` | boolean |  | Filter by read status |
| `is_flagged` | boolean |  | Filter by Outlook follow-up flag. true returns only messages currently flagged for follow-up; false returns only unflagged messages. Maps to the EWS PR_FLAG_STATUS extended property (Issue #115). |
| `start_date` | string |  | Start date (ISO 8601 format) |
| `end_date` | string |  | End date (ISO 8601 format) |
| `max_results` | integer |  | Maximum number of results |
| `keywords` | string |  | Keywords to search in subject and body (advanced mode) |
| `body_contains` | string |  | Filter by body containing text (advanced mode) |
| `importance` | string |  | Filter by importance level (advanced mode)  **enum:** Low, Normal, High |
| `categories` | array |  | Filter by email categories (advanced mode) |
| `search_scope` | array |  | Folders to search (advanced/full_text mode, e.g. ['inbox', 'sent']) |
| `sort_by` | string |  | Sort field (advanced mode)  **enum:** datetime_received, datetime_sent, from, subject, importance |
| `sort_order` | string |  | Sort order (advanced mode)  **enum:** ascending, descending |
| `search_in` | array |  | Where to search (full_text mode) |
| `exact_phrase` | boolean |  | Search for exact phrase match (full_text mode) |
| `target_mailbox` | string |  | Email address to search in (requires impersonation/delegate access) |

### `mcp_outlook_get_email_details`

Get full details of a specific email by ID.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID |
| `target_mailbox` | string |  | Email address to access (requires impersonation/delegate access) |
| `fields` | array |  | Optional field projection. When supplied, the response 'email' object contains only these fields. Default (no fields param): the full email shape is returned unchanged for backward compatibility. |
| `format` | string |  | Body representation in the response. 'html' (default) returns the raw Outlook HTML — backward compatible with v3.4. 'markdown' converts the HTML to GFM markdown server-side (~12x fewer tokens on Outlook MSO bodies; result is cached). 'text' returns plain text only (lossy — drops links and inline images).  **enum:** html, markdown, text |
| `trim_quoted` | boolean |  | When true and format='markdown' or 'text', strip the 'On ..., X wrote:' / '----Original Message----' history glued onto the bottom of the body. Massive savings on long threads. |
| `include_body` | boolean |  | When false, drop the body field entirely from the response. Useful for list-style calls where the agent only needs subject + from + received_time + snippet. |

**Response:** besides `attachments` (names), the `email` object carries
`attachment_details` — one entry per attachment with `name`, `size` (decoded
attachment bytes via GetAttachment; falls back to the store-side metadata size
when the content cannot be fetched — that metadata value includes encoding
overhead and is an approximation) and `sha256` (`null` when the content cannot
be fetched). Use it to verify what was
actually delivered against the file on disk (the 2026-12-16 incident lesson:
`has_attachments: true` alone proves nothing).

### `mcp_outlook_get_emails_bulk`

Fetch multiple emails by ID in one EWS round-trip. Uses exchangelib's account.fetch() batch API so N messages cost one HTTP call, not N.

| param | type | req | notes |
|---|---|---|---|
| `message_ids` | array | ✓ | Message IDs to fetch (from search_emails / list_attachments) |
| `fields` | array |  | Projection, same vocabulary as get_email_details. Default: full email shape. Use ['message_id', 'subject', 'from', 'received_time', 'snippet'] for a light one. |
| `max_messages` | integer |  | Cap on input list size. Default 50, hard cap 100. Use paging for larger sets. |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_delete_email`

> **Disabled by default** in this deployment (in `DISABLED_TOOLS`, safety policy).
> Calls return 404. To remove a message, `move_email` it to the Deleted Items folder.

Delete an email by ID. Default is soft delete (moves to Deleted Items). Set ``permanent`` (or ``hard_delete`` alias) true to bypass Trash and remove permanently.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID to delete |
| `permanent` | boolean |  | Permanently delete (bypasses Trash). Alias: hard_delete. |
| `hard_delete` | boolean |  | Alias for 'permanent'. |
| `target_mailbox` | string |  | Email address to delete from (requires impersonation/delegate access) |

> **Batch tools** — `move_email`, `archive_email` and `update_email` take
> `message_ids` (1–10 per call) and return `succeeded` / `failed` per email;
> `success` is `false` if any email failed. A moved/archived email gets a new id:
> `succeeded[].new_message_id`.

### `mcp_outlook_move_email`

Move up to 10 emails to a folder in one call. Returns per-email status. A moved email gets a NEW id (new_message_id): use it for any follow-up call on that email.

| param | type | req | notes |
|---|---|---|---|
| `message_ids` | array | ✓ | Email message IDs, 1-10 per call. For a single email pass a one-element list. |
| `destination_folder` | string |  | Destination folder name or path (e.g. inbox, Inbox/Projects) |
| `destination_folder_id` | string |  | Destination folder ID from list_folders / find_folder (alternative to destination_folder) |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_archive_email`

Archive up to 10 emails in one call by moving them to the mailbox's standard Archive folder — the exact folder Outlook's one-click Archive uses (resolved by its EWS distinguished id, so it is correct on any mailbox language). Returns per-email status. An archived email gets a NEW id (new_message_id).

| param | type | req | notes |
|---|---|---|---|
| `message_ids` | array | ✓ | Email message IDs, 1-10 per call. For a single email pass a one-element list. |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_update_email`

Update properties of up to 10 emails in one call (read status, flags, categories, importance). Categories are added/removed, never replaced wholesale; see list_categories for valid names. Returns per-email status.

| param | type | req | notes |
|---|---|---|---|
| `message_ids` | array | ✓ | Email message IDs, 1-10 per call. For a single email pass a one-element list. |
| `is_read` | boolean |  | Mark as read (true) or unread (false) |
| `add_categories` | array |  | Categories to add (kept alongside existing ones). Must be names from list_categories (case-insensitive). |
| `remove_categories` | array |  | Categories to remove (case-insensitive). Any name, so stray categories not in the master list can be cleaned up. |
| `flag_status` | string |  | Flag status  **enum:** NotFlagged, Flagged, Complete |
| `importance` | string |  | Email importance level  **enum:** Low, Normal, High |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_list_categories`

List the mailbox's Outlook master categories (name + colour preset). update_email add_categories accepts only these names.

| param | type | req | notes |
|---|---|---|---|
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_copy_email`

Copy an email to another folder.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID to copy |
| `destination_folder` | string |  | Destination folder name  **enum:** inbox, sent, drafts, deleted, junk |
| `destination_folder_id` | string |  | Destination folder ID (alternative to destination_folder) |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_reply_email`

Reply to an email, preserving the conversation thread.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | The Exchange message ID of the email to reply to |
| `body` | string | ✓ | The reply body. Format determined by body_format (default: html). |
| `reply_all` | boolean |  | If true, reply to all recipients; if false, reply only to sender |
| `attachments` | array |  | File paths to attach to the reply (optional) |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `body_format` | string |  | Format of the supplied 'body' field. 'html' (default) — body is raw HTML, passed straight to EWS (v3.4 behaviour). 'markdown' — body is GFM markdown, converted to HTML server-side before EWS. 'text' — body is plain text, wrapped minimally so Outlook renders newlines. The user's signature is appended by EWS downstream regardless of format — it is NOT touched here.  **enum:** html, markdown, text |
| `target_mailbox` | string |  | Email address to reply from (requires impersonation/delegate access) |

### `mcp_outlook_forward_email`

Forward an email to new recipients with original content and attachments.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | The Exchange message ID of the email to forward |
| `to` | array | ✓ | List of recipient email addresses |
| `body` | string |  | Optional message to add before the forwarded content |
| `cc` | array |  | CC recipients (optional) |
| `bcc` | array |  | BCC recipients (optional) |
| `attachments` | array |  | Additional file paths to attach (optional) |
| `inline_attachments` | array |  | Attachments as base64-encoded content. Use when file paths are not accessible (e.g. in cloud/Docker environments). |
| `body_format` | string |  | Format of the supplied 'body' field. 'html' (default) — body is raw HTML, passed straight to EWS (v3.4 behaviour). 'markdown' — body is GFM markdown, converted to HTML server-side before EWS. 'text' — body is plain text, wrapped minimally so Outlook renders newlines. The user's signature is appended by EWS downstream regardless of format — it is NOT touched here.  **enum:** html, markdown, text |
| `target_mailbox` | string |  | Email address to forward from (requires impersonation/delegate access) |

### `mcp_outlook_list_attachments`

List attachments for an email message.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID |
| `include_inline` | boolean |  | Include inline attachments (images embedded in email) |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_download_attachment`

Download an attachment. Provide ``attachment_id`` (from list_attachments) OR ``attachment_name`` (exact file name, case-insensitive).

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID |
| `attachment_id` | string |  | Attachment ID (preferred; from list_attachments) |
| `attachment_name` | string |  | Attachment file name (fallback when attachment_id isn't known). Case-insensitive exact match. Errors if multiple attachments share the same name — use attachment_id in that case. |
| `return_as` | string |  | Return format: base64 encoded string or file path  **enum:** base64, file_path |
| `save_path` | string |  | File path to save attachment (required if return_as is 'file_path') |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_add_attachment`

Add an attachment to a draft or existing email.

> **Attachment integrity (this deployment):** a `file_content` (base64)
> payload is validated server-side before the attachment is created — strict
> base64 decode, ZIP/magic-byte format checks for DOCX/XLSX/PPTX/PDF/images,
> and optional `expected_size_bytes` / `expected_sha256` verification. A
> payload truncated in transit is rejected with an explicit error instead of
> being attached as a corrupt file. The response carries the decoded
> `attachment_size` in bytes.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID to add attachment to |
| `file_path` | string |  | Local file path to attach (server-side filesystem only, not the caller's sandbox) |
| `file_content` | string |  | Base64 encoded file content (alternative to file_path) |
| `file_name` | string |  | File name for the attachment (required if using file_content) |
| `content_type` | string |  | MIME content type (e.g., 'application/pdf') |
| `is_inline` | boolean |  | Whether attachment is inline (embedded in body) |
| `content_id` | string |  | Content-ID for inline references (e.g. 'logo123' to be cited as cid:logo123 from HTML body). Required for inline images to render. |
| `expected_size_bytes` | integer |  | Optional. Expected decoded size in bytes; verified server-side, mismatch rejected. |
| `expected_sha256` | string |  | Optional. Expected SHA-256 hex digest of the decoded file; verified server-side, mismatch rejected. Compute from the file on disk. |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_delete_attachment`

Remove an attachment from an email.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID containing the attachment |
| `attachment_id` | string |  | Attachment ID to remove |
| `attachment_name` | string |  | Attachment name to remove (alternative to attachment_id) |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_read_attachment`

Extract text content from attachments. Supported: PDF, DOCX, XLSX, PPTX (incl. speaker notes), MSG (Outlook compound-file — full thread envelope + body + nested attachment listing), EML (RFC-822), HTML (RTL-safe), CSV, TXT, LOG, JSON, XML, MD.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID |
| `attachment_name` | string | ✓ | Name of the attachment to read |
| `extract_tables` | boolean |  | Extract tables from documents (PDF, DOCX, XLSX) |
| `max_pages` | integer |  | Maximum number of pages to extract (for PDFs) |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_get_email_mime`

Return the raw RFC822 MIME content for an email as base64.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ | Email message ID to export as MIME |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_attach_email_to_draft`

Attach an existing email as an embedded message to a draft in the Drafts folder.

| param | type | req | notes |
|---|---|---|---|
| `draft_id` | string | ✓ | Draft message ID that should receive the embedded email |
| `source_message_id` | string | ✓ | Existing message ID to embed as an email attachment |
| `attachment_name` | string |  | Optional display name for the embedded email attachment |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_search_by_conversation`

> The default full walk costs roughly two EWS requests per mail folder; with a
> narrow `search_scope` (`include_all_folders=false`) it is a handful.

Find every email sharing a conversation thread. Defaults to searching ALL mail folders (recursively from root) so archive / labelled messages are included. Pass ``include_all_folders=false`` + ``search_scope`` to restrict the scope.

| param | type | req | notes |
|---|---|---|---|
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |
| `conversation_id` | string |  | Conversation ID to search for |
| `message_id` | string |  | Message ID to find conversation from (alternative to conversation_id) |
| `include_all_folders` | boolean |  | Walk every mail folder under account.root. Default true so archive / subfolder messages aren't missed; set false and use search_scope to restrict. |
| `search_scope` | array |  | Folder names to search when include_all_folders=false. Standard names: inbox, sent, drafts, deleted, junk, archive |
| `max_results` | integer |  | Maximum number of results |
| `include_deleted` | boolean |  | Also include Deleted Items when include_all_folders=false |
| `fields` | array |  | Result projection. Default items include message_id, subject, from, received_time, is_read, has_attachments, snippet. Include 'body' to opt into the full message text. |

### `mcp_outlook_semantic_search_emails`

Search emails using semantic similarity (AI-powered natural language search)

> **Disabled in this deployment.** AI is turned off, so this tool is not
> registered. Use `search_emails` (`mode='full_text'`) instead. Only available
> when the server runs with `ENABLE_AI` + `ENABLE_SEMANTIC_SEARCH` true.

| param | type | req | notes |
|---|---|---|---|
| `query` | string | ✓ | Natural language search query |
| `folder` | string |  | Folder to search in  **enum:** inbox, sent, drafts, archive, all |
| `max_results` | integer |  | Maximum number of results |
| `threshold` | number |  | Minimum similarity threshold (0.0-1.0) |
| `fields` | array |  | Result projection. Default items include message_id, id (deprecated alias), subject, from, received_time, snippet, similarity_score. Pass ['body'] to opt into the full message body. |
| `exclude_automated` | boolean |  | Filter out likely-automated senders (no-reply@, notifications@, mailer-daemon, and 'Accepted:' / 'Canceled:' / 'Automatic reply:' subjects) before similarity ranking. Set false to include everything. |
| `target_mailbox` | string |  | Email address to operate on (requires EWS_IMPERSONATION_ENABLED=true) |

