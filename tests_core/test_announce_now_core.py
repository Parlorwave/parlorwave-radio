"""ANNOUNCE NOW on a REAL core: the service's schema, its optional response
and its refusals, through Home Assistant's own service layer (the stdlib
harness applies no schema and has no response plumbing)."""

import pytest
import voluptuous as vol
from homeassistant.config_entries import SOURCE_HASSIO
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from test_smoke import DOMAIN, announcement


async def _install(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_HASSIO}, data=announcement())
    await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()


async def test_the_service_answers_the_request(hass, backend):
    await _install(hass)
    out = await hass.services.async_call(
        DOMAIN, "announce_now", {"text": "The back door is open."},
        blocking=True, return_response=True)
    assert out == {"id": "now_c0ffee", "state": "requested", "priority": "normal"}
    assert backend.now_posts == [{"text": "The back door is open.", "priority": "normal"}]


async def test_the_schema_is_enforced_by_the_core(hass, backend):
    await _install(hass)
    for bad in ({"text": "Hi.", "priority": "loud"}, {"text": "x" * 241}, {"text": ""}):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, "announce_now", bad, blocking=True)
    assert backend.now_posts == []


async def test_switched_off_is_a_sentence(hass, backend):
    await _install(hass)
    backend.now_refuse = "disabled"
    with pytest.raises(HomeAssistantError, match="Announce now is switched off"):
        await hass.services.async_call(DOMAIN, "announce_now", {"text": "Hi."}, blocking=True)


async def test_a_paused_dj_speaker_is_the_callers_to_correct(hass, backend):
    # Lab #455 N2: a refusal is a ServiceValidationError on the real core (a REST
    # caller gets 400, not 500), with the refusal's own sentence
    await _install(hass)
    backend.now_refuse = "dj_speaker_not_playing"
    with pytest.raises(ServiceValidationError, match="never sent to another speaker"):
        await hass.services.async_call(DOMAIN, "announce_now", {"text": "Hi."}, blocking=True)


async def test_the_switch_exists(hass, backend):
    await _install(hass)
    states = [s.entity_id for s in hass.states.async_all("switch")]
    assert any(e.endswith("announce_now") for e in states), states
