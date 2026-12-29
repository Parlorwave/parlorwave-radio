"""The ONE calendar ParlorWave may change: the announcements calendar.

Every other calendar -- a family calendar, a work calendar, anything a person
keeps for themselves -- is read only, here and everywhere: a write to any
entity but the designated one is refused by its entity id before anything is
asked of Home Assistant, and again at every write (never remembered from an
earlier answer).

WHICH calendar (Owner 2026-12-07): the entry's `announcement_calendar`
option, set in ParlorWave's Settings beside the calendar selection.

  * "" (automatic, the default): among the selected calendars, the one whose
    entity id is `calendar.parlorwave_announcements` or whose name is
    "ParlorWave Announcements" -- the name the announcement plan tells a
    person to give a Local Calendar made for this. Exactly one, or none: two
    that both qualify are both read only (never a guess).
  * an entity id: that calendar, chosen by the owner -- an existing calendar
    is used as it is, never renamed or recreated. Only while it is also
    selected (read) for the station: a designated calendar nobody reads is
    no calendar to write.
  * "none": every calendar is read only.

What it allows is the calendar's own word (CalendarEntityFeature: create 1,
delete 2, update 4; Local Calendar has all three). A calendar that does not
allow it is said to, on the card's row and in the reply; nothing is faked.

A change is made the way Home Assistant's own calendar panel makes it: the
event is found on the calendar entity by its start and its words (the
backend's occurrence identity: the calendar and the start), then that ONE
occurrence -- its uid and, for a recurring event, its recurrence id -- is
deleted or rewritten (or, with scope "series", that occurrence and every
later one: THISANDFUTURE), and read back. A NEW announcement (op create) is
added with its own start, end and, when it repeats, its RRULE, and read back
the same way. Never raises.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

DEDICATED_OBJECT_ID = "parlorwave_announcements"
DEDICATED_NAME = "parlorwave announcements"
AUTO = ""
NONE = "none"
#: homeassistant.components.calendar.CalendarEntityFeature
FEATURE_CREATE = 1
FEATURE_DELETE = 2
FEATURE_UPDATE = 4
THIS_AND_FUTURE = "THISANDFUTURE"
#: an announcement's event length when it is made here
EVENT_MINUTES = 5
#: Mirror of backend announce_copy._PARSE_RE: the words after the prefix.
_PARSE = re.compile(r"^\s*announce(?:\s+(?:exact|now)\b)?(?P<rest>.*)$", re.I | re.S)
_RRULE = re.compile(r"^FREQ=(?:DAILY|WEEKLY)(?:;BYDAY=(?:MO|TU|WE|TH|FR|SA|SU)"
                    r"(?:,(?:MO|TU|WE|TH|FR|SA|SU)){0,6})?$")


def _norm(text: Any) -> str:
    return " ".join(str(text or "").lower().replace("_", " ").split())


def _name(hass, eid: str) -> str | None:
    st = hass.states.get(eid)
    return (getattr(st, "attributes", None) or {}).get("friendly_name") if st else None


def is_standard(hass, eid: str) -> bool:
    """The calendar the automatic choice recognises."""
    return (isinstance(eid, str) and eid.startswith("calendar.")
            and (eid.split(".", 1)[1] == DEDICATED_OBJECT_ID
                 or _norm(_name(hass, eid)) == DEDICATED_NAME))


def dedicated(hass, selected, designated: Any = AUTO) -> str | None:
    """The one selected calendar ParlorWave may write announcements to, or
    None (every calendar read only)."""
    chosen = [e for e in (selected or ()) if isinstance(e, str) and e.startswith("calendar.")]
    want = str(designated or "").strip()
    if want == NONE:
        return None
    if want:
        return want if want in chosen else None
    hits = [eid for eid in chosen if is_standard(hass, eid)]
    return hits[0] if len(hits) == 1 else None


def designation_state(hass, selected, designated: Any) -> dict[str, Any]:
    """For the Settings screen: what is chosen and what is in force.
    {mode: auto|none|chosen, chosen, active, problem}."""
    want = str(designated or "").strip()
    active = dedicated(hass, selected, want)
    if want == NONE:
        return {"mode": "none", "chosen": None, "active": None, "problem": None}
    if want:
        problem = None
        if want not in (selected or ()):
            problem = "not_selected"
        elif hass.states.get(want) is None:
            problem = "missing"
        elif not allows(hass, want).get("create"):
            problem = "no_create"
        return {"mode": "chosen", "chosen": want, "active": active, "problem": problem}
    std = [e for e in (selected or ()) if is_standard(hass, e)]
    return {"mode": "auto", "chosen": None, "active": active,
            "problem": "several_standard" if len(std) > 1 else None}


def allows(hass, entity_id: str) -> dict[str, bool]:
    """What the calendar itself allows: {"create", "delete", "update"}."""
    st = hass.states.get(entity_id)
    try:
        bits = int(((getattr(st, "attributes", None) or {}).get("supported_features")) or 0)
    except (TypeError, ValueError):
        bits = 0
    return {"create": bool(bits & FEATURE_CREATE), "delete": bool(bits & FEATURE_DELETE),
            "update": bool(bits & FEATURE_UPDATE)}


def report(hass, selected, sources: dict[str, str],
           designated: Any = AUTO) -> dict[str, Any] | None:
    """The observation's `writable`: the designated calendar, if it is
    selected and readable, and what it allows. None: every calendar is
    read only."""
    eid = dedicated(hass, selected, designated)
    if eid is None or sources.get(eid) != "healthy":
        return None
    return {"entity_id": eid, **allows(hass, eid)}


def _entity(hass, entity_id: str):
    component = hass.data.get("calendar")
    get = getattr(component, "get_entity", None)
    try:
        return get(entity_id) if callable(get) else None
    except Exception:  # noqa: BLE001
        return None


async def recurring_starts(hass, entity_id: str, start: datetime, end: datetime) -> set[float]:
    """The starts (POSIX instants) of the repeating events' occurrences on the
    calendar in [start, end]: the backend asks "just this one, or every
    one?" only about those. Best effort: an empty set on any failure."""
    entity = _entity(hass, entity_id)
    if entity is None:
        return set()
    try:
        events = await entity.async_get_events(hass, start, end)
    except Exception:  # noqa: BLE001
        return set()
    out: set[float] = set()
    for ev in events or ():
        t = getattr(ev, "start", None)
        if (getattr(ev, "rrule", None) or getattr(ev, "recurrence_id", None)) \
                and isinstance(t, datetime) and t.tzinfo is not None:
            out.add(t.timestamp())
    return out


def _payload(summary: Any) -> str | None:
    m = _PARSE.match(summary or "") if isinstance(summary, str) else None
    return " ".join((m.group("rest") or "").split()) if m else None


def _refuse(reason: str, message: str) -> dict[str, Any]:
    return {"ok": False, "reason": reason, "message": message}


def _when(raw: Any) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo is not None else None


async def _matches(entity, hass, start: datetime, payload: str) -> list:
    events = await entity.async_get_events(hass, start - timedelta(minutes=1),
                                           start + timedelta(minutes=1))
    return [ev for ev in events or ()
            if isinstance(getattr(ev, "start", None), datetime)
            and ev.start.tzinfo is not None and ev.start == start
            and _payload(getattr(ev, "summary", None)) == payload]


async def perform(hass, selected, plan: dict[str, Any], designated: Any = AUTO) -> dict[str, Any]:
    """Make the change `plan` names (the backend's calendar_write):
    {op: create | delete | update | move, entity_id, start, payload,
    summary, scope: one | series, new_start, rrule}. Returns {ok, reason,
    message}; a refusal has changed nothing."""
    try:
        return await _perform(hass, selected, plan if isinstance(plan, dict) else {}, designated)
    except Exception:  # noqa: BLE001 -- a calendar that fails changes nothing we say it did
        _LOGGER.warning("announcement calendar change failed", exc_info=True)
        return _refuse("calendar_write_failed", "The announcements calendar didn't take that "
                       "change, so nothing changed.")


async def _perform(hass, selected, plan, designated):
    op, eid = plan.get("op"), plan.get("entity_id")
    if op not in ("create", "delete", "update", "move") or not isinstance(eid, str):
        return _refuse("calendar_write_invalid", "That change isn't one I can make, so nothing "
                       "changed.")
    if dedicated(hass, selected, designated) != eid:
        # every calendar but the designated one is read only, by entity
        return _refuse("calendar_read_only", "That calendar is one ParlorWave only reads, so "
                       "nothing changed. Change it in the calendar itself.")
    need = {"create": "create", "delete": "delete"}.get(op, "update")
    if not allows(hass, eid).get(need):
        return _refuse("calendar_not_writable", "The announcements calendar doesn't let "
                       "ParlorWave change its events, so nothing changed.")
    entity = _entity(hass, eid)
    if entity is None:
        return _refuse("calendar_unavailable", "I can't reach the announcements calendar right "
                       "now, so nothing changed.")
    start = _when(plan.get("start"))
    if op == "create":
        return await _create(hass, entity, eid, plan, start)
    payload = plan.get("payload")
    if start is None or not isinstance(payload, str):
        return _refuse("event_not_found", "I couldn't find that event in the announcements "
                       "calendar, so nothing changed.")
    hits = await _matches(entity, hass, start, payload)
    if len(hits) != 1 or not getattr(hits[0], "uid", None):
        return _refuse("event_not_found" if not hits else "event_ambiguous",
                       "I couldn't find that one event in the announcements calendar, so "
                       "nothing changed.")
    ev = hits[0]
    rid = getattr(ev, "recurrence_id", None)
    series = plan.get("scope") == "series" and bool(rid or getattr(ev, "rrule", None))
    rng = THIS_AND_FUTURE if series else None
    if op == "delete":
        await entity.async_delete_event(ev.uid, recurrence_id=rid, recurrence_range=rng)
        ok = not await _matches(entity, hass, start, payload)
    else:
        summary = plan.get("summary") if op == "update" else getattr(ev, "summary", None)
        new = _payload(summary)
        if not isinstance(summary, str) or not new:
            return _refuse("calendar_write_invalid", "Those words can't go in the calendar, so "
                           "nothing changed.")
        dtstart, dtend = ev.start, ev.end
        if op == "move":
            dtstart = _when(plan.get("new_start"))
            if dtstart is None:
                return _refuse("calendar_write_invalid", "That time can't go in the calendar, "
                               "so nothing changed.")
            length = (ev.end - ev.start) if isinstance(ev.end, datetime) else None
            dtend = dtstart + (length if length and length.total_seconds() > 0
                               else timedelta(minutes=EVENT_MINUTES))
        data: dict[str, Any] = {"summary": summary, "dtstart": dtstart, "dtend": dtend}
        for key in ("description", "location"):
            if getattr(ev, key, None):
                data[key] = getattr(ev, key)
        if series and getattr(ev, "rrule", None):
            data["rrule"] = ev.rrule
        await entity.async_update_event(ev.uid, data, recurrence_id=rid, recurrence_range=rng)
        ok = len(await _matches(entity, hass, dtstart, new)) == 1
    if not ok:
        return _refuse("calendar_write_unconfirmed", "The announcements calendar didn't show "
                       "that change afterwards, so I can't say it happened.")
    _LOGGER.info("announcement %s on %s at %s%s",
                 {"delete": "removed", "update": "reworded", "move": "moved"}[op], eid,
                 start.isoformat(), " and later" if series else "")
    return {"ok": True, "reason": None, "message": ""}


async def _create(hass, entity, eid, plan, start):
    summary = plan.get("summary")
    payload = _payload(summary)
    rrule = plan.get("rrule")
    if start is None or not isinstance(summary, str) or not payload:
        return _refuse("calendar_write_invalid", "That announcement can't go in the calendar, so "
                       "nothing was scheduled.")
    if rrule is not None and (not isinstance(rrule, str) or not _RRULE.match(rrule)):
        return _refuse("calendar_write_invalid", "That repeat can't go in the calendar, so "
                       "nothing was scheduled.")
    if await _matches(entity, hass, start, payload):
        # already there (a resend): one event, never two
        return {"ok": True, "reason": "already_scheduled", "message": ""}
    data: dict[str, Any] = {"summary": summary, "dtstart": start,
                            "dtend": start + timedelta(minutes=EVENT_MINUTES)}
    if rrule:
        data["rrule"] = rrule
    await entity.async_create_event(**data)
    if len(await _matches(entity, hass, start, payload)) != 1:
        return _refuse("calendar_write_unconfirmed", "The announcements calendar didn't show the "
                       "new announcement afterwards, so I can't say it's scheduled.")
    _LOGGER.info("announcement added on %s at %s%s", eid, start.isoformat(),
                 " (repeats)" if rrule else "")
    return {"ok": True, "reason": None, "message": ""}
