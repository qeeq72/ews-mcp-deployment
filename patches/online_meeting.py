"""Graph-backed Microsoft Teams online-meeting tool (deployment patch).

Bind-mounted into the upstream image at ``/app/src/online_meeting.py`` and wired
into ``src/main.py``'s ``register_tools()`` by the thin main.py patch. It lives
in its own file so the main.py patch stays a small import-and-register block.

Why it exists: EWS — and thus the upstream ``create_appointment`` — cannot mint
a Microsoft Teams join link; only Microsoft Graph can. This tool creates the
event via Graph (``isOnlineMeeting=true``) so Graph generates a real Teams
meeting and returns its ``joinUrl``. It reuses the SAME app-only credentials
already configured for EWS (``EWS_CLIENT_ID`` / ``EWS_CLIENT_SECRET`` /
``EWS_TENANT_ID``), just requesting a Graph token instead of an EWS one — no new
creds.

Beyond the EWS Calendars grant, the Azure app must also have the Graph
application permission ``OnlineMeetings.ReadWrite.All`` AND an application access
policy covering the target mailbox. Without those, Graph silently creates a
plain (link-less) event; this tool detects that, rolls the event back, and
returns an explicit error rather than a false success.

Stdlib only (urllib/json) — no new dependencies. The relative imports resolve
because this module is mounted inside the image's ``src`` package.
"""

import os
import json
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from typing import Any, Dict

from .tools.base import BaseTool
from .exceptions import ToolExecutionError
from .utils import format_success_response, parse_datetime_tz_aware, ews_id_to_str

GRAPH = "https://graph.microsoft.com/v1.0"
LOGIN = "https://login.microsoftonline.com"


def graph_datetime(value: str) -> Dict[str, str]:
    """Normalise an ISO-8601 string to Graph's {dateTime, timeZone} in UTC.

    Offset-aware inputs are converted to UTC; naive inputs are assumed UTC
    (consistent with this deployment's UTC convention — returned times carry
    +00:00 everywhere else).
    """
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return {"dateTime": parsed.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"}


class CreateOnlineMeetingTool(BaseTool):
    """Create a calendar event with a real Microsoft Teams meeting link (Graph)."""

    def get_schema(self) -> Dict[str, Any]:
        return {
            "name": "create_online_meeting",
            "description": (
                "Create a calendar appointment that IS a Microsoft Teams online "
                "meeting, returning a real Teams join link. Use this instead of "
                "create_appointment whenever the meeting needs a Teams link. "
                "Backed by Microsoft Graph (not EWS); times are handled as UTC."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Meeting subject"},
                    "start_time": {"type": "string", "description": "Start time (ISO 8601, e.g. 2026-06-15T10:00:00+00:00)"},
                    "end_time": {"type": "string", "description": "End time (ISO 8601)"},
                    "body": {"type": "string", "description": "Meeting body/agenda (optional). Graph appends the Teams join block to it."},
                    "location": {"type": "string", "description": "Physical location (optional; the Teams link is added regardless)"},
                    "attendees": {"type": "array", "items": {"type": "string"}, "description": "Attendee email addresses (optional). NOTE: Graph emails invites on creation."},
                    "target_mailbox": {"type": "string", "description": "Mailbox to create the meeting in (defaults to the configured EWS_EMAIL). The app's access policy must cover it."},
                    "allow_transcription": {"type": "boolean", "description": "Optional. true/false sets Graph onlineMeeting.allowTranscription (whether transcription may be used in this meeting). Omit to leave Graph/Teams defaults. Does NOT auto-start transcription; use record_automatically for that."},
                    "record_automatically": {"type": "boolean", "description": "Turns on the meeting's 'Record and transcribe automatically' option (Graph onlineMeeting.recordAutomatically): recording AND transcription start when the meeting begins. Forces allowTranscription=true. Defaults to TRUE in this deployment (every meeting created here should record); pass false to opt out of recording for a single meeting. WARNING: it also records video (saved to the organizer's OneDrive, expires per the tenant retention policy, 120 days by default). If the organizer's Teams meeting policy does not allow auto recording, the setting may be rejected or silently ignored; the response's transcription field reports what was applied."},
                },
                "required": ["subject", "start_time", "end_time"],
            },
        }

    def _token(self) -> str:
        tenant = os.getenv("EWS_TENANT_ID")
        cid = os.getenv("EWS_CLIENT_ID")
        secret = os.getenv("EWS_CLIENT_SECRET")
        if not (tenant and cid and secret):
            raise ToolExecutionError(
                "Graph auth not configured: EWS_TENANT_ID/EWS_CLIENT_ID/EWS_CLIENT_SECRET must be set"
            )
        data = urllib.parse.urlencode({
            "client_id": cid,
            "client_secret": secret,
            "scope": "https://graph.microsoft.com/.default",
            "grant_type": "client_credentials",
        }).encode()
        req = urllib.request.Request(f"{LOGIN}/{tenant}/oauth2/v2.0/token", data=data)
        try:
            resp = urllib.request.urlopen(req, timeout=30)
            return json.loads(resp.read())["access_token"]
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                err = json.loads(body).get("error_description", body)[:200]
            except Exception:
                err = body[:200]
            raise ToolExecutionError(f"Graph token request failed ({e.code}): {err}")

    def _graph(self, method: str, path: str, token: str, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Authorization": f"Bearer {token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{GRAPH}{path}", data=body, headers=headers, method=method)
        resp = urllib.request.urlopen(req, timeout=45)
        raw = resp.read()
        return json.loads(raw) if raw else {}

    async def execute(self, **kwargs) -> Dict[str, Any]:
        for field in ("subject", "start_time", "end_time"):
            if not kwargs.get(field):
                raise ToolExecutionError(f"'{field}' is required")
        try:
            start = graph_datetime(kwargs["start_time"])
            end = graph_datetime(kwargs["end_time"])
        except ValueError as e:
            raise ToolExecutionError(f"Invalid ISO-8601 datetime: {e}")

        mailbox = kwargs.get("target_mailbox") or self.ews_client.config.ews_email
        event = {
            "subject": kwargs["subject"],
            "start": start,
            "end": end,
            "isOnlineMeeting": True,
            "onlineMeetingProvider": "teamsForBusiness",
        }
        if kwargs.get("body"):
            event["body"] = {"contentType": "HTML", "content": kwargs["body"]}
        if kwargs.get("location"):
            event["location"] = {"displayName": kwargs["location"]}
        if kwargs.get("attendees"):
            event["attendees"] = [
                {"emailAddress": {"address": a}, "type": "required"}
                for a in kwargs["attendees"]
            ]

        token = self._token()
        users = f"/users/{urllib.parse.quote(mailbox)}"
        try:
            created = self._graph("POST", f"{users}/events", token, event)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            raise ToolExecutionError(f"Graph event create failed ({e.code}): {body}")
        except urllib.error.URLError as e:
            raise ToolExecutionError(f"Graph unreachable: {e}")

        online = created.get("onlineMeeting") or {}
        join_url = online.get("joinUrl")
        if not (created.get("isOnlineMeeting") and join_url):
            # Graph silently created a link-less event → missing
            # OnlineMeetings.ReadWrite.All and/or the application access policy.
            # Roll the event back so we don't leave a broken meeting behind,
            # then fail loudly instead of returning a false success.
            eid = created.get("id")
            rolled_back = False
            if eid:
                try:
                    self._graph("DELETE", f"{users}/events/{urllib.parse.quote(eid)}", token)
                    rolled_back = True
                except Exception:
                    pass
            raise ToolExecutionError(
                "Event was created but Graph did not generate a Teams link. The "
                "Azure app is missing the Graph application permission "
                "'OnlineMeetings.ReadWrite.All' and/or an application access policy "
                "for this mailbox. "
                + ("The link-less event was rolled back."
                   if rolled_back
                   else f"Could not roll back the event (id={eid}); remove it manually.")
            )

        self.logger.info(f"Created Teams online meeting: {kwargs['subject']}")

        # Optional: set Graph onlineMeeting transcription/auto-record fields.
        # The event above created the underlying online meeting object; find it
        # by joinWebUrl and PATCH it. Failure here does NOT roll back the
        # meeting — the status is reported in the response instead.
        om_fields: Dict[str, bool] = {}
        if kwargs.get("allow_transcription") is not None:
            om_fields["allowTranscription"] = bool(kwargs["allow_transcription"])
        # record_automatically defaults to TRUE: this deployment's policy is that
        # every meeting created here records and transcribes automatically.
        # Pass false explicitly to opt out for a single meeting.
        rec_auto = kwargs.get("record_automatically")
        if rec_auto is None:
            rec_auto = True
        om_fields["recordAutomatically"] = bool(rec_auto)
        if om_fields["recordAutomatically"]:
            # The Teams option is "Record and transcribe automatically":
            # it does not apply when transcription is not allowed, so a
            # true here forces allowTranscription=true as well.
            om_fields["allowTranscription"] = True
        transcription_status = None
        if om_fields:
            try:
                # Graph docs require the Entra object ID as userId for
                # /onlineMeetings; fall back to the mailbox address when it
                # can't be resolved (e.g. the app lacks User.Read.All).
                om_users = f"/users/{urllib.parse.quote(self._user_object_id(mailbox, token) or mailbox)}"
                # Graph wants the join URL itself URL-encoded inside the filter
                # literal, then the whole query string encoded again.
                safe_url = urllib.parse.quote(join_url, safe="").replace("'", "''")
                flt = urllib.parse.quote(f"JoinWebUrl eq '{safe_url}'")
                found = self._graph("GET", f"{om_users}/onlineMeetings?$filter={flt}", token)
                items = found.get("value") or []
                if not items:
                    raise ToolExecutionError("online meeting object not found by joinWebUrl")
                om_id = urllib.parse.quote(items[0]["id"])
                updated = self._graph("PATCH", f"{om_users}/onlineMeetings/{om_id}",
                                      token, om_fields)
                applied = ", ".join(f"{k}={str(v).lower()}" for k, v in om_fields.items())
                if not updated:
                    transcription_status = f"{applied} applied (empty PATCH response, not verified)"
                else:
                    # A 200 PATCH echoes the updated object back. The service
                    # may ignore recordAutomatically when the organizer's
                    # meeting policy has auto recording disabled, so compare
                    # what was sent against what came back.
                    ignored = [f"{k} (read back {updated.get(k)!r})"
                               for k, v in om_fields.items() if updated.get(k) != v]
                    transcription_status = (f"{applied} applied" if not ignored else
                                            f"{applied} applied; NOT HONORED: {', '.join(ignored)}")
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                transcription_status = f"not applied: Graph {e.code}: {detail}"
                self.logger.warning(f"create_online_meeting: transcription setting failed: {transcription_status}")
            except Exception as e:
                transcription_status = f"not applied: {e}"
                self.logger.warning(f"create_online_meeting: transcription setting failed: {e}")

        # Graph returns a Graph-format event id, which the EWS-based
        # delete_appointment / update_appointment / respond_to_meeting tools
        # reject ("ErrorInvalidIdMalformed"). Resolve the matching EWS item id
        # via the same EWS account the other tools use, so item_id is usable by
        # them — exactly like create_appointment. (translateExchangeIds is denied
        # to app-only, so we look the event up by subject within its time slot.)
        ews_item_id = self._resolve_ews_id(mailbox, kwargs)

        return format_success_response(
            "Teams online meeting created successfully",
            item_id=ews_item_id or created.get("id"),
            id_format="ews" if ews_item_id else "graph",
            graph_event_id=created.get("id"),
            subject=created.get("subject"),
            start_time=kwargs["start_time"],
            end_time=kwargs["end_time"],
            join_url=join_url,
            transcription=transcription_status,
            web_link=created.get("webLink"),
            mailbox=mailbox,
        )

    def _user_object_id(self, mailbox, token):
        """Entra object ID of the user owning ``mailbox`` (primary mail or UPN).

        Needs Graph ``User.Read.All`` (application). Returns None on any failure
        so the caller can fall back to the mailbox address.
        """
        try:
            addr = mailbox.replace("'", "''")
            flt = urllib.parse.quote(f"mail eq '{addr}' or userPrincipalName eq '{addr}'")
            matches = self._graph("GET", f"/users?$filter={flt}&$select=id", token).get("value") or []
            return matches[0]["id"] if matches else None
        except Exception as e:
            self.logger.warning(f"create_online_meeting: object ID lookup failed, using mailbox address: {e}")
            return None

    def _resolve_ews_id(self, mailbox, kwargs):
        """Find the just-created event in EWS and return its EWS item id.

        Graph and EWS hit the same Exchange Online store, so the event is
        immediately visible to EWS. Matches by subject within the event's own
        start/end window (the same ``calendar.view`` get_calendar uses). Returns
        None on any failure — the caller falls back to the Graph id.
        """
        try:
            account = self.ews_client.get_account(kwargs.get("target_mailbox"))
            start = parse_datetime_tz_aware(kwargs["start_time"])
            end = parse_datetime_tz_aware(kwargs["end_time"])
            subject = kwargs["subject"]
            match = None
            for item in account.calendar.view(start=start, end=end).only("id", "subject", "start"):
                if (getattr(item, "subject", "") or "") == subject:
                    match = item  # last match wins → the most recently created
            return ews_id_to_str(match.id) if match is not None else None
        except Exception as e:  # never let id-resolution break a successful create
            self.logger.warning(f"create_online_meeting: EWS id resolution failed: {e}")
            return None
