"""ANNOUNCE NOW from Home Assistant: two services and one switch.

An automation calls parlorwave_radio.announce_now with the exact words; the
backend holds the queue, Music Assistant speaks, the queue resumes. Pinned:

  * the request body is exactly what the backend's route takes, and no
    idempotency key is invented (one automation run may announce twice);
  * the service answers the request (id, state) for a caller that asks;
  * every backend refusal reaches the person as a sentence, the switched-off
    one naming the switch that fixes it;
  * cancel says what happened rather than pretending;
  * the "Announce now" switch reads and writes
    station.announcements.now_enabled, and an older service that has no
    such setting reads as unknown, never as off.
"""

import unittest
from pathlib import Path

import harness
from harness import FakeResponse, FakeTransport, make_hass
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.parlorwave_radio import ANNOUNCE_NOW_REFUSALS
from custom_components.parlorwave_radio.const import (DOMAIN, SERVICE_ANNOUNCE_NOW,
                                                      SERVICE_ANNOUNCE_NOW_CANCEL,
                                                      SERVICES)
from custom_components.parlorwave_radio.switch import AnnounceNowSwitch

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"


class NowTransport(FakeTransport):
    def __init__(self, refuse=None, status=403, answer=None, **kw):
        super().__init__(**kw)
        self.refuse, self.status, self.answer = refuse, status, answer

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/announcements/now" and method == "POST":
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            if self.refuse:
                return FakeResponse(self.status, {"detail": {"refused": self.refuse}})
            if self.answer:
                return FakeResponse(202, dict(self.answer))
            return FakeResponse(202, {"id": "now_ab12", "state": "requested",
                                      "priority": json.get("priority"),
                                      "text": json["text"], "fingerprint": "x"})
        if path.startswith("/announcements/now/") and path.endswith("/cancel"):
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            return FakeResponse(200, {"id": path.split("/")[3], "state": "sending"})
        return await super().request(method, url, json=json, headers=headers,
                                     timeout=timeout)


class Services(unittest.IsolatedAsyncioTestCase):
    async def start(self, transport):
        self.transport = transport
        self.hass, entry = make_hass(transport)
        self.assertTrue(await self.hass.config_entries.async_setup(entry.entry_id))

    def posted(self):
        return [c for c in self.transport.calls if c["path"].startswith("/announcements/now")]

    async def test_both_services_are_registered_and_listed_for_unload(self):
        await self.start(NowTransport())
        registered = self.hass.services.async_services()[DOMAIN]
        for name in (SERVICE_ANNOUNCE_NOW, SERVICE_ANNOUNCE_NOW_CANCEL):
            self.assertIn(name, registered)
            self.assertIn(name, SERVICES)
            self.assertIn(f"{name}:", (ROOT / "services.yaml").read_text())

    async def test_the_body_is_the_routes_contract_and_no_key_is_invented(self):
        await self.start(NowTransport())
        out = await self.hass.services.async_call(
            DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "The back door is open.",
                                           "priority": "normal"}, blocking=True)
        (call,) = self.posted()
        self.assertEqual(call["json"], {"text": "The back door is open.", "priority": "normal"})
        self.assertEqual(call["headers"].get("X-Api-Key"), "k")
        self.assertEqual(out, {"id": "now_ab12", "state": "requested", "priority": "normal"})

    async def test_key_voice_and_urgency_travel_when_given(self):
        await self.start(NowTransport())
        await self.hass.services.async_call(
            DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Dinner.", "priority": "urgent",
                                           "request_id": "run-42", "voice": "heart"})
        (call,) = self.posted()
        self.assertEqual(call["json"], {"text": "Dinner.", "priority": "urgent",
                                        "request_id": "run-42", "voice": "heart"})

    async def test_switched_off_names_the_switch(self):
        await self.start(NowTransport(refuse="disabled"))
        with self.assertRaises(HomeAssistantError) as cm:
            await self.hass.services.async_call(DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Hi."})
        self.assertIn('"Announce now" switch', str(cm.exception))
        self.assertNotIn("/announcements", str(cm.exception))

    async def test_every_refusal_is_a_sentence(self):
        for reason, words in (("busy", "already waiting"),
                              ("no_active_station", "nothing is playing"),
                              ("too_long", "240 characters")):
            await self.start(NowTransport(refuse=reason, status=409))
            with self.assertRaises(HomeAssistantError) as cm:
                await self.hass.services.async_call(DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Hi."})
            self.assertIn(words, str(cm.exception).lower())

    async def test_an_unknown_reason_still_says_refused(self):
        await self.start(NowTransport(refuse="something_new", status=400))
        with self.assertRaises(HomeAssistantError) as cm:
            await self.hass.services.async_call(DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Hi."})
        self.assertIn("something_new", str(cm.exception))

    async def test_a_refusal_is_the_callers_to_correct_never_an_internal_error(self):
        # Lab #455 N2 (12-28): a refusal reached a REST caller as HTTP 500. Every
        # refusal, the remembered-speaker ones included, is a ServiceValidationError
        # (400, shown as the caller's to fix), with the same sentence as before.
        for reason in list(ANNOUNCE_NOW_REFUSALS) + ["something_new"]:
            await self.start(NowTransport(refuse=reason, status=409))
            with self.assertRaises(ServiceValidationError, msg=reason) as cm:
                await self.hass.services.async_call(DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Hi."})
            self.assertEqual(str(cm.exception), ANNOUNCE_NOW_REFUSALS.get(
                reason, f"Announce now refused: {reason}"))
            self.assertEqual(len(self.posted()), 1, reason)

    async def test_a_service_that_cannot_answer_is_not_called_the_callers_mistake(self):
        class Down(NowTransport):
            async def request(self, method, url, json=None, headers=None, timeout=None):
                if url.split("?", 1)[0].endswith("/announcements/now") and method == "POST":
                    return FakeResponse(503, {"detail": "unavailable"})
                return await super().request(method, url, json=json, headers=headers,
                                             timeout=timeout)
        await self.start(Down())
        with self.assertRaises(HomeAssistantError) as cm:
            await self.hass.services.async_call(DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Hi."})
        self.assertNotIsInstance(cm.exception, ServiceValidationError)

    async def test_a_repeat_of_words_just_aired_says_not_repeated_and_why(self):
        # D7-1: its own request, never the earlier one's `completed`
        await self.start(NowTransport(answer={
            "id": "now_cd34", "state": "not_repeated", "priority": "normal",
            "reason": "already_announced", "repeat_of": "now_ab12",
            "text": "Dinner.", "fingerprint": "x", "times": {}}))
        out = await self.hass.services.async_call(
            DOMAIN, SERVICE_ANNOUNCE_NOW, {"text": "Dinner."}, blocking=True)
        self.assertEqual(out, {"id": "now_cd34", "state": "not_repeated", "priority": "normal",
                               "reason": "already_announced", "repeat_of": "now_ab12"})

    async def test_cancel_reports_the_state_it_found(self):
        await self.start(NowTransport())
        out = await self.hass.services.async_call(
            DOMAIN, SERVICE_ANNOUNCE_NOW_CANCEL, {"id": "now_ab12"}, blocking=True)
        self.assertEqual(self.posted()[0]["path"], "/announcements/now/now_ab12/cancel")
        self.assertEqual(out, {"id": "now_ab12", "state": "sending"})


class _Client:
    def __init__(self):
        self.writes = []

    async def set_announce_now_enabled(self, on):
        self.writes.append(on)


class StubCoordinator:
    def __init__(self, station_settings=None):
        self.last_update_success = True
        self.client = _Client()
        self.refreshes = 0
        self.data = {"station_settings": station_settings or {}}

    async def async_refresh(self):
        self.refreshes += 1


class TheSwitch(unittest.IsolatedAsyncioTestCase):
    def test_reads_now_enabled(self):
        on = AnnounceNowSwitch(StubCoordinator({"announcements": {"now_enabled": True}}), "e1")
        off = AnnounceNowSwitch(StubCoordinator({"announcements": {"now_enabled": False}}), "e1")
        self.assertIs(on.is_on, True)
        self.assertIs(off.is_on, False)
        self.assertEqual(on.unique_id, "e1_announce_now")
        self.assertEqual(on.name, "Announce now")

    def test_an_older_service_reads_as_unknown(self):
        sw = AnnounceNowSwitch(StubCoordinator({"announcements": {"enabled": True}}), "e1")
        self.assertIsNone(sw.is_on)

    async def test_writes_and_refreshes(self):
        c = StubCoordinator()
        sw = AnnounceNowSwitch(c, "e1")
        await sw.async_turn_on()
        await sw.async_turn_off()
        self.assertEqual(c.client.writes, [True, False])
        self.assertEqual(c.refreshes, 2)


if __name__ == "__main__":
    unittest.main()
