"""Outlook master category list: list_categories tool + name validation (deployment patch).

Bind-mounted into the upstream image at ``/app/src/categories.py``.
``ListCategoriesTool`` is registered by the main.py patch; ``canonical_categories``
validates ``update_email``'s ``add_categories`` (patched ``tools/email_tools.py``).
Standalone new module (not an upstream file); same pattern as
``archive_email.py``.

Outlook keeps the mailbox's master category list (name + colour) as the
``CategoryList`` user-configuration item (XML) in the Calendar folder. It is read
with one GetUserConfiguration call on ``account.calendar`` — a distinguished
folder fetched by direct GetFolder, no folder-map traversal. Upstream never
reads it, so an agent could only guess names, and a typo silently became a new
colourless category.

exchangelib + stdlib only — no new dependencies.
"""

import xml.etree.ElementTree as ET
from typing import Any, Dict

from .tools.base import BaseTool
from .exceptions import ToolExecutionError
from .utils import format_success_response


def get_master_categories(account):
    """[{name, color}] from the mailbox's master category list (Outlook colour preset index)."""
    config = account.calendar.get_user_configuration(name="CategoryList", properties="XmlData")
    if not config or not config.xml_data:
        return []
    return [
        {"name": el.get("name"), "color": el.get("color")}
        for el in ET.fromstring(config.xml_data).iter()
        if el.tag.rpartition("}")[2] == "category" and el.get("name")
    ]


def canonical_categories(account, names):
    """Map ``names`` (case-insensitive) to their master-list spelling -> (names, warning).

    Unknown names raise. If the master list can't be read, names pass through
    unvalidated and a warning is returned instead.
    """
    try:
        master = [c["name"] for c in get_master_categories(account)]
    except Exception as e:
        return list(names), (
            f"Master category list unreadable ({type(e).__name__}: {e}); "
            "category names were not validated"
        )
    by_lower = {m.lower(): m for m in master}
    unknown = [n for n in names if n.strip().lower() not in by_lower]
    if unknown:
        raise ToolExecutionError(
            f"Unknown categories: {', '.join(unknown)}. "
            f"Allowed (master list): {', '.join(master) or '(empty)'}"
        )
    return [by_lower[n.strip().lower()] for n in names], None


class ListCategoriesTool(BaseTool):
    """List the mailbox's Outlook master categories."""

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": "list_categories",
            "description": (
                "List the mailbox's Outlook master categories (name + colour preset). "
                "update_email add_categories accepts only these names."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "target_mailbox": {
                        "type": "string",
                        "description": "Email address to operate on (requires impersonation/delegate access)",
                    },
                },
            },
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        target_mailbox = kwargs.get("target_mailbox")
        try:
            account = self.get_account(target_mailbox)
            mailbox = self.get_mailbox_info(target_mailbox)
            categories = get_master_categories(account)
            return format_success_response(
                f"{len(categories)} master categories",
                categories=categories,
                mailbox=mailbox,
            )
        except ToolExecutionError:
            raise
        except Exception as e:
            self.logger.error(f"Failed to read master categories: {e}")
            raise ToolExecutionError(f"Failed to read master categories: {e}")
