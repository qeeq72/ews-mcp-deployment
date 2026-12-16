# ews-mcp

A small **deployment wrapper** around the third-party [`ews-mcp`](https://github.com/azizmazrou/ews-mcp)
image — an MCP server that bridges a Microsoft Outlook / Exchange (Office 365)
mailbox to MCP clients (Claude Desktop, Claude Code, etc.) over an HTTP transport
— SSE and/or Streamable-HTTP, selected by `MCP_TRANSPORT`.

There is no application source here. The repo only carries the operational
artifacts: [docker-compose.yml](docker-compose.yml), the upstream bug-fix /
capability [patches/](patches/), an `.env` template, and the client-side usage
[skills/](skills/).

The server is published on `http://127.0.0.1:8000` by default (loopback only;
host address/port set by `MCP_BIND_HOST` / `MCP_HOST_PORT`). The default
deployment (`MCP_TRANSPORT=all`) serves **both** the SSE endpoint (`/sse` +
`/messages`) and the Streamable-HTTP endpoint (`/mcp`) at once; a client connects
to whichever it supports with a `Bearer` token (see [Connect a client](#4-connect-a-client)).

---

## Prerequisites

- **Docker Engine + Compose v2** (`docker compose …`) on any host that runs them
  — Linux, macOS, or Windows; the container runtime (Docker Engine, Docker
  Desktop, colima, Podman, …) doesn't matter.
- **Network egress to Office 365** — outbound HTTPS to `outlook.office365.com`
  and the Azure AD login endpoints.
- **An Azure AD app registration** with **application** (app-only) access to the
  target mailbox — see step 1. You cannot start the server without it.

---

## Setup (before first launch)

### 1. Register an Azure AD app (app-only OAuth)

The server authenticates as the application, not as an interactive user. In the
[Azure Portal](https://portal.azure.com) → **App registrations** → your app:

1. Note the **Application (client) ID**, **Directory (tenant) ID**, and create a
   **client secret**.
2. **API permissions** → add **Office 365 Exchange Online → `full_access_as_app`**
   (an *Application* permission, not Delegated).
3. **Grant admin consent** for that permission. Without consent the OAuth token
   is issued but every EWS call is rejected.

> Why it matters: app-only OAuth is what lets the container run unattended (no
> user sign-in). `full_access_as_app` + admin consent is the exact grant the
> mailbox operations require — anything less fails at connection time.

### 2. Create your `.env`

```bash
cp .env.example .env
```

Then fill in the values (the file is gitignored — never commit it). See
[Environment variables](#environment-variables) for what each one does and why.

### 3. Generate the API key

The server **refuses to start without `MCP_API_KEY`** (it binds to `0.0.0.0` for
Docker port-forwarding, and the upstream guards that with a mandatory key).
Generate a strong one and put it in `.env`:

```bash
openssl rand -hex 32
```

### 4. Connect a client

This is a **standard MCP HTTP server** — the connection contract is the same for
any MCP client (Claude Desktop, Claude Code, a custom agent like Hermes,
etc.). Under the default `MCP_TRANSPORT=all` both transports are live,
so pick whichever your client supports. Only the config *syntax* differs per
client. Every client needs three things:

| Parameter | SSE | Streamable-HTTP |
|---|---|---|
| Transport | `sse` | `http` (a.k.a. `streamable-http`) |
| URL | `http://127.0.0.1:8000/sse` | `http://127.0.0.1:8000/mcp` |
| Auth header | `Authorization: Bearer <your MCP_API_KEY>` | same |

The bound URL alone is **not** enough — the `Bearer` header is mandatory or the
server rejects the connection.

**Claude family** (`.mcp.json`, gitignored) — SSE:

```json
{
  "mcpServers": {
    "ews": {
      "type": "sse",
      "url": "http://127.0.0.1:8000/sse",
      "headers": { "Authorization": "Bearer <your MCP_API_KEY>" }
    }
  }
}
```

…or Streamable-HTTP (`"type": "http"`, `url` ending in `/mcp`):

```json
{
  "mcpServers": {
    "ews": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer <your MCP_API_KEY>" }
    }
  }
}
```

**Any other agent (e.g. Hermes):** register an MCP server (SSE or
Streamable-HTTP) using whatever configuration mechanism that agent provides,
plugging in the matching URL + the same `Bearer` header. There is no
Claude-specific magic in the endpoint.

> To run a single transport instead of both, set `MCP_TRANSPORT` in
> [docker-compose.yml](docker-compose.yml) to `sse`, `streamable-http`, or
> `stdio` (see [Environment variables](#environment-variables)).

> **⚠️ Networking — read this if the client runs elsewhere.** The port is
> published on the host as `127.0.0.1:8000`, i.e. the host's loopback. `127.0.0.1`
> resolves *inside the calling process's network namespace*:
> - **Same host, on the host's loopback** (a process on the Docker host, or a
>   client sharing host networking) → `http://127.0.0.1:8000/sse` works as-is.
> - **A different container** (Hermes in its own container) → `127.0.0.1` points
>   at *that* container, not this server. Connect them instead by either:
>   - putting both on the **same Docker network** and using the service name:
>     `http://ews-mcp:8000/sse` (and change the compose `ports` bind / add the
>     network), or
>   - pointing the client at the **host's reachable address**
>     (`host.docker.internal` on Docker Desktop, or the host LAN IP) — and widen
>     the `ports` bind in [docker-compose.yml](docker-compose.yml) beyond
>     `127.0.0.1` accordingly.
>
> Whichever route you pick, the `MCP_API_KEY` is still the gate — don't expose
> the port without it.

---

## Run

```bash
docker compose up -d        # start (detached)
docker compose logs -f      # follow logs — look for "Successfully connected to Exchange"
curl http://127.0.0.1:8000/health   # → HTTP 200 when ready
docker compose down         # stop
```

A healthy start logs `✓ Successfully connected to Exchange` and (under the default
`all` transport) `Server ready - SSE (/sse) + Streamable-HTTP (/mcp) on
http://0.0.0.0:8000`.

---

## Client usage skill

[skills/](skills/) holds a **client-side skill** that teaches an agent how to
*use* this server — it is not loaded or executed by the container. It documents
the full tool catalog (email, calendar, contacts, tasks, folders, attachments,
plus the agent-secretary layer), the conventions agents trip over (the
base64 attachment boundary, opaque IDs, the UTC time-zone handling), and ready
workflows.

- [skills/SKILL.md](skills/SKILL.md) — entry point and tool index.
- [skills/references/](skills/references/) — per-area tool parameters and
  workflows, extracted from the running server (authoritative).

Make it available to your agent however that agent loads skills (for Claude
Code, place or symlink it under a `skills/` directory it scans). It complements
the connection config from [step 4](#4-connect-a-client): the config gets the
agent *connected*, the skill teaches it to *drive* the mailbox well.

---

## Environment variables

These live in **`.env`** (per-deployment values and secrets).

### Required — the server won't work without these

| Variable | Example | Why it matters |
|---|---|---|
| `EWS_EMAIL` | `mailbox@your-domain.com` | The mailbox the server operates on. Identity for app-only OAuth and the default target of every tool call. |
| `EWS_AUTH_TYPE` | `oauth2` | Selects OAuth2 app-only auth (vs. basic). Must be `oauth2` for Office 365. |
| `EWS_CLIENT_ID` | *(from Azure)* | Azure AD app's client ID — half of the OAuth identity. |
| `EWS_CLIENT_SECRET` | *(from Azure)* | Azure AD app's secret — the credential. **Secret; rotate periodically.** |
| `EWS_TENANT_ID` | *(from Azure)* | Azure AD tenant the app and mailbox belong to. |
| `MCP_API_KEY` | `openssl rand -hex 32` | **Mandatory.** The server binds to `0.0.0.0` and refuses to start without it; it's also the `Bearer` token every client must present. No key → no startup, and no key on the client → connection rejected. |

### Important — has a sensible default, but understand it

| Variable | Default | Why it matters |
|---|---|---|
| `EWS_SERVER_URL` | `https://outlook.office365.com/EWS/Exchange.asmx` | The EWS endpoint. Fixed and well-known for Office 365; change only for on-prem/other clouds. |
| `MCP_TRANSPORT` | `all` | Which MCP transport(s) to serve. `all` (default) = SSE (`/sse`+`/messages`) **and** Streamable-HTTP (`/mcp`) on the one port at once; `sse` / `streamable-http` / `stdio` run a single one. **Set in [docker-compose.yml](docker-compose.yml)** (its `environment:` overrides `.env`), not in `.env`. |
| `MCP_BIND_HOST` | `127.0.0.1` | Host address the server is published on. Default = loopback only. `0.0.0.0` / a LAN IP exposes it to the network — see [Security notes](#security-notes). |
| `MCP_HOST_PORT` | `8000` | Host port the server is published on. Host side only — the container always listens on 8000. Client URLs (`.mcp.json` etc.) must use the same address and port. |
| `TIMEZONE` | `UTC` | **Fallback only**, applied to *naive* datetimes (no offset). Returned times carry `+00:00`. The user roams across time zones, so clients should always send offset-aware ISO 8601 (e.g. `2026-06-10T09:00:00+05:00`) and convert UTC back to the user's local zone on display. `UTC` keeps any accidental naive value unambiguous. Must be an **IANA name** (`UTC`, `Europe/Moscow`), never an offset like `UTC+03:00`. |
| `DISABLED_TOOLS` | `delete_email,delete_contact,manage_folder` | **Per-tool blocklist** — comma-separated tool names dropped at startup. This is the *only* per-tool knob; the `ENABLE_*` flags below are group-level. Enforced server-side by [patches/main.py](patches/main.py): listed tools are removed before any client sees them in `tools/list`, so it applies to every client at once. The default blocks (1) the two highest-risk deletes (`delete_email`, `delete_contact`) and (2) `manage_folder`: under app-only OAuth each action succeeds on the server and then reports an error (exchangelib's post-save folder-cache update walks non-IPM folders), and its "soft" delete is really a permanent hard delete. `find_folder` and `search_by_conversation` were blocked too until [patches/folder_resolve_patch.py](patches/folder_resolve_patch.py) fixed folder enumeration — remove them from an older `.env`. Add `delete_appointment` / `delete_task` / `delete_attachment` to block more, or leave empty to disable nothing. |

### Optional — tuning and feature toggles

| Variable | Default | Purpose |
|---|---|---|
| `ENABLE_CACHE` / `CACHE_TTL` | `true` / `300` | In-memory response caching and its TTL (seconds). |
| `CONNECTION_POOL_SIZE` | `10` | EWS connection pool size. |
| `REQUEST_TIMEOUT` | `30` | Per-request timeout (seconds). |
| `RATE_LIMIT_ENABLED` / `RATE_LIMIT_REQUESTS_PER_MINUTE` | `true` / `60` | Client-side rate limiting against EWS throttling. |
| `ENABLE_EMAIL` / `ENABLE_CALENDAR` / `ENABLE_CONTACTS` / `ENABLE_TASKS` | `true` | Toggle whole tool **groups**. Disable what you don't use to shrink the tool surface. (Upstream also exposes `ENABLE_FOLDERS`/`ENABLE_ATTACHMENTS`, but in this image they are no-ops — folders are always registered and attachments ride on `ENABLE_EMAIL`.) |
| `ENABLE_AUDIT_LOG` | `true` | Write an audit log of actions under `./logs`. |
| `MAX_ATTACHMENT_SIZE` | `10485760` | Max attachment size in bytes (10 MB). |

---

## Patches

The upstream image has two OAuth bugs plus capabilities it lacks. We don't
rebuild it — [patches/](patches/) holds modified upstream files and new modules
bind-mounted read-only over `/app/src/` in compose:

- [patches/auth.py](patches/auth.py) — wraps the identity in an `Identity` object
  (`OAuth2Credentials` requires it, not a bare string).
- [patches/ews_client.py](patches/ews_client.py) — tests the connection via
  `account.inbox.total_count` instead of `account.root.tree()`, which app-only
  OAuth can't traverse ("Not allowed to access Non IPM folder.").
- [patches/config.py](patches/config.py) — a copy of the upstream file with two
  `# PATCH` edits: widens the `mcp_transport` pydantic `Literal` to also accept
  `"streamable-http"` and `"all"` (without it, pydantic rejects those values in
  `Settings.__init__` before `main.py` runs), and extends the
  non-loopback-requires-`MCP_API_KEY` guard (previously `sse`-only) to those
  transports.
- [patches/main.py](patches/main.py) — a copy of the upstream file with seven
  inserted blocks (each marked `--- PATCH … --- END PATCH ---`):
  - a **per-tool blocklist** via the `DISABLED_TOOLS` env var (see below);
    upstream only toggles tools by group (`ENABLE_*`), this drops individual
    tools for every client at once.
  - registration of the **Teams-aware calendar tools** — just imports +
    register: it adds `create_online_meeting` and replaces `get_calendar` with
    the join-link-aware version. The implementations live in the modules below.
  - registration of the **email archiving tool** — imports + registers
    `archive_email` (implementation in the module below).
  - registration of the **master-categories tool** — imports + registers
    `list_categories` (implementation in `categories.py` below).
  - the **folder-access monkey-patches** — imports `folder_resolve_patch` and
    calls `apply()` (implementation in the module below).
  - **transport selection** — reads `MCP_TRANSPORT` and routes
    `streamable-http` / `all` to the new method below, leaving the upstream
    `stdio` / `sse` branches intact.
  - the **`run_streamable_http()` method** — serves Streamable-HTTP (`/mcp`) via
    the SDK's `StreamableHTTPSessionManager`, and (in `all` mode) the SSE
    endpoints on the same port, driving the same low-level server. `run_sse()`
    is left untouched, so existing `/sse` clients carry zero risk.
- [patches/online_meeting.py](patches/online_meeting.py) — a **new module** (not
  an upstream file) implementing `create_online_meeting`, which mints a real
  **Microsoft Teams** join link. EWS (and thus `create_appointment`) cannot
  generate one — that capability lives only in Microsoft Graph. The tool creates
  the event via Graph (`isOnlineMeeting: true`), reusing the **same app-only
  credentials** already configured for EWS (no new creds). Stdlib-only, no new
  dependencies. It needs extra Graph grants to actually mint the link — see
  [Teams online meetings](#teams-online-meetings-create_online_meeting).
- [patches/calendar_links.py](patches/calendar_links.py) — a **new module** (not
  an upstream file) that subclasses the upstream `GetCalendarTool` to also
  surface each event's Teams link. Upstream `get_calendar` omits the event body,
  and EWS has no first-class "join URL" field, so the call link was invisible to
  clients. This override additionally fetches the `body` and extracts the
  `https://teams.microsoft.com/…` link, adding `is_online_meeting` + `join_url`
  to every returned event. Works for any Teams meeting (this server, Outlook,
  anyone); the EWS `item_id` is preserved so `update`/`delete_appointment` still
  work. Stdlib + exchangelib only.
- [patches/archive_email.py](patches/archive_email.py) — a **new module** (not an
  upstream file) implementing `archive_email`, which moves messages (up to 10 per
  call, `message_ids`) to the mailbox's **standard one-click Archive** folder —
  the exact folder Outlook's Archive button uses. The Archive folder has the EWS
  **distinguished id `archive`** (locale-proof — its display name here is
  `Архив`, and matching by the English name would create a duplicate), so the
  tool fetches it with a direct `GetFolder` and moves the messages there — no
  enumeration, no `CreateFolder`, no Graph. Stdlib + exchangelib only.
- [patches/folder_resolve_patch.py](patches/folder_resolve_patch.py) — a **new
  module** (not an upstream file) of **monkey-patches** for the root cause of
  most app-only failures: exchangelib answers `folder.children` from a deep
  traversal of the mailbox's system root, which hits non-IPM folders ("Not
  allowed to access Non IPM folder.") and isn't cached, so it fails on every
  call. Upstream mostly swallowed that: `list_folders` returned no subfolders,
  `search_by_conversation` returned nothing, `move_email destination_folder_id`
  failed for every folder. `apply()` replaces `.children` with a shallow
  `FindFolder` on the folder itself, `find_folder_by_id` with one direct
  `GetFolder`, the standard `"root"` folder with `msg_folder_root`, the folder
  resolver with a map-free one (also maps `archive`/`Архив` to the one-click
  Archive), and `find_message_for_account` with one folder-agnostic `GetItem`.
  It rebinds each name in every module of the app that imported it. Stdlib +
  exchangelib only.
- [patches/categories.py](patches/categories.py) — a **new module** (not an
  upstream file) implementing `list_categories`: reads the mailbox's Outlook
  master category list (the `CategoryList` user configuration in the Calendar
  folder, one `GetUserConfiguration` call). `update_email`'s `add_categories`
  is validated against it (case-insensitive, normalised to the master
  spelling); if the list can't be read, names pass unvalidated with a
  `warning`. Stdlib + exchangelib only.
- [patches/email_tools.py](patches/email_tools.py) — the full upstream
  `tools/email_tools.py` with inserted `PATCH` blocks: `read_emails` honours
  `format` / `include_body` / `trim_quoted` (upstream parsed and ignored them);
  `move_email` and `update_email` take `message_ids` (1–10, per-email
  `succeeded` / `failed`, `success=false` if any failed; moved emails get
  `new_message_id`); `update_email` replaces the wholesale `categories` with
  `add_categories` / `remove_categories` and saves only the changed fields.

**After bumping the image tag**, re-extract the upstream originals
(`docker run --rm --entrypoint sh <image> -c "cat /app/src/auth.py"`) and
re-apply the `auth.py` / `ews_client.py` / `config.py` fixes if upstream changed
those files (for `config.py`, if upstream already accepts `streamable-http` you
can drop that patch; also confirm `StreamableHTTPSessionManager` still exists in
the image's `mcp` SDK). `main.py` is the full upstream file with the seven inserted
blocks, and `email_tools.py` the full upstream `tools/email_tools.py` with its
`PATCH` blocks — re-extract both and re-insert the blocks so you don't pin stale
copies. `online_meeting.py`
is self-contained (depends only on the image's `BaseTool` / `exceptions` /
`utils`); `calendar_links.py` subclasses the upstream `GetCalendarTool` and
mirrors its EWS query, so after a bump confirm those interfaces still exist and
that the upstream `get_calendar` query hasn't gained fields you want to keep.
`archive_email.py` fetches the `archive` distinguished folder via a
`WellknownFolder` subclass + `get_distinguished`; `folder_resolve_patch.py`
replaces exchangelib's `BaseFolder.children` property and uses
`FolderCollection.find_folders` / `.resolve`; `categories.py` uses
`Folder.get_user_configuration`; the batch tools use `Account.bulk_move` /
`Account.fetch`. After a bump confirm those exchangelib interfaces still exist,
EWS still honours the `archive` distinguished id, and the upstream helpers
`folder_resolve_patch.py` replaces (`find_folder_by_id`,
`get_standard_folder_map` in `folder_tools.py`; `resolve_folder_for_account` in
`email_tools.py`; `find_message_for_account` in `utils.py`) still exist with the
same signatures. Then run the [smoke test](#smoke-test).

### Smoke test

[scripts/smoke.py](scripts/smoke.py) (stdlib only) checks a running deployment
through the REST surface. Read-only by default; `--mutate` sends one test email
to yourself, moves it (by path and by folder id), adds and removes a category,
drafts a reply, archives it, then moves it, its Sent Items copy and the draft to
Deleted Items. It
needs a test folder `Inbox/MCP-Smoke/Nested` created by hand in Outlook
(override with `SMOKE_FOLDER`). The key comes from your shell, never printed:

```bash
set -a; source .env; set +a
python3 scripts/smoke.py            # read-only
python3 scripts/smoke.py --mutate   # also changes the mailbox (one test email)
```

---

## Teams online meetings (`create_online_meeting`)

`create_appointment` (EWS) creates a calendar event but **cannot** attach a
Microsoft Teams join link — that is a Microsoft Graph capability, not an EWS
one. The [patches/main.py](patches/main.py) patch adds a separate
`create_online_meeting` tool that creates the event through Graph with
`isOnlineMeeting: true`, so Graph generates a real Teams meeting and returns its
`join_url`. The returned `item_id` is an **EWS** id (resolved right after
creation), so it works directly with `update_appointment` / `delete_appointment`
— the raw Graph id comes back as `graph_event_id`.

It reuses the **same app-only credentials** as EWS (`EWS_CLIENT_ID` /
`EWS_CLIENT_SECRET` / `EWS_TENANT_ID`) — **no new credentials and no new `.env`
entries.** It only requests a Graph token instead of an EWS one. But the Azure
app needs two extra grants beyond the EWS setup:

1. **Graph API permissions** (Azure Portal → your app → *API permissions* →
   *Microsoft Graph* → *Application*), then **Grant admin consent**:
   - `Calendars.ReadWrite` — create the event.
   - `OnlineMeetings.ReadWrite.All` — mint the Teams link.
2. **Application access policy** (Teams PowerShell) — app-only meeting creation
   requires an explicit policy authorising the app to act for the mailbox:
   ```powershell
   New-CsApplicationAccessPolicy -Identity ews-teams-meetings `
     -AppIds "<your EWS_CLIENT_ID>" -Description "ews-mcp Graph online meetings"
   Grant-CsApplicationAccessPolicy -PolicyName ews-teams-meetings `
     -Identity "<your EWS_EMAIL>"
   ```

**Until both are in place** the tool does *not* fake success: Graph would create
a link-less event, so the tool detects the missing link, **rolls the event back**,
and returns an explicit error naming the missing `OnlineMeetings.ReadWrite.All`
permission / access policy. Once granted, the same call returns `join_url`.

> Heads-up: EWS for Exchange Online is being retired by Microsoft (Oct 2026).
> This Graph-backed tool is also the first step off EWS for this deployment.

---

## Security notes

- By default the server is bound to `127.0.0.1` only (`MCP_BIND_HOST`) — keep it
  local unless you have a specific reason to expose it. When you set
  `MCP_BIND_HOST` to `0.0.0.0` or a LAN IP, `MCP_API_KEY` is the only gate and
  the transport is plain HTTP (the key travels in cleartext): put a TLS reverse
  proxy and/or a firewall allowlist in front, and use a long random key.
- `.env`, `.mcp.json`, `data/`, and `logs/` are gitignored — they hold
  credentials, the live API key, the cached mailbox, and message content. Never
  commit them.
- Rotate `MCP_API_KEY` and `EWS_CLIENT_SECRET` if either is ever exposed.

---

## Updating the image

The image is pinned to a `sha-<commit>` tag (upstream publishes no semver tags).
To upgrade: pick a newer `sha-<commit>` tag, update the `image:` line in
[docker-compose.yml](docker-compose.yml), re-verify the patches still apply
(see above), then `docker compose pull && docker compose up -d` and run the
[smoke test](#smoke-test).
