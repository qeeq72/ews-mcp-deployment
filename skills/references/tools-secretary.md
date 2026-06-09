# Outlook MCP — Agent-secretary (memory, commitments, approvals, rules, OOF, briefing)

> All tools are called as **`mcp_outlook_<name>`**. Shared conventions: IDs
> are opaque strings from prior list/search/create calls (never invent them);
> dates are ISO 8601 in the mailbox timezone (Europe/Moscow); `target_mailbox`
> targets another mailbox via impersonation. Schemas extracted from `ews-mcp`
> v3.4 — authoritative.

---

### `mcp_outlook_oof_settings`

Get or set Out-of-Office automatic reply settings.

| param | type | req | notes |
|---|---|---|---|
| `action` | string | ✓ | Get current OOF settings or set new ones  **enum:** get, set |
| `state` | string |  | OOF state (required for set action)  **enum:** Enabled, Scheduled, Disabled |
| `internal_reply` | string |  | Auto-reply message for internal senders |
| `external_reply` | string |  | Auto-reply message for external senders |
| `start_time` | string |  | Start date/time (ISO 8601) - required for Scheduled state |
| `end_time` | string |  | End date/time (ISO 8601) - required for Scheduled state |
| `external_audience` | string |  | Who receives external reply  **enum:** None, Known, All |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_memory_set`

Persist an arbitrary JSON value under (namespace, key) in the agent's private per-mailbox memory. Reserved namespaces (approval, rule, oof.policy) are refused — use the dedicated tools for those.

| param | type | req | notes |
|---|---|---|---|
| `namespace` | string | ✓ | Namespace (e.g. 'person.note', 'thread.snooze', 'prefs') |
| `key` | string | ✓ | Item key within the namespace |
| `value` | any | ✓ | JSON-serialisable value (string, number, object, array, boolean, null) |
| `ttl_seconds` | integer |  | Optional expiry in seconds (omit for no expiry) |
| `metadata` | object |  | Optional small metadata dict (<= 64 KiB) |

### `mcp_outlook_memory_get`

Fetch a previously stored memory entry by (namespace, key).

| param | type | req | notes |
|---|---|---|---|
| `namespace` | string | ✓ |  |
| `key` | string | ✓ |  |

### `mcp_outlook_memory_list`

List memory entries in a namespace, optionally filtered by key prefix. Returns up to 500 most-recently-updated entries.

| param | type | req | notes |
|---|---|---|---|
| `namespace` | string | ✓ |  |
| `prefix` | string |  | Key prefix filter (optional) |
| `limit` | integer |  |  |

### `mcp_outlook_memory_delete`

Delete a memory entry. Reserved namespaces (approval, rule, oof.policy) are refused — use the dedicated tools.

| param | type | req | notes |
|---|---|---|---|
| `namespace` | string | ✓ |  |
| `key` | string | ✓ |  |

### `mcp_outlook_track_commitment`

Record a commitment — something the user owes someone, or something someone owes the user. Use for follow-up tracking.

| param | type | req | notes |
|---|---|---|---|
| `description` | string | ✓ | Short human-readable description (max 2000 chars) |
| `owner` | string | ✓ | 'me' if the user owes; email address if someone else owes |
| `counterparty` | string |  | Email of the other party (optional) |
| `due_at` | string |  | ISO 8601 datetime the commitment is due (optional) |
| `thread_id` | string |  | Related conversation id |
| `message_id` | string |  | Related message id |
| `excerpt` | string |  | Optional short quote from the source (max 2000 chars) |

### `mcp_outlook_list_commitments`

List commitments. Default returns all open commitments, newest-due first.

| param | type | req | notes |
|---|---|---|---|
| `scope` | string |  |   **enum:** open, overdue, done, cancelled, all |
| `owner` | string |  | Filter by owner ('me' or email). Omit for all. |
| `limit` | integer |  |  |

### `mcp_outlook_resolve_commitment`

Mark a commitment as done or cancelled.

| param | type | req | notes |
|---|---|---|---|
| `commitment_id` | string | ✓ |  |
| `outcome` | string | ✓ |   **enum:** done, cancelled |
| `note` | string |  | Optional resolution note |

### `mcp_outlook_submit_for_approval`

Queue a side-effectful action for human approval instead of executing it immediately. Returns an approval_id that a human can approve or reject. Only a fixed allow-list of tools can be queued.

| param | type | req | notes |
|---|---|---|---|
| `action` | string | ✓ | Tool name to execute on approval (e.g. 'send_email') |
| `arguments` | object | ✓ | Arguments to pass to the tool when approved |
| `ttl_seconds` | integer |  | How long the approval is valid (seconds). Default 30 min. |
| `reason` | string |  | Optional human-readable reason shown alongside the approval |
| `target_mailbox` | string |  | Mailbox the action will target (record-keeping only) |

### `mcp_outlook_list_pending_approvals`

List pending (not yet decided, not yet expired) approvals.

| param | type | req | notes |
|---|---|---|---|
| `limit` | integer |  |  |

### `mcp_outlook_approve`

Mark a pending approval as approved. Does NOT execute the action — call execute_approved_action with the approval_id to actually run it. This two-step design lets a human review a second time before side effects occur.

| param | type | req | notes |
|---|---|---|---|
| `approval_id` | string | ✓ |  |
| `reason` | string |  |  |

### `mcp_outlook_reject`

Mark a pending approval as rejected (permanently denies execution).

| param | type | req | notes |
|---|---|---|---|
| `approval_id` | string | ✓ |  |
| `reason` | string |  |  |

### `mcp_outlook_execute_approved_action`

Execute a previously-approved action using its approval_id. Consumes the approval atomically — each id can be executed at most once.

| param | type | req | notes |
|---|---|---|---|
| `approval_id` | string | ✓ |  |

### `mcp_outlook_get_voice_profile`

Return the currently stored voice profile (if any). Drafting tools use this to write in the user's tone.

_No parameters._

### `mcp_outlook_rule_create`

Create a declarative automation rule. Match keys: from, to, subject_contains, body_contains, has_attachment, is_unread, categories_any, categories_all, importance. Action types: flag_importance, categorize, move_to_folder, mark_read, track_commitment, notify_agent.

| param | type | req | notes |
|---|---|---|---|
| `name` | string | ✓ | Short human-readable name |
| `match` | object | ✓ |  |
| `actions` | array | ✓ |  |
| `enabled` | boolean |  |  |

### `mcp_outlook_rule_list`

List stored rules.

| param | type | req | notes |
|---|---|---|---|
| `enabled_only` | boolean |  |  |

### `mcp_outlook_rule_delete`

Delete a rule by id.

| param | type | req | notes |
|---|---|---|---|
| `rule_id` | string | ✓ |  |

### `mcp_outlook_rule_simulate`

Report which enabled rules would fire against one specific message, without applying any actions.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ |  |
| `target_mailbox` | string |  |  |

### `mcp_outlook_evaluate_rules_on_message`

Run enabled rules against a single message. Side effects (flag, categorize, move, mark read, track commitment) are applied in order. Set dry_run=true to report what WOULD happen without mutating anything.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ |  |
| `dry_run` | boolean |  |  |
| `target_mailbox` | string |  |  |

### `mcp_outlook_configure_oof_policy`

Store an out-of-office policy: optional internal/external reply templates, forward rules, and a VIP-passthrough flag. This does NOT enable OOF on Exchange — pair with oof_settings(action='set') to do that.

| param | type | req | notes |
|---|---|---|---|
| `internal_template` | string |  | Reply text for internal senders (optional) |
| `external_template` | string |  | Reply text for external senders (optional) |
| `vip_passthrough` | boolean |  | Agent may alert user for messages from VIPs even while OOF |
| `forward_rules` | array |  | List of {match, to, reason?} forward rules |

### `mcp_outlook_get_oof_policy`

Return the currently stored OOF policy (if any).

_No parameters._

### `mcp_outlook_apply_oof_policy`

Evaluate the stored OOF policy's forward rules against a message. Creates forward DRAFTS (never sends) so the user can review on return. Set dry_run=true to report what WOULD happen without creating drafts.

| param | type | req | notes |
|---|---|---|---|
| `message_id` | string | ✓ |  |
| `dry_run` | boolean |  |  |
| `target_mailbox` | string |  |  |

### `mcp_outlook_generate_briefing`

Produce a structured briefing covering recent inbox, upcoming meetings, open commitments, overdue tasks, and VIP activity. Deterministic composition — an LLM can render it to prose.

| param | type | req | notes |
|---|---|---|---|
| `scope` | string |  |   **enum:** today, since_last_check, weekly |
| `since` | string |  | ISO 8601 datetime override (takes precedence over 'scope'). |
| `include` | array |  | Sections to include. Default: ['inbox_delta', 'meetings', 'commitments', 'overdue_tasks', 'vip_activity'] |
| `max_per_section` | integer |  |  |
| `target_mailbox` | string |  |  |

