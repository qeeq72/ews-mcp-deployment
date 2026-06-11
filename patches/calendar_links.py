"""get_calendar override that surfaces the Teams join link (deployment patch).

Bind-mounted into the upstream image at ``/app/src/calendar_links.py`` and wired
into ``src/main.py``'s ``register_tools()`` by the thin main.py patch, where it
*replaces* the upstream ``get_calendar`` tool (same name → overwrites the entry).

Why it exists: the upstream ``GetCalendarTool`` fetches only
``id/subject/start/end/location/organizer/is_all_day/required_attendees`` and
EWS exposes no first-class "join URL" field, so a listed event never carries its
Teams link — the agent literally has nothing to read. This subclass additionally
fetches the event ``body`` and extracts the Teams join URL from it, adding two
fields per event:

  - ``is_online_meeting`` (bool)
  - ``join_url`` (str | null) — the ``https://teams.microsoft.com/...`` link

It works for ANY Teams meeting (created by this server's create_online_meeting,
by Outlook, by anyone) because the link always lives in the event body. EWS
``item_id`` is preserved, so update_appointment / delete_appointment / respond
still work on the returned events.

Stdlib + exchangelib only; reuses the same ``..utils`` helpers as the upstream
tool. The relative imports resolve because this module is mounted inside the
image's ``src`` package.
"""

import re
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from .tools.calendar_tools import GetCalendarTool as _UpstreamGetCalendarTool
from .exceptions import ToolExecutionError
from .utils import (
    format_success_response,
    safe_get,
    parse_datetime_tz_aware,
    make_tz_aware,
    ews_id_to_str,
)

# Prefer the canonical meetup-join link; fall back to the newer /meet/ shortlink,
# then any teams.microsoft.com URL. All three are valid join links.
_JOIN_PATTERNS = (
    re.compile(r"https://teams\.microsoft\.com/l/meetup-join/\S+"),
    re.compile(r"https://teams\.microsoft\.com/meet/\S+"),
    re.compile(r"https://teams\.microsoft\.com/\S+"),
)


def extract_join_url(body: Any) -> Optional[str]:
    """Pull the Teams join URL out of an event body (HTML or plain). None if absent."""
    if not body:
        return None
    text = str(body)
    for pattern in _JOIN_PATTERNS:
        m = pattern.search(text)
        if m:
            # Cut at the first quote/space/angle-bracket that ends the URL in HTML,
            # and decode entity-encoded ampersands from the href.
            url = re.split(r"[\"'<>\s]", m.group(0))[0]
            return url.replace("&amp;", "&")
    return None


class GetCalendarWithLinksTool(_UpstreamGetCalendarTool):
    """get_calendar + Teams join link. Inherits the upstream schema (same name/params)."""

    async def execute(self, **kwargs) -> Dict[str, Any]:
        try:
            target_mailbox = kwargs.get("target_mailbox")
            account = self.get_account(target_mailbox)
            mailbox = self.get_mailbox_info(target_mailbox)

            start_date = kwargs.get("start_date")
            if start_date:
                start_date = parse_datetime_tz_aware(start_date)
            else:
                start_date = make_tz_aware(datetime.now())

            end_date_raw = kwargs.get("end_date")
            if end_date_raw:
                end_date = parse_datetime_tz_aware(end_date_raw)
                if end_date is not None and isinstance(end_date_raw, str) and "T" not in end_date_raw:
                    end_date = end_date + timedelta(days=1)
            else:
                days_ahead = kwargs.get("days_ahead", 7)
                days_ahead = min(max(1, days_ahead), 90)
                end_date = start_date + timedelta(days=days_ahead)

            max_results = kwargs.get("max_results", 50)

            # Same query as upstream, plus 'body' so we can extract the join link.
            items = account.calendar.view(start=start_date, end=end_date).only(
                "id", "subject", "start", "end", "location",
                "organizer", "is_all_day", "required_attendees", "body",
            ).order_by("start")

            events = []
            for item in items[:max_results]:
                organizer = safe_get(item, "organizer", None)
                organizer_email = ""
                if organizer and hasattr(organizer, "email_address"):
                    organizer_email = organizer.email_address or ""

                required_attendees = safe_get(item, "required_attendees", []) or []
                attendee_emails = [
                    att.mailbox.email_address
                    for att in required_attendees
                    if att and hasattr(att, "mailbox") and att.mailbox
                    and hasattr(att.mailbox, "email_address") and att.mailbox.email_address
                ]

                join_url = extract_join_url(safe_get(item, "body", None))

                events.append({
                    "item_id": ews_id_to_str(safe_get(item, "id", None)) or "unknown",
                    "subject": safe_get(item, "subject", "") or "",
                    "start": safe_get(item, "start", datetime.now()).isoformat(),
                    "end": safe_get(item, "end", datetime.now()).isoformat(),
                    "location": safe_get(item, "location", "") or "",
                    "organizer": organizer_email,
                    "is_all_day": safe_get(item, "is_all_day", False),
                    "attendees": attendee_emails,
                    "is_online_meeting": bool(join_url),
                    "join_url": join_url,
                })

            self.logger.info(f"Retrieved {len(events)} calendar events (with join links)")
            return format_success_response(
                f"Retrieved {len(events)} events",
                events=events,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                mailbox=mailbox,
            )

        except Exception as e:
            self.logger.error(f"Failed to get calendar: {e}")
            raise ToolExecutionError(f"Failed to get calendar: {e}")
