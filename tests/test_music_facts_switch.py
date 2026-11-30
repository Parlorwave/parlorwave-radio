"""Music facts: the Booth's control for the qualified Talk path (Alpha 5).

Owner decision 2026-11-18 (B1): Talk -- an ordinary break composed from
Music Assistant's own artist and album descriptions, no writing model --
had no user control (settings.dj.nuggets was API-only, RB-06). It gets one
switch, written through the client and endpoint every other /settings/dj
write uses. Nothing about what Talk says changes.

PINNED HERE:
  * the wire: on is exactly {"nuggets": "talk"}, off exactly
    {"nuggets": "off"}, PUT /settings/dj;
  * the reading: "talk" and "floor" are on, "off" is off, a missing or
    unrecognised value (an older service) is unknown, never a guess;
  * turning on never rewrites "floor" into "talk";
  * the entity's key is `music_facts` -- never `dj_stories`, the retired
    alpha.4 "Music stories" switch that RB-09's cleanup removes on setup --
    and that cleanup leaves it alone, so the panel's registry map finds it.
"""

import asyncio
import sys
import unittest
from pathlib import Path

import harness  # noqa: F401  -- puts the fakes and the package on sys.path
from harness import FakeTransport, make_hass
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntry

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio import switch as switch_platform
from custom_components.parlorwave_radio.const import DOMAIN
from custom_components.parlorwave_radio.switch import MusicFactsSwitch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "custom_components" / "parlorwave_radio"))
from api import RadioServiceClient  # noqa: E402


class _Response:
    status = 200

    async def json(self):
        return {"ok": True, "section": "dj", "settings": {}}


class _Wire:
    """The client's transport: records what goes over the wire."""

    def __init__(self):
        self.calls = []

    async def request(self, method, url, json=None, headers=None, timeout=None):
        self.calls.append((method, url.split("5005", 1)[1], json))
        return _Response()


class _Client:
    def __init__(self):
        self.writes = []

    async def set_music_facts(self, on):
        self.writes.append(on)


class StubCoordinator:
    def __init__(self, dj_settings=None):
        self.last_update_success = True
        self.client = _Client()
        self.refreshes = 0
        self.data = {"dj_settings": dj_settings if dj_settings is not None else {}}

    async def async_request_refresh(self):
        self.refreshes += 1

    async def async_refresh(self):
        self.refreshes += 1


def facts(nuggets=...):
    settings = {"enabled": True}
    if nuggets is not ...:
        settings["nuggets"] = nuggets
    c = StubCoordinator(settings)
    return c, MusicFactsSwitch(c, "entry1")


class TheWire(unittest.TestCase):
    def test_on_and_off_are_exactly_talk_and_off_on_settings_dj(self):
        wire = _Wire()
        client = RadioServiceClient(wire, "http://mb:5005", "k")
        asyncio.run(client.set_music_facts(True))
        asyncio.run(client.set_music_facts(False))
        self.assertEqual(wire.calls, [("PUT", "/settings/dj", {"nuggets": "talk"}),
                                      ("PUT", "/settings/dj", {"nuggets": "off"})])


class TheReading(unittest.TestCase):
    def test_talk_and_floor_are_on_off_is_off(self):
        self.assertIs(facts("talk")[1].is_on, True)
        self.assertIs(facts("floor")[1].is_on, True)
        self.assertIs(facts("off")[1].is_on, False)

    def test_an_older_service_or_a_strange_value_is_unknown(self):
        self.assertIsNone(facts()[1].is_on)            # key missing
        self.assertIsNone(facts(None)[1].is_on)
        self.assertIsNone(facts("compose")[1].is_on)   # development-only mode
        # no settings read yet at all
        self.assertIsNone(MusicFactsSwitch(StubCoordinator({}), "entry1").is_on)


class TheWrites(unittest.TestCase):
    def test_on_from_off_and_from_unknown_writes_talk(self):
        for start in ("off", ...):
            c, sw = facts(start)
            asyncio.run(sw.async_turn_on())
            self.assertEqual(c.client.writes, [True], start)
            self.assertEqual(c.refreshes, 1)

    def test_on_never_rewrites_floor_or_talk(self):
        for start in ("floor", "talk"):
            c, sw = facts(start)
            asyncio.run(sw.async_turn_on())
            self.assertEqual(c.client.writes, [], f"{start} was rewritten")

    def test_off_writes_off_from_any_on_mode(self):
        for start in ("talk", "floor"):
            c, sw = facts(start)
            asyncio.run(sw.async_turn_off())
            self.assertEqual(c.client.writes, [False], start)


class TheEntity(unittest.TestCase):
    def test_its_key_is_music_facts_never_the_retired_stories_key(self):
        sw = facts("off")[1]
        self.assertEqual(sw.unique_id, "entry1_music_facts")
        self.assertNotIn("stories", sw.unique_id)
        self.assertEqual(sw.name, "Music facts")
        self.assertNotIn("stor", sw.name.lower())
        self.assertTrue(sw.available)       # not gated on a music catalog

    def test_the_platform_registers_it(self):
        added = []

        class _Entry:
            entry_id = "entry1"

        class _Hass:
            data = {"parlorwave_radio": {"entry1": StubCoordinator()}}

        asyncio.run(switch_platform.async_setup_entry(
            _Hass(), _Entry(), lambda ents: added.extend(ents)))
        self.assertEqual([e.unique_id for e in added
                          if isinstance(e, MusicFactsSwitch)], ["entry1_music_facts"])


class _Conn:
    def __init__(self):
        self.result = None

    def send_result(self, _id, result):
        self.result = result

    def send_error(self, _id, code, message):
        raise AssertionError((code, message))


class TheUpgradeCleanup(unittest.IsolatedAsyncioTestCase):
    async def test_rb09_removes_stories_and_keeps_music_facts_for_the_panel(self):
        hass, entry = make_hass(FakeTransport())
        registry = er.async_get(hass)
        for eid, key in (("switch.parlorwave_radio_music_stories", "dj_stories"),
                         ("switch.parlorwave_radio_music_facts", "music_facts")):
            registry.entities[eid] = RegistryEntry(
                unique_id=f"{entry.entry_id}_{key}", entity_id=eid,
                config_entry_id=entry.entry_id, platform=DOMAIN)

        await integration.async_setup_entry(hass, entry)

        self.assertIsNone(registry.async_get("switch.parlorwave_radio_music_stories"))
        self.assertIsNotNone(registry.async_get("switch.parlorwave_radio_music_facts"))
        handler = next(h for h in hass.data["_fake_ws_commands"]
                       if h.ws_schema.get("type") == "parlorwave_radio/entities")
        conn = _Conn()
        await handler(hass, conn, {"id": 1, "type": "parlorwave_radio/entities"})
        self.assertEqual(conn.result["entities"].get("music_facts"),
                         "switch.parlorwave_radio_music_facts")
        self.assertNotIn("dj_stories", conn.result["entities"])


if __name__ == "__main__":
    unittest.main()
