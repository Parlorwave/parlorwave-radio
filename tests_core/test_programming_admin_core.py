"""Programming Calendar E6 on a REAL core (OD-A6-01, PC-ACC-41 first half,
PC-ACC-42): parlorwave_radio.programming_save_policy / _cancel / _suspend
exist only while the add-on says its calendar is on, and Home Assistant's own
users and service layer decide who may call them -- an administrator or an
automation (no user), never a plain user, and an id nobody answers to fails
closed. Refused calls never reach the add-on. Invented names only."""

import pytest
import voluptuous as vol
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized, UnknownUser
from pytest_homeassistant_custom_component.common import MockUser

from test_announce_now_core import _install
from test_smoke import DOMAIN

SERVICES = ("programming_save_policy", "programming_cancel", "programming_suspend")
CALLS = {
    "programming_save_policy": {"subject": "Qorvel Band", "mode": "cadence", "every_n": 3,
                                "date_end": "2026-12-24", "all_stations": True, "confirm": True},
    "programming_cancel": {"policy_id": "pc_0001", "confirm": True},
    "programming_suspend": {"target": "*", "hours": 6, "confirm": True},
}


async def _call(hass, service, user_id):
    return await hass.services.async_call(DOMAIN, service, dict(CALLS[service]),
                                          blocking=True, return_response=True,
                                          context=Context(user_id=user_id))


async def test_absent_while_the_calendar_is_off(hass, backend):
    await _install(hass)
    for service in SERVICES:
        assert not hass.services.has_service(DOMAIN, service)


async def test_a_non_administrator_is_refused_before_the_add_on(hass, backend):
    backend.programming_enabled = True
    await _install(hass)
    listener = MockUser().add_to_hass(hass)      # no group: not an administrator
    assert not listener.is_admin
    for service in SERVICES:
        with pytest.raises(Unauthorized):
            await _call(hass, service, listener.id)
    assert backend.programming_posts == []


async def test_a_user_id_nobody_answers_to_fails_closed(hass, backend):
    backend.programming_enabled = True
    await _install(hass)
    for service in SERVICES:
        with pytest.raises(UnknownUser):
            await _call(hass, service, "0123456789abcdef0123456789abcdef")
    assert backend.programming_posts == []


async def test_an_administrator_runs_as_ha_admin(hass, backend, hass_admin_user):
    backend.programming_enabled = True
    await _install(hass)
    for service in SERVICES:
        out = await _call(hass, service, hass_admin_user.id)
        assert out["ok"] is True
    assert [b["caller_source"] for _p, b in backend.programming_posts] == ["ha_admin"] * 3


async def test_PC_ACC_41_an_automation_context_saves_a_policy(hass, backend):
    backend.programming_enabled = True
    await _install(hass)
    out = await _call(hass, "programming_save_policy", None)
    assert out["stored"] is True
    path, body = backend.programming_posts[-1]
    assert (path, body["caller_source"], body["subject"], body["all_stations"]) == (
        "/programming/policy", "ha_automation", "Qorvel Band", True)     # Owner Q3: the scope, relayed


async def test_the_schema_is_enforced_by_the_core(hass, backend, hass_admin_user):
    backend.programming_enabled = True
    await _install(hass)
    for bad in ({"subject": "Qorvel Band", "mode": "loud"},
                {"subject": "Qorvel Band", "mode": "cadence", "every_n": 40},
                {"mode": "cadence"}):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, "programming_save_policy", bad,
                                           blocking=True, context=Context(user_id=hass_admin_user.id))
    assert backend.programming_posts == []


async def test_owner_q1_a_missing_confirm_is_false_at_the_core_schema(hass, backend, hass_admin_user):
    """E6 review m-1: in a real core, a save or cancel that omits confirm
    reaches the add-on with confirm False and stores nothing (a schema
    default of True would fail here). Owner 12-01: so does a rest."""
    backend.programming_enabled = True
    await _install(hass)
    for service, data in (("programming_save_policy",
                           {"subject": "Qorvel Band", "mode": "cadence", "every_n": 3,
                            "all_stations": True}),
                          ("programming_cancel", {"policy_id": "pc_0001"}),
                          ("programming_suspend", {"target": "*", "hours": 6})):
        out = await hass.services.async_call(DOMAIN, service, dict(data), blocking=True,
                                             return_response=True,
                                             context=Context(user_id=hass_admin_user.id))
        assert out["stored"] is False
        assert backend.programming_posts[-1][1]["confirm"] is False


async def test_a_string_false_never_becomes_true(hass, backend, hass_admin_user):
    """E6 review m-1: cv.boolean reads "false" as False; vol.Coerce(bool)
    would read it as True and store a global policy or a confirmed change."""
    backend.programming_enabled = True
    await _install(hass)
    for field in ("confirm", "all_stations"):
        data = {"subject": "Qorvel Band", "mode": "cadence", "every_n": 3,
                "all_stations": True, "confirm": True, field: "false"}
        await hass.services.async_call(DOMAIN, "programming_save_policy", data, blocking=True,
                                       return_response=True,
                                       context=Context(user_id=hass_admin_user.id))
        assert backend.programming_posts[-1][1][field] is False
