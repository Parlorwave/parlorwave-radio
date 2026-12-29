"""Changing an announcement in Home Assistant's calendar (programming slice
3b): ONLY on the dedicated ParlorWave Announcements calendar, as far as that
calendar allows, one occurrence, read back -- and every other calendar read
only, refused by its entity before anything is asked of it.

  * calendar_write: which calendar is the dedicated one (entity id or name,
    exactly one among the selected), what it allows (its own feature bits),
    the delete and the summary rewrite (uid + recurrence id; time,
    description and location kept), the read-back;
  * the card's control and the Request Line: when the backend answers with
    `calendar_write`, the integration makes it, then tells the backend
    (calendar_written) and returns the backend's answer; a refusal posts
    nothing more and changes nothing.

Every calendar, event and sentence here is invented."""
import asyncio
import unittest
from datetime import datetime, timedelta, timezone

from harness import FakeResponse, FakeTransport, make_hass
from test_mix_ha import handler_for, ws  # noqa: F401  (handler_for: schema checks)

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio import calendar_write as CW

DED = "calendar.parlorwave_announcements"
FAMILY = "calendar.chore_board"
TZ = timezone(timedelta(hours=-6))
START = datetime(2026, 11, 26, 18, 30, tzinfo=TZ)


class Ev:
    def __init__(self, summary, start=START, uid="u-1", recurrence_id=None,
                 description=None, location=None):
        self.summary, self.start, self.end = summary, start, start + timedelta(minutes=5)
        self.uid, self.recurrence_id = uid, recurrence_id
        self.description, self.location = description, location


class Cal:
    def __init__(self, *events):
        self.events, self.calls = list(events), []

    async def async_get_events(self, hass, start, end):
        return [e for e in self.events if start <= e.start < end]

    async def async_delete_event(self, uid, recurrence_id=None, recurrence_range=None):
        self.calls.append(("delete", uid, recurrence_id, recurrence_range))
        self.events = [e for e in self.events if (e.uid, e.recurrence_id) != (uid, recurrence_id)]

    async def async_create_event(self, **event):
        self.calls.append(("create", dict(event)))
        e = Ev(event["summary"], start=event["dtstart"], uid=f"u-{len(self.events) + 1}")
        e.rrule = event.get("rrule")
        self.events.append(e)

    async def async_update_event(self, uid, event, recurrence_id=None, recurrence_range=None):
        self.calls.append(("update", uid, dict(event), recurrence_id, recurrence_range))
        for e in self.events:
            if (e.uid, e.recurrence_id) == (uid, recurrence_id):
                e.summary = event["summary"]


class Component:
    def __init__(self, **ents):
        self.ents = ents

    def get_entity(self, eid):
        return self.ents.get(eid)


def house(features=6, name="ParlorWave Announcements", ded=DED, cal=None, family=None):
    hass, entry = make_hass(BackendTransport(), {"calendar_entities": [ded, FAMILY]})
    hass.states.async_set(ded, "off", {"friendly_name": name, "supported_features": features})
    hass.states.async_set(FAMILY, "off", {"friendly_name": "Chore board", "supported_features": 7})
    hass.data["calendar"] = Component(**{ded: cal or Cal(Ev("ANNOUNCE Dinner is ready")),
                                         FAMILY: family or Cal(Ev("ANNOUNCE Bake sale"))})
    return hass, entry


def plan(op="delete", entity=DED, summary=None, payload="Dinner is ready"):
    return {"op": op, "entity_id": entity, "start": START.isoformat(), "mode": "smart",
            "payload": payload, "summary": summary, "entry_id": "announcements:abc",
            "action": "cancel" if op == "delete" else "edit",
            "text": None if summary is None else summary.split(" ", 1)[1]}


def perform(hass, p, selected=(DED, FAMILY)):
    return asyncio.run(CW.perform(hass, list(selected), p))


class TheDedicatedCalendar(unittest.TestCase):

    def test_by_its_entity_id_or_its_name_and_only_when_it_is_the_one(self):
        hass, _ = house()
        self.assertEqual(CW.dedicated(hass, [DED, FAMILY]), DED)
        self.assertIsNone(CW.dedicated(hass, [FAMILY]), "not selected, not the station's")
        hass.states.async_set("calendar.house_notes", "off",
                              {"friendly_name": "ParlorWave  announcements"})
        self.assertEqual(CW.dedicated(hass, ["calendar.house_notes", FAMILY]), "calendar.house_notes")
        self.assertIsNone(CW.dedicated(hass, [DED, "calendar.house_notes"]), "two: neither")

    def test_what_it_allows_is_its_own_word(self):
        hass, _ = house(features=2)
        self.assertEqual(CW.allows(hass, DED), {"create": False, "delete": True, "update": False})
        self.assertEqual(CW.report(hass, [DED, FAMILY], {DED: "healthy", FAMILY: "healthy"}),
                         {"entity_id": DED, "create": False, "delete": True, "update": False})

    def test_the_owner_may_designate_another_selected_calendar_or_none(self):
        hass, _ = house()
        self.assertEqual(CW.dedicated(hass, [DED, FAMILY], FAMILY), FAMILY)
        self.assertIsNone(CW.dedicated(hass, [DED], FAMILY), "not selected: not written")
        self.assertIsNone(CW.dedicated(hass, [DED, FAMILY], "none"))
        self.assertEqual(CW.report(hass, [DED, FAMILY], {DED: "healthy", FAMILY: "healthy"},
                                   FAMILY)["entity_id"], FAMILY)
        refused = asyncio.run(CW.perform(hass, [DED, FAMILY], plan(), FAMILY))
        self.assertEqual(refused["reason"], "calendar_read_only")
        self.assertIsNone(CW.report(hass, [DED, FAMILY], {DED: "failed"}))


class Writes(unittest.TestCase):

    def test_a_personal_calendar_is_refused_by_entity_and_never_touched(self):
        family = Cal(Ev("ANNOUNCE Bake sale"))
        hass, _ = house(family=family)
        got = perform(hass, plan(entity=FAMILY, payload="Bake sale"))
        self.assertEqual(got["reason"], "calendar_read_only")
        self.assertEqual(family.calls, [])
        self.assertEqual(len(family.events), 1)

    def test_a_delete_removes_that_one_occurrence_and_is_read_back(self):
        cal = Cal(Ev("ANNOUNCE Dinner is ready", recurrence_id="20261126T183000"),
                  Ev("ANNOUNCE Dinner is ready", start=START + timedelta(days=1),
                     recurrence_id="20261127T183000"))
        hass, _ = house(cal=cal)
        got = perform(hass, plan())
        self.assertTrue(got["ok"], got)
        self.assertEqual(cal.calls, [("delete", "u-1", "20261126T183000", None)])
        self.assertEqual([e.start for e in cal.events], [START + timedelta(days=1)],
                         "a recurring event lost more than the one occurrence")

    def test_an_edit_rewrites_only_the_summary(self):
        cal = Cal(Ev("ANNOUNCE EXACT Dinner is ready", description="voice: Evening Reader",
                     location="Kitchen"))
        hass, _ = house(cal=cal)
        got = perform(hass, plan("update", summary="ANNOUNCE EXACT Dinner is at seven"))
        self.assertTrue(got["ok"], got)
        (_, uid, data, rid, rng), = cal.calls
        self.assertEqual(data, {"summary": "ANNOUNCE EXACT Dinner is at seven", "dtstart": START,
                                "dtend": START + timedelta(minutes=5),
                                "description": "voice: Evening Reader", "location": "Kitchen"})
        self.assertEqual((uid, rid, rng), ("u-1", None, None))

    def test_what_the_calendar_does_not_allow_is_refused_before_asking_it(self):
        cal = Cal(Ev("ANNOUNCE Dinner is ready"))
        hass, _ = house(features=1, cal=cal)            # create only
        for p in (plan(), plan("update", summary="ANNOUNCE Soup first")):
            self.assertEqual(perform(hass, p)["reason"], "calendar_not_writable")
        self.assertEqual(cal.calls, [])

    def test_no_event_or_two_events_change_nothing(self):
        hass, _ = house(cal=Cal(Ev("ANNOUNCE Something else")))
        self.assertEqual(perform(hass, plan())["reason"], "event_not_found")
        two = Cal(Ev("ANNOUNCE Dinner is ready", uid="a"), Ev("ANNOUNCE Dinner is ready", uid="b"))
        hass, _ = house(cal=two)
        self.assertEqual(perform(hass, plan())["reason"], "event_ambiguous")
        self.assertEqual(two.calls, [])

    def test_a_change_the_calendar_does_not_show_afterwards_is_not_claimed(self):
        class Stubborn(Cal):
            async def async_delete_event(self, uid, recurrence_id=None, recurrence_range=None):
                self.calls.append(("delete", uid))
        hass, _ = house(cal=Stubborn(Ev("ANNOUNCE Dinner is ready")))
        self.assertEqual(perform(hass, plan())["reason"], "calendar_write_unconfirmed")

    def test_a_calendar_that_raises_is_a_refusal(self):
        class Broken(Cal):
            async def async_delete_event(self, uid, recurrence_id=None, recurrence_range=None):
                raise RuntimeError("calendar file locked")
        hass, _ = house(cal=Broken(Ev("ANNOUNCE Dinner is ready")))
        self.assertEqual(perform(hass, plan())["reason"], "calendar_write_failed")


class BackendTransport(FakeTransport):
    """/programming/act and /mix: the first answer carries the write; the
    call after it is made (calendar_written) answers done."""

    def __init__(self, first=None, **kw):
        super().__init__(**kw)
        self.first = first

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/programming/act":
            self.calls.append({"method": method, "path": path, "json": json})
            if (json or {}).get("calendar_written"):
                return FakeResponse(200, {"ok": True, "reason": None, "stored": True,
                                          "message": "Cancelled: Dinner is ready won't be announced."})
            return FakeResponse(200, self.first)
        if path == "/mix":
            self.calls.append({"method": method, "path": path, "json": json})
            return FakeResponse(200, self.first)
        return await super().request(method, url, json=json, headers=headers, timeout=timeout)


def setup_with(first, cal=None, **kw):
    hass, entry = house(cal=cal, **kw)
    hass.data["_fake_session"].first = first
    asyncio.run(integration.async_setup_entry(hass, entry))
    hass.data["calendar"].ents[DED] = cal or hass.data["calendar"].ents[DED]
    return hass


class AdminWs:
    """A signed-in administrator's websocket connection."""
    is_admin = True


def ws_as_admin(hass, name, msg):
    from test_mix_ha import FakeConnection
    conn = FakeConnection()
    conn.user = AdminWs()
    asyncio.run(handler_for(hass, name)(hass, conn, {"id": 1, "type": f"parlorwave_radio/{name}",
                                                    **msg}))
    return conn.result, conn.error


WRITE = {"ok": False, "reason": "calendar_write_unavailable", "stored": False,
         "message": "I couldn't change the ParlorWave Announcements calendar from here, so "
                    "nothing changed.", "calendar_write": plan()}


def posts(hass):
    return [c["json"] for c in hass.data["_fake_session"].calls if c["path"] == "/programming/act"]


class TheDoors(unittest.TestCase):

    def test_the_card_makes_the_write_then_tells_the_backend(self):
        cal = Cal(Ev("ANNOUNCE Dinner is ready"))
        hass = setup_with(WRITE, cal=cal)
        result, error = ws_as_admin(hass, "programming_act",
                                    {"entry_id": "announcements:abc", "action": "cancel",
                                     "confirm": True})
        self.assertIsNone(error)
        self.assertEqual((result["ok"], result["stored"]), (True, True))
        self.assertIn("won't be announced", result["message"])
        self.assertEqual(cal.calls, [("delete", "u-1", None, None)])
        first, second = posts(hass)
        self.assertNotIn("calendar_written", first)
        self.assertEqual(second, {"entry_id": "announcements:abc", "action": "cancel",
                                  "confirm": True, "caller_is_admin": True,
                                  "caller_source": "panel", "calendar_written": True})

    def test_a_refused_write_posts_nothing_more_and_says_so(self):
        family_plan = dict(WRITE, calendar_write=plan(entity=FAMILY, payload="Bake sale"))
        hass = setup_with(family_plan)
        result, _ = ws_as_admin(hass, "programming_act",
                                {"entry_id": "announcements:abc", "action": "cancel",
                                 "confirm": True})
        self.assertEqual((result["ok"], result["reason"]), (False, "calendar_read_only"))
        self.assertEqual(len(posts(hass)), 1)

    def test_an_ordinary_answer_passes_through_unchanged(self):
        plain = {"ok": True, "reason": None, "stored": True, "message": "Done."}
        hass = setup_with(plain)
        result, _ = ws_as_admin(hass, "programming_act",
                                {"entry_id": "announcements:t1", "action": "edit",
                                 "text": "Boots off"})
        self.assertEqual(result, plain)
        self.assertEqual(posts(hass)[0]["text"], "Boots off")

    def test_the_request_lines_yes_is_made_on_the_calendar_and_the_reply_says_so(self):
        cal = Cal(Ev("ANNOUNCE Dinner is ready"))
        said = {"handled": True, "ok": False, "reason": "calendar_write_unavailable",
                "reply": "I couldn't change it.", "calendar_write": plan()}
        hass = setup_with(said, cal=cal)
        result, _ = ws_as_admin(hass, "mix", {"text": "yes"})
        self.assertTrue(result["ok"])
        self.assertIn("won't be announced", result["reply"])
        self.assertNotIn("calendar_write", result)
        self.assertEqual(len(cal.calls), 1)

    def test_a_new_announcement_is_created_and_its_own_sentence_said(self):
        cal = Cal()
        start = START + timedelta(days=1)
        said = {"handled": True, "ok": False, "reason": "calendar_write_unavailable",
                "reply": "I couldn't reach it.",
                "calendar_write": {"op": "create", "entity_id": DED, "start": start.isoformat(),
                                   "summary": "ANNOUNCE Dinner", "payload": "Dinner",
                                   "rrule": None, "said": "Scheduled: Dinner tomorrow."}}
        hass = setup_with(said, cal=cal, features=7)
        result, _ = ws_as_admin(hass, "mix", {"text": "announce dinner at six thirty tomorrow"})
        self.assertEqual((result["ok"], result["reply"]), (True, "Scheduled: Dinner tomorrow."))
        self.assertEqual([c[0] for c in cal.calls], ["create"])
        self.assertEqual(cal.calls[0][1]["dtstart"], start)
        self.assertEqual(posts(hass), [], "no store follow-up: the calendar is the record")

    def test_the_command_takes_edit_and_bounded_words(self):
        import inspect
        hass = setup_with({"ok": True})
        keys = {str(k) for k in handler_for(hass, "programming_act").ws_schema}
        self.assertEqual(keys, {"type", "entry_id", "action", "confirm", "text"})
        source = inspect.getsource(integration)
        block = source[source.index('_command("parlorwave_radio/programming_act"'):][:900]
        self.assertIn('"edit"', block)
        self.assertIn('vol.Optional("text"): vol.All(str, vol.Length(min=1, max=500))', block)


if __name__ == "__main__":
    unittest.main()
