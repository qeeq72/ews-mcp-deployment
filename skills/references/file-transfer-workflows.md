# File transfer workflows: Hermes ↔ Outlook ↔ Telegram

Captured from real session (June 2026) — file transfer between the three systems.

## Architecture

```
Telegram (user)  ←MEDIA:→  Hermes Agent (local fs)  ←base64→  Outlook MCP (separate container)
```

Key constraint: **Outlook MCP and Hermes Agent run on different filesystems.**
- Hermes sees `/tmp/`, `/opt/data/`, etc.
- Outlook MCP sees `/app/downloads/`
- No shared mount by default.

---

## Workflow A: Web content → compact text → Outlook attachment

Best for attaching documentation, articles, or web pages.

**Step 1: Extract text from the web page**
```python
# Use browser_console to get innerText of the main article
browser_console(expression="document.querySelector('article').innerText")
```

**Step 2: Write compact text**
```python
write_file(path="/tmp/article.txt", content=text_content)
```

**Step 3: Base64-encode and attach**
```python
# In execute_code:
import base64
with open('/tmp/article.txt', 'rb') as f:
    b64 = base64.b64encode(f.read()).decode('utf-8')
print(f"B64 len: {len(b64)}")  # < ~50000 works reliably

# Then:
mcp_outlook_add_attachment(
    message_id=item_id,
    file_name="Article.txt",
    file_content=b64,
    content_type="text/plain"
)
```

**Step 4: Verify**
```python
mcp_outlook_read_attachment(
    message_id=item_id,
    attachment_name="Article.txt"
)
# Should return content_length > 0
```

**Pitfall:** If `read_attachment` returns `content: ""`, the base64 was truncated mid-upload or the file format isn't extractable (e.g. JS-heavy HTML).

---

## Workflow B: Outlook attachment → Telegram (to user)

**Step 1: Download as base64**
```
mcp_outlook_download_attachment(
    message_id=...,
    attachment_name="...",
    return_as="base64"
)
```
**Do NOT use `return_as="file_path"`** — it will fail with Permission denied.

**Step 2: Decode and save on Hermes filesystem**
```python
# In execute_code:
import base64
data = base64.b64decode(b64_string)
with open('/tmp/outlook_file.txt', 'wb') as f:
    f.write(data)
```

**Step 3: Send to user**
```
send_message(message="MEDIA:/tmp/outlook_file.txt", target="telegram")
```

---

## Workflow C: Telegram file → Outlook attachment

**Step 1:** User sends a file via Telegram. The MEDIA: path is visible in the conversation.

**Step 2:** Read the file and base64-encode it via execute_code.

**Step 3:** Attach inline (same as Workflow A, Step 3).

**Pitfall:** Telegram Bot API limits incoming files to 20 MB. If the user sees "The document is too large or its size could not be verified. Maximum: 20 MB", the file exceeds this and cannot be fetched. Ask for a download link instead.

---

## Limits reference

| Step | Max size | Notes |
|---|---|---|
| Telegram incoming | 20 MB | Bot API limit |
| Telegram outgoing | 50 MB | Bot API limit |
| Base64 in tool call param | ~37 KB raw (~50 KB b64) | Practical soft limit |
| MCP `add_attachment` `file_content` | Same as tool param | No separate limit observed |
| MCP `download_attachment` base64 | No practical limit | Returns full b64 string |
| Curl/terminal download | Unlimited | Timeout: 180-600s |

---

## Working content_type values

- `text/plain` — .txt, .md
- `text/html` — .html (may not extract text via read_attachment)
- `application/pdf` — for PDFs
- `image/png`, `image/jpeg` — for images
- `application/octet-stream` — generic fallback
