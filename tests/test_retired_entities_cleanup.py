"""An upgrade from public alpha.4 leaves no retired entity behind.

Public-alpha audit RB-09: after alpha.4 -> the Alpha 5 candidate, the
"Music stories" switch stayed in the registry as *unavailable*. Alpha.4 had it;
this release's integration (the development lineage, 8c8aead) never did. It is
retired the way alpha.3 retired chattiness (test_chattiness_cleanup.py).
"""

from __future__ import annotations

import unittest

from harness import FakeTransport, make_hass
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntry

from custom_components.parlorwave_radio import (_async_cleanup_orphaned_entities,
                                                async_setup_entry)
from custom_components.parlorwave_radio.const import DOMAIN

STORIES = "switch.parlorwave_radio_music_stories"


def seed(registry, entity_id, unique_id, entry_id, platform=DOMAIN):
    registry.entities[entity_id] = RegistryEntry(
        unique_id=unique_id, entity_id=entity_id,
        config_entry_id=entry_id, platform=platform)


class TheStoriesSwitchIsRetired(unittest.IsolatedAsyncioTestCase):
    async def test_an_upgrade_from_alpha4_removes_the_music_stories_switch(self):
        hass, entry = make_hass(FakeTransport())
        registry = er.async_get(hass)
        seed(registry, STORIES, f"{entry.entry_id}_dj_stories", entry.entry_id)
        kept = {"switch.parlorwave_radio_dj": "dj_enabled",
                "switch.parlorwave_radio_speak_dj_breaks": "dj_speech",
                "select.parlorwave_radio_voice": "voice"}
        for eid, key in kept.items():
            seed(registry, eid, f"{entry.entry_id}_{key}", entry.entry_id)
        seed(registry, "switch.someone_elses_stories", "x_dj_stories", "other", "other_domain")

        await async_setup_entry(hass, entry)

        self.assertIsNone(registry.async_get(STORIES),
                          "the retired Music stories switch was left behind")
        for eid in kept:
            self.assertIsNotNone(registry.async_get(eid), f"{eid} was disturbed")
        self.assertIsNotNone(registry.async_get("switch.someone_elses_stories"))

    async def test_a_fresh_install_creates_no_music_stories_switch(self):
        hass, entry = make_hass(FakeTransport())
        await async_setup_entry(hass, entry)
        registry = er.async_get(hass)
        self.assertEqual([e for e, ent in registry.entities.items()
                          if "stories" in e or "dj_stories" in ent.unique_id], [])

    async def test_the_cleanup_runs_again_without_error(self):
        hass, entry = make_hass(FakeTransport())
        registry = er.async_get(hass)
        seed(registry, STORIES, f"{entry.entry_id}_dj_stories", entry.entry_id)
        await async_setup_entry(hass, entry)
        _async_cleanup_orphaned_entities(hass, entry)
        self.assertIsNone(registry.async_get(STORIES))

    async def test_chattiness_is_still_retired_alongside_it(self):
        hass, entry = make_hass(FakeTransport())
        registry = er.async_get(hass)
        seed(registry, "select.parlorwave_radio_chattiness",
             f"{entry.entry_id}_chattiness", entry.entry_id)
        seed(registry, STORIES, f"{entry.entry_id}_dj_stories", entry.entry_id)
        await async_setup_entry(hass, entry)
        self.assertIsNone(registry.async_get("select.parlorwave_radio_chattiness"))
        self.assertIsNone(registry.async_get(STORIES))


if __name__ == "__main__":
    unittest.main()
