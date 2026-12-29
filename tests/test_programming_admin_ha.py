"""Programming Calendar E6, the administrator's doors (OD-A6-01, PC-5,
PC-ACC-41 first half, PC-ACC-42): parlorwave_radio.programming_save_policy /
programming_cancel / programming_suspend.

  * They exist only while the backend says its calendar is on (GET
    /programming/admin "enabled": true). Off, or an older backend with no
    such route, or one that cannot be asked: none is registered, and the
    administrator's services are exactly the five voice services, as before.
  * Home Assistant's own admin service gate decides who may call them:

      caller (call.context.user_id)        result                     caller_source
      an administrator                     runs                       ha_admin
      a non-administrator                  Unauthorized               (backend never asked)
      an id no user answers to             UnknownUser (fails closed) (backend never asked)
      no user: an automation, a script     runs                       ha_automation

  * PC-ACC-41: programming_save_policy with no user succeeds as an
    automation, while the same no-user context through the mix door is a
    room voice, and its standing request is refused admin_required.
  * A backend refusal ({ok: false}) is an error with the backend's sentence;
    without confirm the answer is the proposal, relayed as it is.
  * Unload removes them.

This harness copies the core's admin rule; ha/tests_core/
test_programming_admin_core.py proves the same table on a real core.
Invented names only."""

import ast
import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace

from harness import BACKEND_SRC, CROSS_REPO, FakeResponse, FakeTransport, make_hass

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio.const import DOMAIN, PROGRAMMING_SERVICES

VOICE = {"voice_rename", "voice_delete", "voice_note", "voice_tuning", "voice_upload"}
POLICY = {"subject": "Qorvel Band", "mode": "cadence", "every_n": 3,
          "date_start": "2026-12-01", "date_end": "2026-12-24"}


class ProgrammingTransport(FakeTransport):
    """The backend with (or without) the calendar's admin doors."""

    def __init__(self, enabled=True, refuse=None, status_fails=False, **kw):
        super().__init__(**kw)
        self.enabled = enabled
        self.refuse = refuse
        self.status_fails = status_fails
        self.bodies: list[tuple[str, dict]] = []

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/programming/admin":
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            if self.status_fails:
                return FakeResponse(404, {"detail": "Not Found"})
            return FakeResponse(200, {"ok": True, "enabled": self.enabled,
                                      "services": sorted(PROGRAMMING_SERVICES)
                                      if self.enabled else []})
        if path.startswith("/programming/"):
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            self.bodies.append((path, dict(json or {})))
            if self.refuse:
                return FakeResponse(200, {"ok": False, "reason": self.refuse,
                                          "message": "That policy can't be kept as stated."})
            stored = bool((json or {}).get("confirm"))
            return FakeResponse(200, {"ok": True, "reason": None, "stored": stored,
                                      "read_back": "a read-back", "policy": {"id": "pc_0001"}})
        if path == "/mix":
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            self.bodies.append((path, dict(json or {})))
            admin = bool((json or {}).get("caller_is_admin"))
            return FakeResponse(200, {"handled": True, "ok": admin,
                                      "reason": None if admin else "admin_required",
                                      "reply": "Only a Home Assistant administrator can set "
                                               "up standing programming."})
        return await super().request(method, url, json=json, headers=headers, timeout=timeout)


def setup(**kw):
    t = ProgrammingTransport(**kw)
    hass, entry = make_hass(t)
    asyncio.run(integration.async_setup_entry(hass, entry))
    hass.auth.users = {"admin-1": SimpleNamespace(id="admin-1", is_admin=True),
                       "listener-1": SimpleNamespace(id="listener-1", is_admin=False)}
    return hass, entry, t


def call(hass, service, data, user_id):
    from homeassistant.core import Context
    return asyncio.run(hass.services.async_call(
        DOMAIN, service, dict(data), blocking=True, return_response=True,
        context=Context(user_id=user_id)))


def registered(hass):
    return hass.services.async_services().get(DOMAIN, {})


def gated(hass):
    return {n for n, fn in registered(hass).items() if getattr(fn, "requires_admin", False)}


CALLS = {"programming_save_policy": (dict(POLICY, confirm=True), "/programming/policy"),
         "programming_cancel": ({"policy_id": "pc_0001", "confirm": True},
                                "/programming/policy/cancel"),
         "programming_suspend": ({"target": "*", "hours": 6, "confirm": True},
                                 "/programming/suspend")}


class OnlyWhileTheCalendarIsOn(unittest.TestCase):

    def test_off_none_is_registered_and_the_admin_set_is_the_voice_five(self):
        for kw in ({"enabled": False}, {"status_fails": True}):
            with self.subTest(**kw):
                hass, _e, t = setup(**kw)
                for s in PROGRAMMING_SERVICES:
                    self.assertNotIn(s, registered(hass))
                self.assertEqual(gated(hass), VOICE)
                self.assertEqual(t.bodies, [])

    def test_the_harness_default_backend_is_off(self):
        """An answer without "enabled": true (an older backend's catch-all)
        is off: fails closed."""
        hass, entry = make_hass(FakeTransport())
        asyncio.run(integration.async_setup_entry(hass, entry))
        self.assertEqual(gated(hass), VOICE)

    def test_on_the_three_are_an_administrators_too(self):
        hass, _e, _t = setup()
        self.assertEqual(gated(hass), VOICE | set(PROGRAMMING_SERVICES))

    def test_unload_removes_them(self):
        hass, entry, _t = setup()
        self.assertTrue(asyncio.run(integration.async_unload_entry(hass, entry)))
        for s in PROGRAMMING_SERVICES:
            self.assertNotIn(s, registered(hass))


class TheAdminGate(unittest.TestCase):
    """PC-ACC-42, and the table above."""

    def test_a_non_administrator_is_refused_before_the_backend(self):
        from homeassistant.exceptions import Unauthorized
        hass, _e, t = setup()
        for service, (data, _path) in CALLS.items():
            with self.subTest(service=service), self.assertRaises(Unauthorized):
                call(hass, service, data, "listener-1")
        self.assertEqual(t.bodies, [], "a refused call reached the backend")

    def test_an_unknown_user_fails_closed(self):
        from homeassistant.exceptions import Unauthorized, UnknownUser
        hass, _e, t = setup()
        for service, (data, _path) in CALLS.items():
            with self.subTest(service=service), self.assertRaises(UnknownUser) as cm:
                call(hass, service, data, "ghost")
            self.assertIsInstance(cm.exception, Unauthorized)
        self.assertEqual(t.bodies, [])

    def test_an_administrator_runs_as_ha_admin(self):
        hass, _e, t = setup()
        for service, (data, path) in CALLS.items():
            with self.subTest(service=service):
                out = call(hass, service, data, "admin-1")
                self.assertTrue(out["ok"])
                self.assertEqual(t.bodies[-1][0], path)
                self.assertEqual(t.bodies[-1][1]["caller_source"], "ha_admin")

    def test_PC_ACC_41_an_automation_saves_and_a_room_voice_is_refused(self):
        hass, _e, t = setup()
        out = call(hass, "programming_save_policy", dict(POLICY, confirm=True), None)
        self.assertTrue(out["stored"])
        path, body = t.bodies[-1]
        self.assertEqual((path, body["caller_source"], body["confirm"]),
                         ("/programming/policy", "ha_automation", True))
        self.assertEqual({k: body[k] for k in POLICY}, POLICY)
        self.assertEqual(hass.auth.lookups, [], "no user to look up, none was")
        said = call(hass, "mix", {"text": "Every morning play more Qorvel Band"}, None)
        self.assertEqual((said.get("ok"), said.get("reason")), (False, "admin_required"))
        path, body = t.bodies[-1]
        self.assertEqual((path, body["caller_is_admin"], body["caller_source"]),
                         ("/mix", False, "assist_unattributed"))


class WhatTheyRelay(unittest.TestCase):

    def test_without_confirm_it_is_only_a_proposal(self):
        hass, _e, t = setup()
        out = call(hass, "programming_save_policy", POLICY, None)
        self.assertFalse(out["stored"])
        self.assertIs(t.bodies[-1][1]["confirm"], False)
        out = call(hass, "programming_cancel", {"policy_id": "pc_0001"}, None)
        self.assertFalse(out["stored"])

    def test_owner_q1_an_explicit_false_is_only_a_proposal_too(self):
        """Owner Q1 (11-30): `confirm: false` never authorizes the change; it
        reaches the backend as false, which answers with the proposal."""
        hass, _e, t = setup()
        out = call(hass, "programming_save_policy", dict(POLICY, confirm=False), None)
        self.assertFalse(out["stored"])
        self.assertIs(t.bodies[-1][1]["confirm"], False)
        out = call(hass, "programming_cancel", {"policy_id": "pc_0001", "confirm": False}, None)
        self.assertFalse(out["stored"])
        self.assertIs(t.bodies[-1][1]["confirm"], False)

    def test_owner_q3_a_named_speaker_is_relayed_for_the_backend_to_bind(self):
        """Owner Q3 (11-30): the speaker an automation names goes to the
        backend, which binds the policy to its station (or refuses)."""
        hass, _e, t = setup()
        call(hass, "programming_save_policy",
             dict(POLICY, player="media_player.brindle_one", confirm=True), None)
        self.assertEqual(t.bodies[-1][1]["player"], "media_player.brindle_one")
        call(hass, "programming_save_policy", dict(POLICY, confirm=True), None)
        self.assertNotIn("player", t.bodies[-1][1])

    def test_owner_q3_all_stations_is_relayed_as_the_explicit_global_scope(self):
        """Owner Q3 (11-30): `all_stations: true` is how an administrator makes
        a policy global; it reaches the backend as a boolean, and an
        automation that names no scope sends none (the backend refuses it)."""
        hass, _e, t = setup()
        call(hass, "programming_save_policy", dict(POLICY, all_stations=True, confirm=True), None)
        self.assertIs(t.bodies[-1][1]["all_stations"], True)
        call(hass, "programming_save_policy", dict(POLICY, confirm=True), None)
        self.assertNotIn("all_stations", t.bodies[-1][1])

    def test_a_backend_refusal_is_an_error_with_its_sentence(self):
        from homeassistant.exceptions import HomeAssistantError
        hass, _e, _t = setup(refuse="capacity")
        with self.assertRaises(HomeAssistantError) as cm:
            call(hass, "programming_save_policy", dict(POLICY, confirm=True), None)
        self.assertIn("can't be kept as stated", str(cm.exception))

    def test_only_the_policy_fields_are_sent(self):
        hass, _e, t = setup()
        call(hass, "programming_save_policy", dict(POLICY, confirm=True, extra="x"), None)
        self.assertNotIn("extra", t.bodies[-1][1])



class TheSchemaItself(unittest.TestCase):
    """E6 review m-1, the stdlib half: Home Assistant's own service schema is
    where a missing `confirm` becomes a value in a real core. confirm
    defaults to False and is cv.boolean on save and cancel; all_stations is
    cv.boolean (a string "false" can never become True). The real-core file
    (ha/tests_core/test_programming_admin_core.py) proves it on a real core."""

    def test_confirm_defaults_false_and_both_flags_are_cv_boolean(self):
        src = Path(integration.__file__).read_text()
        start = src.index("async def _register_programming_services")
        block = src[start:src.index("\ndef _register_websocket", start)]
        # save, cancel and (Owner 12-01) suspend
        self.assertEqual(block.count('vol.Optional("confirm", default=False): cv.boolean'), 3)
        self.assertIn('vol.Optional("all_stations"): cv.boolean', block)
        self.assertNotIn("Coerce(bool)", block)
        self.assertNotIn("default=True", block)


@unittest.skipUnless(BACKEND_SRC is not None, CROSS_REPO)
class TheBackendContract(unittest.TestCase):
    """E6 review m-5: pydantic drops unknown fields silently, so every field
    the integration relays must be in the backend's request model."""

    def model(self, name):
        tree = ast.parse((BACKEND_SRC / "app.py").read_text())
        cls = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == name)
        return {s.target.id for s in cls.body if isinstance(s, ast.AnnAssign)}

    def test_every_relayed_field_is_in_the_backends_request_model(self):
        self.assertEqual(set(integration.PROGRAMMING_POLICY_FIELDS) | {"confirm", "caller_source"},
                         self.model("ProgrammingPolicyBody"))
        self.assertEqual(self.model("ProgrammingCancelBody"),
                         {"policy_id", "confirm", "caller_source"})
        self.assertEqual(self.model("ProgrammingSuspendBody"),
                         {"target", "until", "hours", "confirm", "caller_source"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
