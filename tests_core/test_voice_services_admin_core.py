"""TASK-A5-01B / A5-01-F4 on a REAL core: the five parlorwave_radio.voice_*
services are an administrator's when a PERSON calls them, and still run for
an automation, a script or Home Assistant itself (no user on the context).

Home Assistant's own users (an administrator, a plain non-administrator) and
its own service layer decide; the stdlib harness only copies the rule.
Refused calls never reach the add-on."""

import base64

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized, UnknownUser
from pytest_homeassistant_custom_component.common import MockUser

from test_announce_now_core import _install
from test_smoke import DOMAIN

CALLS = {
    "voice_rename": {"voice_id": "custom_1", "name": "Mom"},
    "voice_delete": {"slot": "custom_1"},
    "voice_upload": {"slot": "custom_1", "authorized": True,
                     "sample_b64": base64.b64encode(b"RIFF" + b"\0" * 64).decode()},
    "voice_tuning": {"voice_id": "kokoro_bm_george", "speed": 1.05, "pause": 1.2},
    "voice_note": {"voice_id": "custom_1", "note": "calm reader"},
}


#: what each service asks of the add-on (the shelf's own GET refreshes aside)
WRITES = [("POST", "/voices/custom_1/rename"), ("DELETE", "/voices/custom/custom_1"),
          ("POST", "/voices/custom/custom_1/sample"),
          ("POST", "/voices/kokoro_bm_george/tuning"), ("POST", "/voices/custom_1/note")]


def voice_writes(backend, since):
    return [c for c in backend.calls[since:]
            if c[1].startswith("/voices") and c[0] != "GET"]


async def _call(hass, service, user_id):
    await hass.services.async_call(DOMAIN, service, dict(CALLS[service]),
                                   blocking=True, context=Context(user_id=user_id))


async def test_a_non_administrator_is_refused_before_the_add_on(hass, backend):
    await _install(hass)
    listener = MockUser().add_to_hass(hass)      # no group: not an administrator
    assert not listener.is_admin
    since = len(backend.calls)
    for service in CALLS:
        with pytest.raises(Unauthorized):
            await _call(hass, service, listener.id)
    assert voice_writes(backend, since) == []


async def test_a_user_id_nobody_answers_to_fails_closed(hass, backend):
    await _install(hass)
    since = len(backend.calls)
    for service in CALLS:
        with pytest.raises(UnknownUser):
            await _call(hass, service, "0123456789abcdef0123456789abcdef")
    assert voice_writes(backend, since) == []


async def test_an_administrator_is_allowed(hass, backend, hass_admin_user):
    await _install(hass)
    assert hass_admin_user.is_admin
    since = len(backend.calls)
    for service in CALLS:
        await _call(hass, service, hass_admin_user.id)
    assert [(m, p.split("?")[0]) for m, p in voice_writes(backend, since)] == WRITES


async def test_an_automation_context_is_allowed(hass, backend):
    await _install(hass)
    since = len(backend.calls)
    for service in CALLS:
        await _call(hass, service, None)
    assert [(m, p.split("?")[0]) for m, p in voice_writes(backend, since)] == WRITES


async def test_listener_services_stay_open_to_a_non_administrator(hass, backend):
    await _install(hass)
    listener = MockUser().add_to_hass(hass)      # no group: not an administrator
    out = await hass.services.async_call(
        DOMAIN, "announce_now", {"text": "Dinner is ready."}, blocking=True,
        return_response=True, context=Context(user_id=listener.id))
    assert out["state"] == "requested"
