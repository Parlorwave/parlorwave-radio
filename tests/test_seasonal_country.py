"""Seasonal Awareness on the integration side (OD-A6-04): Home Assistant's own
configured country rides the clock section, an older backend's 422 for it is
answered by sending the clock without it, and the one off switch exists."""

import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness  # noqa: E402,F401
sys.path.insert(0, str(HERE.parent / "custom_components" / "parlorwave_radio"))
import context_facts as CF  # noqa: E402
from custom_components.parlorwave_radio import const  # noqa: E402
from custom_components.parlorwave_radio import context_publisher as CP  # noqa: E402
from custom_components.parlorwave_radio.api import RadioServiceError  # noqa: E402

NOW = datetime(2026, 11, 26, 9, 0, tzinfo=timezone(timedelta(hours=-6)))


class ClockSection(unittest.TestCase):

    def test_the_configured_country_is_sent_as_two_letters(self):
        self.assertEqual(CF.clock_section(NOW, "America/Chicago", None, "US")["country"], "US")
        self.assertEqual(CF.clock_section(NOW, "America/Chicago", None, "us")["country"], "US")
        for bad in (None, "", "USA", "1A", "Ü1"):
            self.assertNotIn("country", CF.clock_section(NOW, "America/Chicago", None, bad))
        snap = CF.build_snapshot(now=NOW, timezone="America/Chicago", country="CA")
        self.assertEqual(snap["clock"]["country"], "CA")
        self.assertNotIn("country", CF.build_snapshot(now=NOW, timezone="America/Chicago")["clock"])


class _Client:
    def __init__(self, refuse_country=False, alpha5=False):
        self.refuse_country = refuse_country
        self.alpha5 = alpha5
        self.posted = []

    async def publish_context(self, snap):
        w = snap.get("weather") or {}
        if self.alpha5 and set(w) - {"condition", "observed_at", "temperature",
                                     "forecast_high", "forecast_low", "hourly"}:
            err = RadioServiceError("/dj/context answered 422: unknown weather fields: daily")
            err.status = 422
            raise err
        if (self.refuse_country or self.alpha5) and "country" in (snap.get("clock") or {}):
            err = RadioServiceError("/dj/context answered 422: unknown clock fields: country")
            err.status = 422
            raise err
        self.posted.append(snap)

    async def publish_announcements(self, observed):
        return None


def publisher(country, client):
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda _e: None),
                           services=SimpleNamespace(),
                           config=SimpleNamespace(time_zone="America/Chicago", country=country))
    entry = SimpleNamespace(options={})
    return CP.ContextPublisher(hass, entry, client, SimpleNamespace())


def run(coro):
    return asyncio.run(coro)


class Publisher(unittest.TestCase):

    def test_a_current_backend_gets_the_country(self):
        pub = publisher("US", _Client())
        run(pub.async_publish())
        self.assertEqual(pub.client.posted[-1]["clock"]["country"], "US")
        self.assertTrue(pub.status["ok"])

    def test_an_older_backend_gets_the_clock_without_it_and_is_not_asked_again_soon(self):
        client = _Client(refuse_country=True)
        pub = publisher("US", client)
        run(pub.async_publish())
        self.assertTrue(pub.status["ok"], pub.status)
        self.assertNotIn("country", client.posted[-1]["clock"])
        run(pub.async_publish())                       # latched: one post, no 422 first
        self.assertEqual(len(client.posted), 2)
        self.assertIsNotNone(pub._no_country_until)

    def test_an_alpha5_backend_refusing_weather_first_is_served_in_one_cycle(self):
        client = _Client(alpha5=True)
        hass_attrs = {"temperature": 50, "supported_features": 2}
        pub = publisher("US", client)
        pub.hass.states = SimpleNamespace(get=lambda e: SimpleNamespace(
            entity_id=e, state="sunny", attributes=hass_attrs) if e == "weather.home" else None)
        pub.hass.services = SimpleNamespace(async_call=self._forecast_call)
        pub.weather_entity = "weather.home"
        run(pub.async_publish())
        self.assertTrue(pub.status["ok"], pub.status)
        self.assertNotIn("country", client.posted[-1]["clock"])

    @staticmethod
    async def _forecast_call(domain, service, data=None, target=None, blocking=False,
                             return_response=False):
        return {target["entity_id"]: {"forecast": [{"datetime": "2026-11-27T00:00:00-06:00",
                                                    "temperature": 55, "templow": 40,
                                                    "condition": "sunny"}]}}

    def test_no_configured_country_sends_none(self):
        pub = publisher(None, _Client())
        run(pub.async_publish())
        self.assertNotIn("country", pub.client.posted[-1]["clock"])


class Switch(unittest.TestCase):

    def test_one_off_switch(self):
        self.assertIn("seasonal", const.BREAK_CONTENT)


if __name__ == "__main__":
    unittest.main()
