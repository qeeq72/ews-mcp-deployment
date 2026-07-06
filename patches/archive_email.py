"""App-only-OAuth-safe email archiving tool (deployment patch).

Bind-mounted into the upstream image at ``/app/src/archive_email.py`` and wired
into ``src/main.py``'s ``register_tools()`` by the thin main.py patch. Standalone
new module (not an upstream file); same pattern as ``online_meeting.py`` /
``calendar_links.py``.

Why it exists: upstream has no archive tool, and its substitutes (``move_email``,
``manage_folder``) resolve/create folders by walking ``Folder.children`` /
``account.root``, which builds exchangelib's ``Root._folders_map`` — a DEEP
traversal of the mailbox root that touches non-IPM system folders app-only OAuth
cannot read -> "Not allowed to access Non IPM folder." (that error class isn't in
exchangelib's suppressed set, so it propagates and kills the call).

How this targets the RIGHT folder: the standard one-click Archive folder has a
distinguished id ``archive`` in EWS — it is the exact folder Outlook's "Archive"
button uses, and it is locale-proof (on a Russian mailbox its display name is
"Архив", not "Archive" — matching by name would create a duplicate, which is the
bug an earlier iteration hit). exchangelib 5.0.3 doesn't model this folder as a
class, so we declare a tiny ``WellknownFolder`` subclass with
``DISTINGUISHED_FOLDER_ID = "archive"`` and fetch it with ``get_distinguished`` —
a DIRECT ``GetFolder(DistinguishedFolderId='archive')`` that never builds the
root map (verified: resolves to the mailbox's real Archive, e.g. "Архив").
Exchange Online auto-provisions this folder on demand, so no CreateFolder is
needed. The message is then moved with ``item.move(folder)``.

exchangelib + stdlib only — no new dependencies.
"""

from typing import Any, Dict

from exchangelib.folders import WellknownFolder

from .tools.base import BaseTool
from .exceptions import ToolExecutionError
from .utils import find_message_for_account, format_success_response


class _OneClickArchive(WellknownFolder):
    """The mailbox's standard one-click Archive folder (EWS distinguished id
    ``archive``). Not modelled by exchangelib 5.0.3, so declared here. It is NOT
    added to any ``WELLKNOWN_FOLDERS`` traversal list, so it never participates in
    the ``Root._folders_map`` deep scan — we only ever fetch it directly."""

    DISTINGUISHED_FOLDER_ID = "archive"


def get_archive_folder(account):
    """Return the mailbox's real one-click Archive folder via direct GetFolder
    (locale-proof, no root-map traversal)."""
    return _OneClickArchive.get_distinguished(root=account.root)


class ArchiveEmailTool(BaseTool):
    """Move an email to the mailbox's standard Archive folder (app-only-OAuth safe)."""

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": "archive_email",
            "description": (
                "Archive an email by moving it to the mailbox's standard Archive "
                "folder — the exact folder Outlook's one-click Archive uses "
                "(resolved by its EWS distinguished id, so it is correct on any "
                "mailbox language). Works under app-only OAuth, unlike "
                "move_email / manage_folder. Use this to archive a message out of "
                "the Inbox."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "Email message ID to archive",
                    },
                    "target_mailbox": {
                        "type": "string",
                        "description": "Email address to operate on (requires impersonation/delegate access)",
                    },
                },
                "required": ["message_id"],
            },
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        """Archive an email by moving it to the standard Archive folder."""
        message_id = kwargs.get("message_id")
        target_mailbox = kwargs.get("target_mailbox")

        if not message_id:
            raise ToolExecutionError("message_id is required")

        try:
            account = self.get_account(target_mailbox)
            mailbox = self.get_mailbox_info(target_mailbox)

            folder = get_archive_folder(account)
            archive_name = folder.name

            item = find_message_for_account(account, message_id)
            item.move(folder)

            self.logger.info(f"Email {message_id} archived to '{archive_name}' in mailbox: {mailbox}")
            return format_success_response(
                f"Email archived to '{archive_name}'",
                message_id=message_id,
                archive_folder=archive_name,
                mailbox=mailbox,
            )
        except ToolExecutionError:
            raise
        except Exception as e:
            self.logger.error(f"Failed to archive email: {e}")
            raise ToolExecutionError(f"Failed to archive email: {e}")
