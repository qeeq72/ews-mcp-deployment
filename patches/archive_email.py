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
needed. Messages are moved in one MoveItem request via the batch helpers of the
patched ``tools/email_tools.py`` (``message_ids``, max 10, per-item status).

exchangelib + stdlib only — no new dependencies.
"""

from typing import Any, Dict

from exchangelib.folders import WellknownFolder

from .tools.base import BaseTool
from .tools.email_tools import (
    MAX_BATCH_IDS, MESSAGE_IDS_SCHEMA, message_ids_arg, batch_response, bulk_move_messages,
)
from .exceptions import ToolExecutionError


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
                f"Archive up to {MAX_BATCH_IDS} emails in one call by moving them to "
                "the mailbox's standard Archive folder — the exact folder Outlook's "
                "one-click Archive uses (resolved by its EWS distinguished id, so it "
                "is correct on any mailbox language). Returns per-email status. An "
                "archived email gets a NEW id (new_message_id)."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "message_ids": MESSAGE_IDS_SCHEMA,
                    "target_mailbox": {
                        "type": "string",
                        "description": "Email address to operate on (requires impersonation/delegate access)",
                    },
                },
                "required": ["message_ids"],
            },
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        """Archive emails by moving them to the standard Archive folder."""
        ids = message_ids_arg(kwargs)
        target_mailbox = kwargs.get("target_mailbox")

        try:
            account = self.get_account(target_mailbox)
            mailbox = self.get_mailbox_info(target_mailbox)

            folder = get_archive_folder(account)
            archive_name = folder.name

            succeeded, failed = bulk_move_messages(account, ids, folder)

            self.logger.info(
                f"Archived {len(succeeded)}/{len(ids)} email(s) to '{archive_name}' in mailbox: {mailbox}"
            )
            return batch_response(
                f"Archived to '{archive_name}':", succeeded, failed,
                archive_folder=archive_name, mailbox=mailbox,
            )
        except ToolExecutionError:
            raise
        except Exception as e:
            self.logger.error(f"Failed to archive emails: {e}")
            raise ToolExecutionError(f"Failed to archive emails: {e}")
