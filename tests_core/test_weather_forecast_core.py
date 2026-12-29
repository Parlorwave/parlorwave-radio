"""Weather Intelligence V1 on a REAL Home Assistant core: the publisher asks
the real weather.get_forecasts service for exactly the forecast types the
entity declares (supported_features), and the snapshot carries the entity's
own temperature unit and the daily / hourly / twice-daily rows the real
service returns. Home Assistant's own demo weather platform is the provider:
it implements all three forecast types. Nothing reaches a network."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from homeassistant.const import Platform
from homeassistant.setup import async_setup_component

from custom_components.parlorwave_radio import context_facts
from custom_components.parlorwave_radio.context_publisher import ContextPublisher

#: Home Assistant's demo integration leaves its own entity-platform polling
#: timers behind (its legacy platforms); they are the provider's, not ours.
pytestmark = pytest.mark.parametrize("expected_lingering_timers", [True])


class _Client:
    def __init__(self):
        self.posted = []

    async def publish_context(self, snap):
        self.posted.append(snap)

    async def publish_announcements(self, observed):
        return None


@pytest.fixture
def weather_only_demo():
    """The demo integration with its weather platform alone, for the whole
    test INCLUDING teardown (set up before `hass`, so it is torn down after)."""
    with patch("homeassistant.components.demo.COMPONENTS_WITH_CONFIG_ENTRY_DEMO_PLATFORM",
               [Platform.WEATHER]):
        yield


async def _demo_weather(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "demo", {"demo": {}})
    await hass.async_block_till_done()
    return sorted(hass.states.async_entity_ids("weather"))


async def _unload_demo(hass):
    """Unload it while only its weather platform is patched in (the harness's
    own teardown would ask the unpatched list to unload)."""
    for entry in hass.config_entries.async_entries("demo"):
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_the_real_service_feeds_every_declared_forecast_type(weather_only_demo, hass):
    entities = await _demo_weather(hass)
    assert entities, "the demo weather platform set up no entity"
    checked = 0
    for entity_id in entities:
        state = hass.states.get(entity_id)
        features = int(state.attributes.get("supported_features") or 0)
        kinds = ContextPublisher._forecast_kinds(dict(state.attributes))
        entry = SimpleNamespace(options={"weather_entity": entity_id})
        client = _Client()
        pub = ContextPublisher(hass, entry, client, SimpleNamespace())
        await pub.async_publish()
        assert pub.status["ok"] is True, pub.status
        w = client.posted[-1]["weather"]
        assert w["temperature_unit"] in ("F", "C")
        print("EVIDENCE", entity_id, "features", features, "types", sorted(kinds), "unit",
              w["temperature_unit"], {k: len(w.get(k) or []) for k in ("daily", "hourly", "twice_daily")})
        assert pub.status["weather"]["forecast"]["types"] == sorted(kinds)
        if features & 1:
            assert w.get("daily"), (entity_id, "daily declared but not sent")
            assert len(w["daily"]) <= context_facts.MAX_DAILY
            assert "forecast_high" in w
        if features & 2:
            assert w.get("hourly"), (entity_id, "hourly declared but not sent")
        if features & 4:
            assert w.get("twice_daily"), (entity_id, "twice-daily declared but not sent")
            assert all(isinstance(r["is_daytime"], bool) for r in w["twice_daily"])
        if features & 7:
            assert "forecast_fetched_at" in w
        checked += 1
    assert checked == len(entities)
    await _unload_demo(hass)


async def test_the_legacy_shape_from_the_real_service_is_alpha5(weather_only_demo, hass):
    entities = await _demo_weather(hass)
    entry = SimpleNamespace(options={"weather_entity": entities[0]})
    client = _Client()
    pub = ContextPublisher(hass, entry, client, SimpleNamespace())
    await pub.build()
    snap = context_facts.build_snapshot(**pub._last_inputs, legacy_weather=True)
    assert set(snap["weather"]) <= {"condition", "observed_at", "temperature",
                                    "forecast_high", "forecast_low", "hourly"}
    await _unload_demo(hass)
