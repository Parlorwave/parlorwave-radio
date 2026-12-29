"""Voice Control is opt-in (Owner 2026-12-21).

A clean install and an upgrade from a release without the option have it
OFF: no sentence trigger, no Assist tool, no `assist_request` service.
Turning it on in Settings registers all three; turning it off releases all
three at once, and unloading the entry releases them too."""

import unittest
from unittest import mock

from harness import FakeTransport, make_hass

from custom_components.parlorwave_radio import voice
from custom_components.parlorwave_radio.const import (CONF_VOICE_CONTROL, DOMAIN,
                                                      SERVICE_ASSIST_REQUEST, VOICE_SERVICES)


class Trigger:
    """Stands in for Assist's sentence-trigger registration."""

    def __init__(self):
        self.live = 0

    def register(self, hass):
        self.live += 1

        def unsub():
            self.live -= 1
        return unsub


class VoiceControlOption(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.trigger = Trigger()
        patcher = mock.patch.object(voice, "register_trigger", self.trigger.register)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def start(self, options=None):
        self.hass, self.entry = make_hass(FakeTransport(enabled=["media_player.den"]),
                                          options=options)
        self.assertTrue(await self.hass.config_entries.async_setup(self.entry.entry_id))

    def assert_off(self):
        for service in VOICE_SERVICES:
            self.assertFalse(self.hass.services.has_service(DOMAIN, service), service)
        self.assertEqual(self.trigger.live, 0, "no sentence trigger")
        self.assertFalse((self.hass.data.get(f"{DOMAIN}_voice") or {}).get("enabled"),
                         "the Assist tool is not offered")

    def assert_on(self):
        self.assertTrue(self.hass.services.has_service(DOMAIN, SERVICE_ASSIST_REQUEST))
        self.assertEqual(self.trigger.live, 1, "exactly one sentence trigger")
        self.assertTrue(self.hass.data[f"{DOMAIN}_voice"]["enabled"])

    async def set_option(self, value):
        self.hass.config_entries.async_update_entry(
            self.entry, options={**self.entry.options, CONF_VOICE_CONTROL: value})
        await self.hass.async_block_till_done()

    async def test_a_clean_install_is_off(self):
        await self.start()
        self.assert_off()

    async def test_an_upgrade_without_the_option_is_off(self):
        await self.start({"weather_entity": "weather.home", "calendar_entities": []})
        self.assert_off()

    async def test_on_registers_all_three_and_off_releases_all_three(self):
        await self.start()
        await self.set_option(True)
        self.assert_on()
        await self.set_option(True)          # idempotent: still exactly one
        self.assert_on()
        await self.set_option(False)
        self.assert_off()

    async def test_unload_releases_it(self):
        await self.start({CONF_VOICE_CONTROL: True})
        self.assert_on()
        self.assertTrue(await self.hass.config_entries.async_unload(self.entry.entry_id))
        self.assert_off()

    async def test_the_assist_tool_follows_the_option(self):
        try:
            from custom_components.parlorwave_radio import llm
        except Exception:  # noqa: BLE001 - this harness has no llm helpers
            self.skipTest("homeassistant.helpers.llm is not available in this harness")
        await self.start()
        self.assertIsNone(llm.async_get_tools(self.hass, None, llm.LLM_API_ASSIST))
        await self.set_option(True)
        self.assertIsNotNone(llm.async_get_tools(self.hass, None, llm.LLM_API_ASSIST))
        await self.set_option(False)
        self.assertIsNone(llm.async_get_tools(self.hass, None, llm.LLM_API_ASSIST))


if __name__ == "__main__":
    unittest.main()
