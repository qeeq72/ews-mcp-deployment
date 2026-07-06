"""App-only-OAuth-safe folder resolver (deployment patch, monkey-patch).

Bind-mounted at ``/app/src/folder_resolve_patch.py`` and activated by a one-line
``apply()`` call from the main.py patch. Standalone new module.

Problem: upstream ``resolve_folder_for_account`` (in ``tools/email_tools.py``)
resolves a folder name/path by walking ``current_folder.children`` /
``account.root`` (its nested ``traverse_folder_path`` / ``search_folder_tree``).
Those build exchangelib's ``Root._folders_map`` — a DEEP traversal of the mailbox
root that hits non-IPM system folders app-only OAuth cannot read -> "Not allowed
to access Non IPM folder." So any tool resolving a subfolder / custom folder by
name or path (``read_emails folder=Archive``, ``move_email`` by path,
``search_emails`` in a subfolder, rule destinations) blew up — including reading
back what ``archive_email`` just filed.

Fix: a drop-in replacement that never touches ``.children`` / ``account.root``.
It reaches folders through DIRECT GetFolder (the distinguished-folder map for
standard folders; ``account.msg_folder_root`` for the top-level anchor — both
verified reachable under app-only OAuth) and enumerates children with the
``FindFolder`` EWS service scoped to a reachable parent (``FolderCollection.
find_folders`` — a direct service call, not the map). This also lifts the old
limitation: top-level custom folders (siblings of Inbox) now resolve, because
``msg_folder_root`` is reachable and its shallow children are IPM.

``apply()`` rebinds the name in every module that references it: ``email_tools``
(bare-name callers), ``rule_tools`` (bound at its import), and ``utils`` (where
``folder_tools`` lazily imports it). Python resolves the global at call time, so
rebinding the module attribute redirects all callers.

exchangelib + stdlib only — no new dependencies.
"""

from exchangelib.folders import FolderCollection

from .exceptions import ToolExecutionError
from .utils import safe_get
from .tools import email_tools as _email_tools
from .tools.folder_tools import get_standard_folder_map, find_folder_by_id
from .tools.email_tools import is_exchange_folder_id
from .archive_email import get_archive_folder

# Names that should resolve to the mailbox's standard one-click Archive folder,
# regardless of its localized display name.
_ARCHIVE_ALIASES = {"archive", "архив"}


def _find_child(account, parent, name):
    """Return the immediate child of ``parent`` named ``name`` (case-insensitive),
    or None. Uses the FindFolder EWS service scoped to ``parent`` (shallow) — a
    direct service call that does NOT build ``Root._folders_map``.
    """
    target = name.strip().lower()
    for child in FolderCollection(account=account, folders=[parent]).find_folders(depth="Shallow"):
        if isinstance(child, Exception):
            continue
        if (safe_get(child, "name", "") or "").strip().lower() == target:
            return child
    return None


async def resolve_folder_for_account(account, folder_identifier: str):
    """Drop-in replacement for the upstream resolver, app-only-OAuth safe.

    Order mirrors upstream: standard name -> folder ID -> path -> bare custom
    name. Traversal uses FindFolder scoped to a reachable anchor
    (``msg_folder_root`` for top-level, or a standard distinguished folder)
    instead of ``.children`` / ``account.root``.
    """
    folder_identifier = folder_identifier.strip()

    folder_map = get_standard_folder_map(account)
    try:
        folder_map["trash"] = account.trash
    except Exception:
        pass

    low = folder_identifier.lower()

    # Try 0: the standard one-click Archive folder, by its EWS distinguished id
    # (locale-proof — matches "Archive"/"Архив"/etc. to the same real folder).
    if low in _ARCHIVE_ALIASES:
        try:
            return get_archive_folder(account)
        except Exception:
            pass  # fall through to generic resolution

    # Try 1: standard folder name (case-insensitive) — distinguished, no map.
    if low in folder_map:
        return folder_map[low]

    # Try 2: explicit Exchange folder ID. Upstream walks account.root (builds the
    # map); guard it so a non-IPM failure degrades to a clean error.
    if is_exchange_folder_id(folder_identifier):
        try:
            found = find_folder_by_id(account.root, folder_identifier)
        except Exception:
            found = None
        if found:
            return found
        raise ToolExecutionError(
            f"Folder ID '{folder_identifier[:20]}...' not found or not reachable "
            f"under app-only OAuth. Use a name or path (e.g. 'Archive', 'Inbox/Sub')."
        )

    def traverse(start_folder, path_parts):
        current = start_folder
        for part in path_parts:
            nxt = _find_child(account, current, part)
            if nxt is None:
                raise ToolExecutionError(
                    f"Subfolder '{part}' not found under '{safe_get(current, 'name', '?')}'"
                )
            current = nxt
        return current

    # Anchor for top-level folders: msg_folder_root via DIRECT GetFolder (no map).
    root = account.msg_folder_root

    # Try 3: folder path (e.g. "Archive", "Inbox/Sub", "Archive/2024").
    if "/" in folder_identifier:
        parts = [p.strip() for p in folder_identifier.split("/") if p.strip()]
        if not parts:
            raise ToolExecutionError("Folder path is empty")
        head = parts[0].lower()
        if head in folder_map:
            return traverse(folder_map[head], parts[1:])
        # Leading segment isn't a standard folder -> treat the whole path as
        # top-level (relative to msg_folder_root).
        return traverse(root, parts)

    # Try 4: bare custom folder name — top-level first (msg_folder_root), then
    # under Inbox as a fallback for Inbox-nested layouts.
    child = _find_child(account, root, folder_identifier)
    if child:
        return child
    try:
        child = _find_child(account, account.inbox, folder_identifier)
    except Exception:
        child = None
    if child:
        return child

    raise ToolExecutionError(
        f"Folder '{folder_identifier}' not found. Standard folders: "
        f"{', '.join(folder_map.keys())}. For nested folders use a path "
        f"(e.g. 'Inbox/Sub')."
    )


def apply():
    """Rebind resolve_folder_for_account in every module that references it."""
    _email_tools.resolve_folder_for_account = resolve_folder_for_account
    try:
        from .tools import rule_tools as _rule_tools
        _rule_tools.resolve_folder_for_account = resolve_folder_for_account
    except Exception:
        pass
    try:
        from . import utils as _utils
        _utils.resolve_folder_for_account = resolve_folder_for_account
    except Exception:
        pass
