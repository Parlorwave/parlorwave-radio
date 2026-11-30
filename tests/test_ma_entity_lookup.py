"""Which Home Assistant entity is the Music Assistant player? (A5-03 closeout)

entity.ma_entity_for maps an MA player id to the MA integration's own
media_player entity, through the entity registry. Every Music Assistant
call the integration makes -- the request service's play_media enqueue
target, the Output select's published entity, the station sensor, the
quick-refresh listener -- rides on that answer.

It matched by SUBSTRING (`player_id in unique_id`). Home Assistant's own
Music Assistant integration sets a media_player's unique_id to the MA
player id itself (homeassistant/components/music_assistant/entity.py,
read in the 2026.9 and 2026.11 cores: "unique id is the MA player_id"), so
the id of one player that is a prefix of another's matched both:

  * MA's Home Assistant players provider names a wrapped speaker by its
    HA entity id, so "media_player.atrium" also matched the MA entity of
    "media_player.atrium_console" -- and whichever the registry listed
    first was the enqueue target: a request asked for in the atrium was
    played on the display.
  * a browser player has an MA entity only while its tab is open; with
    "ma_web1"'s tab closed, its lookup returned "ma_web12"'s entity.

The lookup is now EXACT: the unique_id IS the player id (Home Assistant's
form), or is that id behind the "mass_" prefix (the form the older Music
Assistant integration and this repo's fixtures use). A duplicate of the
same id still prefers an enabled entry, and an MA entity id handed in as
itself is still that entity.
"""

import asyncio
import unittest

import harness
from harness import FakeTransport, make_hass

from homeassistant.helpers import entity_registry as er

from custom_components.parlorwave_radio.const import DOMAIN, SERVICE_REQUEST
from custom_components.parlorwave_radio.entity import ma_entity_for

ATRIUM, DISPLAY = "media_player.atrium", "media_player.atrium_console"


def register(hass, unique_id, entity_id, disabled_by=None, platform="music_assistant"):
    er.async_get(hass).entities[entity_id] = er.RegistryEntry(
        unique_id, entity_id, disabled_by=disabled_by, platform=platform)


class ExactNotPrefix(unittest.TestCase):
    def setUp(self):
        self.hass, _entry = make_hass()

    def test_a_wrapped_speaker_whose_id_prefixes_another_is_its_own_entity(self):
        for order in ((DISPLAY, ATRIUM), (ATRIUM, DISPLAY)):
            with self.subTest(registered_first=order[0]):
                hass, _entry = make_hass()
                for pid in order:
                    register(hass, pid, pid + "_2")
                self.assertEqual(ma_entity_for(hass, ATRIUM), "media_player.atrium_2")
                self.assertEqual(ma_entity_for(hass, DISPLAY), "media_player.atrium_console_2")

    def test_a_player_without_an_entity_never_borrows_a_longer_ids_entity(self):
        register(self.hass, "ma_web12", "media_player.chrome_tab")
        self.assertIsNone(ma_entity_for(self.hass, "ma_web1"))
        self.assertEqual(ma_entity_for(self.hass, "ma_web12"), "media_player.chrome_tab")

    def test_the_older_mass_prefix_form_is_still_found_and_still_exact(self):
        register(self.hass, f"mass_{DISPLAY}", "media_player.atrium_console_2")
        register(self.hass, "mass_cast_5c1a2b3c", "media_player.atrium_speaker")
        self.assertEqual(ma_entity_for(self.hass, "cast_5c1a2b3c"), "media_player.atrium_speaker")
        self.assertIsNone(ma_entity_for(self.hass, "cast_5c1a"))
        self.assertIsNone(ma_entity_for(self.hass, ATRIUM), "matched atrium_console's entity")

    def test_only_the_music_assistant_media_player_counts(self):
        register(self.hass, ATRIUM, "media_player.atrium_cast", platform="cast")
        register(self.hass, f"{ATRIUM}_crossfade", "switch.atrium_crossfade")
        self.assertIsNone(ma_entity_for(self.hass, ATRIUM))

    def test_an_enabled_entry_wins_over_a_disabled_duplicate(self):
        register(self.hass, ATRIUM, "media_player.atrium_old", disabled_by="user")
        register(self.hass, ATRIUM, "media_player.atrium_2")
        self.assertEqual(ma_entity_for(self.hass, ATRIUM), "media_player.atrium_2")

    def test_an_ma_entity_handed_in_as_itself_is_itself(self):
        register(self.hass, "02:70:77:72:65:68", "media_player.rehearsal_speaker")
        self.assertEqual(ma_entity_for(self.hass, "media_player.rehearsal_speaker"),
                         "media_player.rehearsal_speaker")
        self.assertIsNone(ma_entity_for(self.hass, ""))


class TheRequestIsEnqueuedOnTheSpeakerAskedFor(unittest.TestCase):
    """End to end through the request service: the play_media target."""

    class Transport(FakeTransport):
        async def request(self, method, url, json=None, headers=None, timeout=None):
            if "/playback/session" in url:
                self.calls.append({"method": method, "path": "/playback/session",
                                   "json": json, "headers": dict(headers or {})})
                return harness.FakeResponse(200, {
                    "ok": True, "session": {"session_id": "s1"},
                    "queue": [{"title": "Harvest Moon", "artist": "Neil Young"}]})
            return await super().request(method, url, json, headers, timeout)

    def test_the_atrium_request_plays_in_the_atrium(self):
        hass, entry = make_hass(self.Transport(enabled=[ATRIUM, DISPLAY], selected=ATRIUM))
        asyncio.run(hass.config_entries.async_setup(entry.entry_id))
        register(hass, DISPLAY, "media_player.atrium_console_2")   # listed first
        register(hass, ATRIUM, "media_player.atrium_2")
        targets = []
        real = hass.services.async_call

        async def async_call(domain, service, data=None, blocking=False, target=None,
                             return_response=False):
            if domain == "music_assistant":
                targets.append((service, (target or {}).get("entity_id")))
                return None
            return await real(domain, service, data, blocking=blocking, target=target,
                              return_response=return_response)
        hass.services.async_call = async_call
        asyncio.run(hass.services.async_call(
            DOMAIN, SERVICE_REQUEST, {"request": "harvest moon", "player": ATRIUM, "count": 1}))
        self.assertEqual(targets, [("play_media", "media_player.atrium_2")])


if __name__ == "__main__":
    unittest.main()
