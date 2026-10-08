"""App-only-OAuth-safe folder access (deployment patch, monkey-patches).

Bind-mounted at ``/app/src/folder_resolve_patch.py`` and activated by a one-line
``apply()`` call from the main.py patch. Standalone new module.

Root cause: exchangelib answers ``folder.children`` (and so ``walk()`` /
``glob()`` / ``tree()``) from ``Root._folders_map`` — a DEEP FindFolder from the
mailbox's system root that touches non-IPM folders app-only OAuth cannot read
-> "Not allowed to access Non IPM folder." The failure isn't cached, so every
``.children`` call rebuilds the map and fails again. Upstream mostly swallows
it, so tools "worked" but saw nothing: ``list_folders`` returned only the root
(logs: 7/7 calls "Listed 1 folder(s)"), ``search_by_conversation`` returned 0
results, ``move_email destination_folder_id`` failed for every folder.

``apply()`` installs:

1. ``BaseFolder.children`` -> one SHALLOW ``FindFolder`` scoped to the folder
   itself (``FolderCollection.find_folders`` — a direct service call, no map).
   Fixes every ``.children`` / ``walk()`` caller at once. One request per
   folder (cached for a few seconds); leaves (``child_folder_count == 0``) cost
   no request.
2. ``find_folder_by_id`` (tools/folder_tools.py) -> one direct ``GetFolder`` by
   id instead of a recursive walk of the whole tree. Fixes ``move_email`` /
   ``copy_email`` ``destination_folder_id`` and every ``parent_folder_id``.
3. ``get_standard_folder_map`` -> same map, but ``"root"`` is
   ``account.msg_folder_root`` (Top of Information Store, IPM) instead of the
   non-IPM system root. ``list_folders`` / ``find_folder`` default to "root".
4. ``resolve_folder_for_account`` -> a resolver that never touches the map,
   anchored on ``msg_folder_root`` (standard name -> Archive alias -> id ->
   path -> bare name).
5. ``find_message_for_account`` (utils.py) -> one folder-agnostic GetItem.
   Upstream first listed the subfolders of five standard folders (five failing
   map builds per lookup) before a GetItem that finds the item in any folder
   anyway, and returned GetItem's exception objects as if they were the item.

Names imported by-name into upstream modules are rebound in every module of
this package that still points at the original function; Python resolves
globals at call time, so all callers follow.

exchangelib + stdlib only — no new dependencies.
"""

import logging
import sys
import time

from exchangelib.folders import BaseFolder, Folder, FolderCollection

from .exceptions import ToolExecutionError
from . import utils as _utils
from .utils import safe_get
from .tools import email_tools as _email_tools
from .tools import folder_tools as _folder_tools
from .tools.email_tools import is_exchange_folder_id
from .archive_email import get_archive_folder

log = logging.getLogger(__name__)

# Names that should resolve to the mailbox's standard one-click Archive folder,
# regardless of its localized display name.
_ARCHIVE_ALIASES = {"archive", "архив"}

# Captured before apply() rebinds them; _rebind() skips this module so these
# keep pointing at the upstream originals.
_orig_get_standard_folder_map = _folder_tools.get_standard_folder_map
_orig_find_folder_by_id = _folder_tools.find_folder_by_id
_orig_find_message_for_account = _utils.find_message_for_account


# ponytail: tiny TTL cache keyed by folder id (EWS folder ids are unique across
# mailboxes). Upstream touches .children up to 3x per folder in one walk
# (hasattr, truthiness, loop); a folder created/renamed elsewhere shows up after
# at most _CHILDREN_TTL seconds.
_CHILDREN_TTL = 5.0
_children_cache = {}


def _shallow_children(self):
    """``BaseFolder.children`` without ``Root._folders_map``: one shallow FindFolder."""
    if getattr(self, "child_folder_count", None) == 0:
        return FolderCollection(account=self.account, folders=[])
    now = time.monotonic()
    hit = _children_cache.get(self.id) if self.id else None
    if hit and hit[0] > now:
        folders = hit[1]
    else:
        found = FolderCollection(account=self.account, folders=[self]).find_folders(depth="Shallow")
        folders = [f for f in found if not isinstance(f, Exception)]
        if self.id:
            if len(_children_cache) > 1000:
                _children_cache.clear()
            _children_cache[self.id] = (now + _CHILDREN_TTL, folders)
    return FolderCollection(account=self.account, folders=folders)


def find_folder_by_id(parent, target_id):
    """Drop-in for upstream ``find_folder_by_id``: one direct GetFolder by id.

    ``parent`` is kept for signature compatibility — every upstream caller passes
    ``account.root`` ("anywhere in the mailbox"), which a by-id GetFolder already
    is. Returns None if the id is unknown or unreachable (e.g. a non-IPM folder);
    callers turn that into their own "not found" error.
    """
    account = parent.account
    try:
        for f in FolderCollection(
            account=account, folders=[Folder(root=account.root, id=target_id)]
        ).resolve():
            if not isinstance(f, Exception):
                return f
            log.warning("GetFolder by id failed: %s", f)
    except Exception as e:
        log.warning("GetFolder by id failed: %s", e)
    return None


def get_standard_folder_map(account):
    """Upstream map, but "root" is msg_folder_root (IPM) — the system root is non-IPM."""
    folder_map = _orig_get_standard_folder_map(account)
    folder_map["root"] = account.msg_folder_root
    return folder_map


def find_message_for_account(account, message_id):
    """Drop-in for upstream ``find_message_for_account``: one GetItem by id."""
    items = list(account.fetch(ids=[(message_id, None)]))
    item = items[0] if items else None
    if item is None or isinstance(item, Exception):
        detail = f" ({type(item).__name__}: {item})" if item is not None else ""
        raise ToolExecutionError(f"Message not found: {message_id}{detail}")
    return item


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

    # Try 2: explicit Exchange folder ID — direct GetFolder.
    if is_exchange_folder_id(folder_identifier):
        found = find_folder_by_id(account.root, folder_identifier)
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
        f"(e.g. 'Inbox/Sub'), or find_folder to look it up."
    )


def _rebind(old, new):
    """Point every attribute in this package that is ``old`` at ``new``."""
    pkg = __name__.rpartition(".")[0] + "."
    this = sys.modules[__name__]
    for name, mod in list(sys.modules.items()):
        if mod is None or mod is this or not name.startswith(pkg):
            continue
        for attr, val in list(vars(mod).items()):
            if val is old:
                setattr(mod, attr, new)


def apply():
    """Install the fixes above (see module docstring)."""
    BaseFolder.children = property(_shallow_children)
    _rebind(_orig_find_folder_by_id, find_folder_by_id)
    _rebind(_orig_get_standard_folder_map, get_standard_folder_map)
    _rebind(_orig_find_message_for_account, find_message_for_account)

    _email_tools.resolve_folder_for_account = resolve_folder_for_account
    try:
        from .tools import rule_tools as _rule_tools
        _rule_tools.resolve_folder_for_account = resolve_folder_for_account
    except Exception:
        pass
    # folder_tools lazily does `from ..utils import resolve_folder_for_account`.
    _utils.resolve_folder_for_account = resolve_folder_for_account
