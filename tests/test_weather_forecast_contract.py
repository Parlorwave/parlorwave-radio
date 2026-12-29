"""Weather Intelligence V1, the Home Assistant half: the forecast fields
context_facts sends, the Alpha 5 shape it can still send, and the publisher
that asks only for supported forecast types, keeps a last good forecast
with its real age, and falls back when an older backend refuses the new
fields. Research matrix ids HA-WX-01..06 where a row exists."""

import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness  # noqa: E402,F401  (puts the fake core on sys.path when needed)

sys.path.insert(0, str(HERE.parent / "custom_components" / "parlorwave_radio"))
import context_facts as CF  # noqa: E402
from custom_components.parlorwave_radio import context_publisher as CP  # noqa: E402
from custom_components.parlorwave_radio.api import RadioServiceError  # noqa: E402

TZ = timezone(timedelta(hours=-6))
NOW = datetime(2026, 11, 26, 14, 30, tzinfo=TZ)
WEATHER = {"state": "sunny", "attributes": {"temperature": 50.0, "temperature_unit": "°F",
                                            "humidity": 40, "supported_features": 3}}
DAILY = [{"datetime": "2026-11-26T06:00:00+00:00", "temperature": 51.0, "templow": 36.0,
          "condition": "sunny", "precipitation_probability": 10, "uv_index": 2},
         {"datetime": "2026-11-27T06:00:00+00:00", "temperature": 41.0, "templow": 28.0,
          "condition": "rainy", "precipitation_probability": 80},
         {"datetime": "2026-11-28T06:00:00+00:00", "temperature": 45.0, "condition": "cloudy"},
         {"datetime": "2026-11-29T06:00:00+00:00", "temperature": 47.0, "condition": "cloudy"}]
HOURLY = [{"datetime": (NOW + timedelta(hours=i)).isoformat(), "temperature": 50.0 - i,
           "condition": "rainy" if 5 < i < 9 else "sunny",
           "precipitation_probability": 80 if 5 < i < 9 else 5, "wind_speed": 4}
          for i in range(40)]
TWICE = [{"datetime": "2026-11-26T06:00:00-06:00", "is_daytime": True, "temperature": 51.0,
          "condition": "sunny", "precipitation_probability": 10},
         {"datetime": "2026-11-26T18:00:00-06:00", "is_daytime": False, "temperature": 36.0,
          "condition": "rainy", "precipitation_probability": 80},
         {"datetime": "2026-11-27T06:00:00-06:00", "is_daytime": True, "temperature": 41.0,
          "condition": "cloudy"}]


class ContextFactsForecast(unittest.TestCase):
    def test_HA_WX_01_daily_and_hourly_provider(self):
        w = CF.weather_section(NOW, WEATHER, DAILY, HOURLY, forecast_fetched_at=NOW)
        self.assertEqual(w["temperature_unit"], "F")
        self.assertEqual(len(w["daily"]), CF.MAX_DAILY)
        self.assertEqual(w["daily"][1], {"time": "2026-11-27T06:00:00+00:00", "temperature": 41.0,
                                         "templow": 28.0, "condition": "rainy",
                                         "precipitation_probability": 80})
        self.assertEqual(w["hourly"][6]["precipitation_probability"], 80)
        self.assertNotIn("wind_speed", w["hourly"][0])
        self.assertEqual((w["forecast_high"], w["forecast_low"]), (51.0, 36.0))
        self.assertEqual(w["forecast_fetched_at"], NOW.isoformat())

    def test_HA_WX_02_hourly_and_twice_daily_provider(self):
        w = CF.weather_section(NOW, WEATHER, None, HOURLY, TWICE, forecast_fetched_at=NOW)
        self.assertEqual([r["is_daytime"] for r in w["twice_daily"]], [True, False, True])
        self.assertEqual(w["forecast_high"], 51.0)        # today's DAYTIME period
        self.assertNotIn("forecast_low", w)               # a night period is not 'today's low'
        night = CF.weather_section(datetime(2026, 11, 26, 22, 0, tzinfo=TZ), WEATHER, None,
                                   None, TWICE[1:])
        self.assertNotIn("forecast_high", night)          # tomorrow's day is not today's high

    def test_HA_WX_03_legacy_shape_is_exactly_alpha5(self):
        w = CF.weather_section(NOW, WEATHER, DAILY, HOURLY, TWICE, forecast_fetched_at=NOW,
                               legacy_weather=True)
        self.assertEqual(set(w), {"condition", "observed_at", "temperature", "forecast_high",
                                  "forecast_low", "hourly"})
        self.assertEqual(set(w["hourly"][0]), {"time", "temperature", "condition"})

    def test_IMPL_bad_rows_are_dropped_and_units_normalized(self):
        w = CF.weather_section(NOW, {"state": "cloudy", "attributes": {"temperature": 9.0,
                                                                       "temperature_unit": "°C"}},
                               [{"datetime": "nope", "temperature": 3}, "x",
                                {"datetime": "2026-11-26T06:00:00+00:00",
                                 "precipitation_probability": True}],
                               None, [{"datetime": "2026-11-26T18:00:00-06:00",
                                       "temperature": 2.0}])
        self.assertEqual(w["temperature_unit"], "C")
        self.assertNotIn("daily", w)
        self.assertNotIn("twice_daily", w)               # is_daytime is required
        self.assertNotIn("forecast_fetched_at", w)       # no forecast, no stamp

    def test_IMPL_the_snapshot_validates_against_the_backend(self):
        if harness.BACKEND_SRC is None:
            self.skipTest(harness.CROSS_REPO)
        snap = CF.build_snapshot(now=NOW, timezone="America/Chicago", weather=WEATHER,
                                 daily_forecast=DAILY, hourly_forecast=HOURLY,
                                 twice_daily_forecast=TWICE, forecast_fetched_at=NOW)
        src = (harness.BACKEND_SRC / "dj_context.py").read_text()
        for key in ("temperature_unit", "forecast_fetched_at", "daily", "twice_daily"):
            self.assertIn(f'"{key}"', src, key)
            self.assertIn(key, snap["weather"])
        self.assertLessEqual(len(snap["weather"]["daily"]), 4)
        self.assertLessEqual(len(snap["weather"]["twice_daily"]), 6)
        self.assertLessEqual(len(snap["weather"]["hourly"]), 40)


# --- the publisher, executed against small fakes -----------------------------------

class _States:
    def __init__(self, states):
        self._s = states

    def get(self, entity_id):
        st = self._s.get(entity_id)
        return SimpleNamespace(entity_id=entity_id, state=st[0], attributes=st[1]) if st else None


class _Services:
    def __init__(self, answers):
        self.answers = answers            # kind -> rows | Exception
        self.calls = []

    async def async_call(self, domain, service, data=None, target=None, blocking=False,
                         return_response=False):
        self.calls.append((domain, service, (data or {}).get("type")))
        ans = self.answers.get((data or {}).get("type"))
        if isinstance(ans, Exception):
            raise ans
        return {target["entity_id"]: {"forecast": ans or []}}


class _Client:
    def __init__(self, refuse_full=False):
        self.refuse_full = refuse_full
        self.posted = []

    async def publish_context(self, snap):
        w = snap.get("weather") or {}
        if self.refuse_full and set(w) - {"condition", "observed_at", "temperature",
                                         "forecast_high", "forecast_low", "hourly"}:
            err = RadioServiceError("/dj/context answered 422: unknown weather fields: daily")
            err.status = 422
            raise err
        self.posted.append(snap)

    async def publish_announcements(self, observed):
        return None


def publisher(attrs, answers, client=None):
    hass = SimpleNamespace(states=_States({"weather.home": ("sunny", attrs)}),
                           services=_Services(answers),
                           config=SimpleNamespace(time_zone="America/Chicago"))
    entry = SimpleNamespace(options={"weather_entity": "weather.home"})
    pub = CP.ContextPublisher(hass, entry, client or _Client(), SimpleNamespace())
    return pub, hass


def run(coro):
    return asyncio.run(coro)


class PublisherForecasts(unittest.TestCase):
    def test_IMPL_only_supported_types_are_asked_for(self):
        pub, hass = publisher({"temperature": 50, "supported_features": 6},
                              {"hourly": HOURLY, "twice_daily": TWICE})
        run(pub.async_publish())
        self.assertEqual([c[2] for c in hass.services.calls], ["hourly", "twice_daily"])
        snap = pub.client.posted[-1]
        self.assertIn("twice_daily", snap["weather"])
        pub2, hass2 = publisher({"temperature": 50}, {"daily": DAILY, "hourly": HOURLY})
        run(pub2.async_publish())
        self.assertEqual([c[2] for c in hass2.services.calls], ["daily", "hourly"])

    def test_HA_WX_05_a_failed_refresh_keeps_the_last_good_with_its_age(self):
        pub, hass = publisher({"temperature": 50, "supported_features": 3},
                              {"daily": DAILY, "hourly": HOURLY})
        run(pub.async_publish())
        first = pub.client.posted[-1]["weather"]["forecast_fetched_at"]
        hass.services.answers = {"daily": RuntimeError("down"), "hourly": RuntimeError("down")}
        run(pub.async_publish())
        again = pub.client.posted[-1]["weather"]
        self.assertEqual(again["forecast_fetched_at"], first)
        self.assertIn("daily", again)
        # past the keep window the forecast goes, the reading stays
        for kind in list(pub._forecasts):
            rows, _t = pub._forecasts[kind]
            pub._forecasts[kind] = (rows, _t - timedelta(minutes=CP.FORECAST_KEEP_MINUTES + 1))
        run(pub.async_publish())
        last = pub.client.posted[-1]["weather"]
        self.assertNotIn("daily", last)
        self.assertNotIn("forecast_fetched_at", last)
        self.assertEqual(last["condition"], "sunny")

    def test_HA_WX_04_an_older_backend_gets_the_alpha5_shape_at_once(self):
        client = _Client(refuse_full=True)
        pub, hass = publisher({"temperature": 50, "temperature_unit": "°F",
                               "supported_features": 3},
                              {"daily": DAILY, "hourly": HOURLY}, client)
        run(pub.async_publish())
        self.assertTrue(pub.status["ok"], pub.status)
        self.assertEqual(set(client.posted[-1]["weather"]),
                         {"condition", "observed_at", "temperature", "forecast_high",
                          "forecast_low", "hourly"})
        self.assertEqual(pub.status["weather"]["forecast"]["shape"], "alpha5")
        calls = len(hass.services.calls)
        run(pub.async_publish())                    # latched: no probe, one post
        self.assertEqual(len(client.posted), 2)
        self.assertEqual(len(hass.services.calls), calls + 2)
        pub._legacy_until = pub._legacy_until - timedelta(hours=CP.LEGACY_RETRY_HOURS + 1)
        client.refuse_full = False                  # the backend was upgraded
        run(pub.async_publish())
        self.assertIn("daily", client.posted[-1]["weather"])

    def test_IMPL_any_other_refusal_is_not_retried(self):
        class Refuses(_Client):
            async def publish_context(self, snap):
                err = RadioServiceError("/dj/context answered 422: unknown calendar fields: x")
                err.status = 422
                raise err
        pub, _ = publisher({"temperature": 50}, {"daily": DAILY, "hourly": HOURLY}, Refuses())
        run(pub.async_publish())
        self.assertFalse(pub.status["ok"])
        self.assertIsNone(pub._legacy_until)

    def test_HA_WX_06_still_only_the_two_supported_services(self):
        import re
        src = (HERE.parent / "custom_components" / "parlorwave_radio"
               / "context_publisher.py").read_text()
        services = set(re.findall(r'async_call\(\s*"([a-z_]+)", "([a-z_]+)"', src))
        self.assertEqual(services, {("weather", "get_forecasts"), ("calendar", "get_events")})


if __name__ == "__main__":
    unittest.main()
