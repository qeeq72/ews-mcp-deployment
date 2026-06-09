# Research → Artifact → Email / Broadcast workflows

Captured from real session (June 2026): researching a topic, creating an HTML
presentation as an artifact, sending it as an email attachment; and mass-sending
multiple separate emails to the same recipient.

## Workflow A: Research topic → Create HTML artifact → Email with attachment

This is the pattern used to answer a question from a third party with a
self-contained mini-presentation.

### Step 1: Research the topic

Use `delegate_task` with `toolsets=["browser"]` to research in parallel, or
`browser_navigate` directly to official docs. Collect the full page content
via `browser_console(expression="document.body.innerText")`.

### Step 2: Create the artifact

Write an HTML file on the agent filesystem (e.g. `/opt/data/presentation.html`).
Style it as a self-contained dark-themed slide deck with inline CSS.

```python
write_file(path="/opt/data/presentation.html", content=html_content)
```

### Step 3: Base64-encode and send

The MCP server cannot see agent-local file paths. Always use
`inline_attachments` with base64 content.

```python
# In execute_code: read file + base64 encode
import base64
with open('/opt/data/presentation.html', 'rb') as f:
    b64 = base64.b64encode(f.read()).decode('utf-8')
print(b64)  # copy the output
```

Then attach inline:
```
mcp_outlook_send_email(
    to=["recipient@example.com"],
    subject="Тема с презентацией",
    body="Краткое сопроводительное письмо...",
    body_format="html",
    inline_attachments=[{
        "file_name": "presentation.html",
        "file_content": "<base64 string>",
        "content_type": "text/html"
    }]
)
```

### Pitfalls

- **File path from write_file is NOT visible to MCP.** Attempting
  `attachments=["/opt/data/file.html"]` will fail with
  `ValidationError: Attachment file not found`. Always use base64
  `inline_attachments`.
- **Base64 string length limits** — the tool-call parameter can hold
  ~50KB base64 (~37KB raw file). For the HTML presentations in this
  workflow (10-20KB) this is well within bounds.
- **HTML attachments don't render inline in all mail clients.** Some
  show them as downloadable files. This is expected — the content is
  meant to be opened in a browser.

---

## Workflow B: Send multiple separate emails (broadcast)

Used when the user asks to send N independent pieces of content as
separate emails to the same recipient (e.g. 10 news items, each as
its own email).

### Pattern

Make N parallel (or sequential) `mcp_outlook_send_email` calls, one
per item. Each email is fully self-contained:

```
# Batch-send example — all calls in parallel:
mcp_outlook_send_email(subject="1/10. First topic", to=[addr], body="...")
mcp_outlook_send_email(subject="2/10. Second topic", to=[addr], body="...")
...
mcp_outlook_send_email(subject="10/10. Last topic", to=[addr], body="...")
```

### Conventions

- **Number the subjects** with `1/10`, `2/10`, etc. so the recipient
  can see order and progress.
- **Keep each email self-contained** — the body should make sense alone
  (include source link, date, key facts).
- **Parallel sends** work fine — the Outlook MCP server handles
  concurrent send_email calls without issues. No need to serialize.
- **Track with a todo list** so you can monitor progress visually:

```
todo(merge=true, todos=[
    {"id": "news1", "content": "Send news 1", "status": "in_progress"},
    {"id": "news2", "content": "Send news 2", "status": "pending"},
    ...
])
```

### When to use this vs. a single email with all content

| Use case | Send separately | Send as one |
|---|---|---|
| Each item is long (3+ paragraphs) | ✓ Better | ✗ Wall of text |
| Each item deserves its own subject line | ✓ Better | ✗ One generic subject |
| Items are independent (no intro/conclusion) | ✓ Better | ✗ Feels disjointed |
| Items form a coherent report | ✗ Spammy | ✓ Better |
| Recipient briefed "expect N separate items" | ✓ Clear | ✗ Confusing |

### Pitfalls

- **No rate-limiting** — you can send 10+ emails in one batch turn.
  The MCP server processes them sequentially on its side.
- **Each send_email call is an independent HTTP call** to Exchange.
  No batching available — but parallel calls from one agent turn
  are processed concurrently.
- **Avoid numbered subject spam flags** — some aggressive filters
  dislike `N/10` patterns. For less frequent sends (2-3 emails)
  use descriptive subjects without numbering.
