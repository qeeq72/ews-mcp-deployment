# Outlook MCP — Contacts, people, tasks & folders

> All tools are called as **`mcp_outlook_<name>`**. Shared conventions: IDs
> are opaque strings from prior list/search/create calls (never invent them);
> dates are ISO 8601 in the mailbox timezone (Europe/Moscow); `target_mailbox`
> targets another mailbox via impersonation. Schemas extracted from `ews-mcp`
> v3.4 — authoritative.

---

### `mcp_outlook_create_contact`

Create a new contact. Provide ``given_name`` + ``surname`` (preferred) OR ``full_name`` (split on first space as a deprecated alias).

| param | type | req | notes |
|---|---|---|---|
| `given_name` | string | ✓ | First name (preferred) |
| `surname` | string | ✓ | Last name (preferred) |
| `full_name` | string |  | Deprecated alias. If supplied and given_name/surname are missing, the string is split on the first space into given_name + surname. |
| `email_address` | string | ✓ | Email address |
| `phone_number` | string |  | Phone number (optional) |
| `company` | string |  | Company name (optional) |
| `job_title` | string |  | Job title (optional) |
| `department` | string |  | Department (optional) |
| `categories` | array |  | Outlook categories to attach to the contact (Issue #114). |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_update_contact`

Update an existing contact.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Contact item ID |
| `given_name` | string |  | New first name (optional) |
| `surname` | string |  | New last name (optional) |
| `email_address` | string |  | New email address (optional) |
| `phone_number` | string |  | New phone number (optional) |
| `company` | string |  | New company name (optional) |
| `job_title` | string |  | New job title (optional) |
| `categories` | array |  | Replace contact categories with this list (Issue #114). Empty list clears. |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_delete_contact`

> **Disabled by default** in this deployment (in `DISABLED_TOOLS`, safety policy).
> Calls return 404.

Delete a contact.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Contact item ID to delete |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_create_task`

Create a new task.

| param | type | req | notes |
|---|---|---|---|
| `subject` | string | ✓ | Task subject |
| `body` | string |  | Task body (optional) |
| `due_date` | string |  | Due date (ISO 8601 format, optional) |
| `start_date` | string |  | Start date (ISO 8601 format, optional) |
| `importance` | string |  | Task importance (optional)  **enum:** Low, Normal, High |
| `reminder_time` | string |  | Reminder time (ISO 8601 format, optional) |
| `categories` | array |  | Outlook categories to attach to the task (Issue #114). |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_get_tasks`

Retrieve tasks, optionally filtered by status.

| param | type | req | notes |
|---|---|---|---|
| `include_completed` | boolean |  | Include completed tasks |
| `max_results` | integer |  | Maximum number of tasks to retrieve |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_update_task`

Update an existing task.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Task item ID |
| `subject` | string |  | New subject (optional) |
| `body` | string |  | New body (optional) |
| `due_date` | string |  | New due date (ISO 8601 format, optional) |
| `percent_complete` | integer |  | Percent complete (0-100, optional) |
| `importance` | string |  | New importance (optional)  **enum:** Low, Normal, High |
| `categories` | array |  | Replace task categories with this list (Issue #114). Empty list clears. |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_complete_task`

Mark a task as complete.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Task item ID to complete |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_delete_task`

Delete a task.

| param | type | req | notes |
|---|---|---|---|
| `item_id` | string | ✓ | Task item ID to delete |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_list_folders`

List mailbox folder hierarchy. `root` is the top of the mailbox (Top of Information Store). Each folder carries `id`, `name`, `children`; one EWS request per listed folder, so keep `depth` small.

| param | type | req | notes |
|---|---|---|---|
| `parent_folder` | string |  | Parent folder to start from (default: root)  **enum:** root, inbox, sent, drafts, deleted, junk, calendar, contacts, tasks |
| `parent_folder_id` | string |  | Parent folder ID (alternative to parent_folder) |
| `depth` | integer |  | Maximum depth to traverse (1-10) |
| `include_hidden` | boolean |  | Include hidden folders |
| `include_counts` | boolean |  | Include item counts for each folder |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_find_folder`

> Returns each match's full `path` and `id` — the way to target a nested folder
> in `move_email` (a bare name only resolves at the top level or directly under
> Inbox).

Find folder candidates by name/path with exact, prefix, contains, or fuzzy matching.

| param | type | req | notes |
|---|---|---|---|
| `query` | string |  | Folder name or path query. If omitted, returns folders in scope. |
| `parent_folder` | string |  | Parent folder scope (default: root)  **enum:** root, inbox, sent, drafts, deleted, junk, calendar, contacts, tasks |
| `parent_folder_id` | string |  | Parent folder ID scope (alternative to parent_folder) |
| `depth` | integer |  | Maximum depth to traverse (1-10) |
| `match_mode` | string |  | Matching strategy for query  **enum:** auto, exact, prefix, contains, fuzzy |
| `max_results` | integer |  | Maximum number of candidates to return (1-100) |
| `include_hidden` | boolean |  | Include hidden/system folders in search |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_manage_folder`

> **Disabled by default** in this deployment (in `DISABLED_TOOLS`): under app-only
> OAuth every action succeeds on the server and then reports an error (the
> post-save folder-cache update walks non-IPM folders), and `permanent=false`
> still HARD-deletes (exchangelib folders have no move-to-trash). Calls return 404.

Create, delete, rename, or move a mailbox folder.

| param | type | req | notes |
|---|---|---|---|
| `action` | string | ✓ | Folder operation to perform  **enum:** create, delete, rename, move |
| `folder_name` | string |  | Name for new folder (create action) |
| `folder_id` | string |  | Folder ID (required for delete, rename, move) |
| `parent_folder` | string |  | Parent folder for create action  **enum:** root, inbox, sent, drafts, deleted, junk, calendar, contacts, tasks |
| `parent_folder_id` | string |  | Parent folder ID for create action (alternative to parent_folder) |
| `folder_class` | string |  | Folder class for create (type of items)  **enum:** IPF.Note, IPF.Appointment, IPF.Contact, IPF.Task |
| `new_name` | string |  | New name (rename action) |
| `destination` | string |  | Target parent folder — standard name (move action). Prefer destination_folder_id for custom folders.  **enum:** root, inbox, sent, drafts, deleted, junk, calendar, contacts, tasks |
| `destination_folder_id` | string |  | Target parent folder id (move action). Same shape as move_email's destination_folder_id. |
| `permanent` | boolean |  | Permanently delete (true) or soft delete (false). Alias: hard_delete. |
| `hard_delete` | boolean |  | Alias for 'permanent' for callers matching delete_email shape. |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_find_person`

Search for people across GAL, contacts, and email history.

| param | type | req | notes |
|---|---|---|---|
| `query` | string |  | Name, email, or domain to search. Optional when source='contacts' (lists all contacts) |
| `source` | string |  | Where to search: all (GAL+contacts+email), gal (Active Directory only), contacts (personal contacts), email_history, domain  **enum:** all, gal, contacts, email_history, domain |
| `include_stats` | boolean |  | Include communication statistics |
| `time_range_days` | integer |  | Days back to search email history |
| `max_results` | integer |  | Maximum results to return |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

### `mcp_outlook_analyze_contacts`

Analyze communication history, network patterns, top contacts, VIPs, and dormant relationships.

| param | type | req | notes |
|---|---|---|---|
| `analysis_type` | string | ✓ | Type of analysis: communication_history (with a specific person), overview/top_contacts/by_domain/dormant/vip (network analysis)  **enum:** communication_history, overview, top_contacts, by_domain, dormant, vip |
| `email` | string |  | Email address (required for communication_history) |
| `days_back` | integer |  | Days back to analyze |
| `max_emails` | integer |  | Max recent emails to include (communication_history) |
| `include_topics` | boolean |  | Extract topics from subjects (communication_history) |
| `top_n` | integer |  | Number of top results (network analysis) |
| `dormant_threshold_days` | integer |  | Days without contact to consider dormant |
| `vip_email_threshold` | integer |  | Minimum emails to qualify as VIP |
| `target_mailbox` | string |  | Email address to operate on (requires impersonation/delegate access) |

