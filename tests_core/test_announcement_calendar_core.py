"""calendar_write against REAL Home Assistant Local Calendars (slice 3b).

Two Local Calendars: "ParlorWave Announcements" (the dedicated one) and
"Chore board" (a personal one). The owner may designate another selected calendar
instead (Owner 12-07); a new announcement is created there, moved, and a
repeating one changed from one occurrence on. The occurrence identity the backend holds is the
start string calendar.get_events returns -- the publisher's own read -- so
these tests take it from there, then:

  * delete ONE occurrence of a recurring announcement (the others stay);
  * rewrite a one-time announcement's summary (its description stays);
  * refuse the personal calendar by entity, leaving it untouched.

Every calendar and event here is invented."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.parlorwave_radio import calendar_write as CW

DED = "calendar.parlorwave_announcements"
FAMILY = "calendar.chore_board"


async def _calendar(hass, name):
    entry = MockConfigEntry(domain="local_calendar", data={"calendar_name": name})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _events(hass, eid, start, days=4):
    resp = await hass.services.async_call(
        "calendar", "get_events",
        {"start_date_time": start - timedelta(hours=1),
         "end_date_time": start + timedelta(days=days)},
        target={"entity_id": eid}, blocking=True, return_response=True)
    return resp[eid]["events"]


@pytest.fixture
async def calendars(hass, hass_ws_client):
    Path(hass.config.path(".storage")).mkdir(exist_ok=True)   # where Local Calendar keeps its file
    await _calendar(hass, "ParlorWave Announcements")
    await _calendar(hass, "Chore board")
    start = (dt_util.now() + timedelta(days=1)).replace(hour=18, minute=30, second=0, microsecond=0)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({
        "type": "calendar/event/create", "entity_id": DED,
        "event": {"summary": "ANNOUNCE Shoes off at the door", "dtstart": start.isoformat(),
                  "dtend": (start + timedelta(minutes=5)).isoformat(),
                  "rrule": "FREQ=DAILY;COUNT=3"}})
    assert (await client.receive_json())["success"]
    later = start + timedelta(hours=1)
    await hass.services.async_call(
        "calendar", "create_event",
        {"summary": "ANNOUNCE EXACT Dinner is ready", "description": "voice: Evening Reader",
         "start_date_time": later, "end_date_time": later + timedelta(minutes=5)},
        target={"entity_id": DED}, blocking=True)
    await hass.services.async_call(
        "calendar", "create_event",
        {"summary": "ANNOUNCE Bake sale", "start_date_time": later,
         "end_date_time": later + timedelta(minutes=5)},
        target={"entity_id": FAMILY}, blocking=True)
    return start


def _plan(op, start_str, payload, summary=None, entity=DED):
    return {"op": op, "entity_id": entity, "start": start_str, "payload": payload,
            "summary": summary}


async def test_the_dedicated_local_calendar_is_found_and_allows_both(hass, calendars):
    assert CW.dedicated(hass, [DED, FAMILY]) == DED
    assert CW.allows(hass, DED) == {"create": True, "delete": True, "update": True}


async def test_one_occurrence_of_a_recurring_announcement_is_removed(hass, calendars):
    shoes = [e for e in await _events(hass, DED, calendars) if "Shoes" in e["summary"]]
    assert len(shoes) == 3
    got = await CW.perform(hass, [DED, FAMILY], _plan("delete", shoes[1]["start"],
                                                       "Shoes off at the door"))
    assert got["ok"], got
    left = [e["start"] for e in await _events(hass, DED, calendars) if "Shoes" in e["summary"]]
    assert left == [shoes[0]["start"], shoes[2]["start"]]


async def test_a_summary_is_rewritten_and_the_description_kept(hass, calendars):
    dinner, = [e for e in await _events(hass, DED, calendars) if "Dinner" in e["summary"]]
    got = await CW.perform(hass, [DED, FAMILY], _plan(
        "update", dinner["start"], "Dinner is ready", "ANNOUNCE EXACT Dinner is at seven"))
    assert got["ok"], got
    after, = [e for e in await _events(hass, DED, calendars) if "Dinner" in e["summary"]]
    assert after["summary"] == "ANNOUNCE EXACT Dinner is at seven"
    assert after["description"] == "voice: Evening Reader"
    assert (after["start"], after["end"]) == (dinner["start"], dinner["end"])


async def test_a_personal_calendar_is_refused_and_untouched(hass, calendars):
    bake, = await _events(hass, FAMILY, calendars)
    got = await CW.perform(hass, [DED, FAMILY], _plan("delete", bake["start"], "Bake sale",
                                                       entity=FAMILY))
    assert got["reason"] == "calendar_read_only"
    assert len(await _events(hass, FAMILY, calendars)) == 1


async def test_the_owner_chooses_the_calendar_and_only_a_selected_one(hass, calendars):
    assert CW.dedicated(hass, [DED, FAMILY], FAMILY) == FAMILY
    assert CW.dedicated(hass, [DED], FAMILY) is None              # not read: never written
    assert CW.dedicated(hass, [DED, FAMILY], "none") is None
    bake, = await _events(hass, FAMILY, calendars)
    shoes = [e for e in await _events(hass, DED, calendars) if "Shoes" in e["summary"]]
    refused = await CW.perform(hass, [DED, FAMILY], _plan("delete", shoes[0]["start"],
                                                           "Shoes off at the door"), FAMILY)
    assert refused["reason"] == "calendar_read_only"              # the automatic one, now read only
    got = await CW.perform(hass, [DED, FAMILY], _plan("delete", bake["start"], "Bake sale",
                                                       entity=FAMILY), FAMILY)
    assert got["ok"], got
    assert await _events(hass, FAMILY, calendars) == []


async def test_a_new_announcement_is_added_once_with_its_repeat(hass, calendars):
    start = (calendars + timedelta(days=1)).replace(hour=7, minute=0)
    plan = {"op": "create", "entity_id": DED, "start": start.isoformat(),
            "summary": "ANNOUNCE Reminder for the kids: get ready for school",
            "rrule": "FREQ=DAILY"}
    got = await CW.perform(hass, [DED, FAMILY], plan)
    assert got["ok"], got
    again = await CW.perform(hass, [DED, FAMILY], plan)            # a resend
    assert (again["ok"], again["reason"]) == (True, "already_scheduled")
    school = [e for e in await _events(hass, DED, start, days=3) if "school" in e["summary"]]
    assert len(school) == 3                                        # one event, repeating
    repeats = await CW.recurring_starts(hass, DED, start - timedelta(hours=1),
                                        start + timedelta(days=3))
    assert {dt_util.parse_datetime(e["start"]).timestamp() for e in school} <= repeats
    bad = await CW.perform(hass, [DED, FAMILY], dict(plan, rrule="FREQ=SECONDLY"))
    assert bad["reason"] == "calendar_write_invalid"


async def test_a_move_changes_only_the_time(hass, calendars):
    dinner, = [e for e in await _events(hass, DED, calendars) if "Dinner" in e["summary"]]
    to = dt_util.parse_datetime(dinner["start"]) + timedelta(minutes=30)
    got = await CW.perform(hass, [DED, FAMILY], {**_plan("move", dinner["start"], "Dinner is ready"),
                                                 "new_start": to.isoformat()})
    assert got["ok"], got
    after, = [e for e in await _events(hass, DED, calendars) if "Dinner" in e["summary"]]
    assert dt_util.parse_datetime(after["start"]) == to
    assert (after["summary"], after["description"]) == ("ANNOUNCE EXACT Dinner is ready",
                                                        "voice: Evening Reader")


async def test_a_repeating_one_moves_or_goes_from_one_occurrence_on(hass, calendars):
    # as conversation makes one: open-ended, no COUNT
    start = (calendars + timedelta(days=1)).replace(hour=7, minute=0)
    assert (await CW.perform(hass, [DED, FAMILY], {
        "op": "create", "entity_id": DED, "start": start.isoformat(),
        "summary": "ANNOUNCE Get ready for school", "rrule": "FREQ=DAILY"}))["ok"]

    async def school():
        return [dt_util.parse_datetime(e["start"]) for e in
                await _events(hass, DED, start, days=3) if "school" in e["summary"]]
    first, second, third = await school()
    to = second + timedelta(minutes=15)
    got = await CW.perform(hass, [DED, FAMILY], {
        **_plan("move", second.isoformat(), "Get ready for school"),
        "new_start": to.isoformat(), "scope": "series"})
    assert got["ok"], got
    assert await school() == [first, to, to + timedelta(days=1)]
    got = await CW.perform(hass, [DED, FAMILY], _plan("delete", to.isoformat(),
                                                       "Get ready for school") | {"scope": "series"})
    assert got["ok"], got
    assert await school() == [first]
    got = await CW.perform(hass, [DED, FAMILY], _plan("delete", first.isoformat(),
                                                       "Get ready for school") | {"scope": "series"})
    assert got["ok"], got
    assert await school() == []
