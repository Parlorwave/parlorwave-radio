"""TASK-A5-01 / F-01-02: what only a Home Assistant administrator may do.

Every command that stores a setting, changes the voice library, or reaches
out to an address typed on the screen carries Home Assistant's own
administrator gate (websocket_api.require_admin). Every listener command
-- playback, the station, Request Line, the news, the DJ voice choice and
every read -- stays open to any signed-in user, and that is pinned both
ways: the set of gated commands is EXACTLY the list below.

The voice upload view refuses a non-administrator (and a request with no
user at all) with 403 before it reads the recording or calls the backend.
The panel draws Speakers and Optional Services read-only for a
non-administrator, with the sentence that says who can change them.
"""

import asyncio
import re
import unittest
from pathlib import Path

from harness import FakeTransport, coordinator_of, make_hass

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio.http import VoiceSampleView

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
PANEL = (ROOT / "panel" / "parlorwave-radio-panel.js").read_text()

#: gated before this task, unchanged
EARLIER = {"broadcast_diagnostics_list", "broadcast_diagnostics_detail",
           "news_save", "context_sources_set"}
#: gated by F-01-02
NEW = {"services_save", "service_test", "writer_find", "calendar_test",
       "weather_test", "outputs_set", "voice_scope", "voice_announcement_default",
       "voice_collection_rename", "voice_collection_archive",
       "voice_collection_assign", "voice_collection_delete", "voice_shifts"}
#: v0.7.0 (Owner 12-21): turning Music Assistant library additions on or off
LIBRARY = {"music_knowledge_set"}
#: the listener's own: must stay open to every signed-in user
LISTENER = {"lyrics", "queue", "history", "voices", "station_settings",
            "station_dial", "station_live", "station_live_targets",
            "station_live_start", "station_live_stop", "mix", "mix_status",
            "request_song", "announce_request", "announce_request_status",
            "voice_preview", "voice_switch_dj", "voice_select", "voice_collection",
            "voice_collection_audio", "news_status", "news_history", "news_test",
            "services", "services_status", "outputs", "readiness"}


def setup():
    hass, entry = make_hass(FakeTransport())
    asyncio.run(integration.async_setup_entry(hass, entry))
    return hass


def gates(hass):
    out = {}
    for handler in hass.data.get("_fake_ws_commands", []):
        name = handler.ws_schema.get("type", "").split("/", 1)[-1]
        out[name] = bool(getattr(handler, "requires_admin", False))
    return out


class TheGate(unittest.TestCase):
    def test_every_new_command_is_an_administrators(self):
        g = gates(setup())
        for name in NEW:
            self.assertIn(name, g, f"{name} is not registered")
            self.assertTrue(g[name], f"{name} is open to a non-administrator")

    def test_the_gated_set_is_exactly_these(self):
        g = gates(setup())
        self.assertEqual({n for n, admin in g.items() if admin}, EARLIER | NEW | LIBRARY)

    def test_listener_commands_stay_open(self):
        g = gates(setup())
        for name in LISTENER:
            self.assertIn(name, g, f"{name} is not registered")
            self.assertFalse(g[name], f"{name} now needs an administrator")


class _Req:
    def __init__(self, hass, user):
        self.app = {"hass": hass}
        self.query = {}
        self.content_length = 10
        self._user = user
        self.read_called = False

    def get(self, key, default=None):
        return self._user if key == "hass_user" else default

    async def read(self):
        self.read_called = True
        return b"RIFF-a-take"


class TheUploadView(unittest.TestCase):
    def refuse(self, user):
        transport = FakeTransport()
        hass, entry = make_hass(transport)
        asyncio.run(integration.async_setup_entry(hass, entry))
        before = len(transport.calls)
        req = _Req(hass, user)
        resp = asyncio.run(VoiceSampleView().post(req))
        self.assertEqual(resp.status, 403)
        self.assertFalse(req.read_called, "the recording was read")
        self.assertEqual(len(transport.calls), before, "the backend was called")

    def test_a_non_administrator_is_refused(self):
        self.refuse(type("U", (), {"is_admin": False})())

    def test_no_user_is_refused(self):
        self.refuse(None)


class VoiceDomainServiceAdminGateTest(unittest.TestCase):
    """TASK-A5-01B / A5-01-F4. The five parlorwave_radio.voice_* services
    change station-wide voices, and were open to any signed-in user through
    call_service (UI, websocket, REST). They now ride Home Assistant's own
    admin service gate (helpers.service.async_register_admin_service):

      caller (call.context.user_id)        user lookup        result
      an administrator                     is_admin True      runs
      a non-administrator                  is_admin False     Unauthorized
      an id no user answers to (stale)     None               UnknownUser (Unauthorized)
      automation / script / system (None)  not looked up      runs

    Refused calls never reach the backend. The real core proves the same
    table in ha/tests_core/test_voice_services_admin_core.py; this harness
    copies the core's rule, so what it proves here is WHICH services are
    gated and that none of the five's own behaviour changed."""

    CALLS = {
        "voice_rename": {"voice_id": "custom_1", "name": "Mom"},
        "voice_delete": {"slot": "custom_1"},
        "voice_upload": {"slot": "custom_1", "authorized": True,
                         "sample_b64": "UklGRgAAAAA="},
        "voice_tuning": {"voice_id": "kokoro_bm_george", "speed": 1.05, "pause": 1.2},
        "voice_note": {"voice_id": "custom_1", "note": "calm reader"},
    }

    def setUp(self):
        from types import SimpleNamespace
        self.hass, entry = make_hass(FakeTransport())
        asyncio.run(integration.async_setup_entry(self.hass, entry))
        client = coordinator_of(self.hass, entry).client
        self.backend = []
        for name in self.CALLS:
            async def record(*a, _name=name, **k):
                self.backend.append(_name)
                return {"ok": True}
            setattr(client, name, record)
        self.hass.auth.users = {
            "admin-1": SimpleNamespace(id="admin-1", is_admin=True),
            "listener-1": SimpleNamespace(id="listener-1", is_admin=False)}

    def call(self, service, user_id):
        from homeassistant.core import Context
        return asyncio.run(self.hass.services.async_call(
            integration.DOMAIN, service, dict(self.CALLS[service]), blocking=True,
            context=Context(user_id=user_id)))

    def test_non_admin_user_attributed_call_is_refused(self):
        from homeassistant.exceptions import Unauthorized
        for service in self.CALLS:
            with self.subTest(service=service), self.assertRaises(Unauthorized):
                self.call(service, "listener-1")
        self.assertEqual(self.backend, [], "a refused call reached the backend")

    def test_unknown_user_id_fails_closed(self):
        from homeassistant.exceptions import Unauthorized, UnknownUser
        for service in self.CALLS:
            with self.subTest(service=service), self.assertRaises(UnknownUser) as cm:
                self.call(service, "ghost")
            self.assertIsInstance(cm.exception, Unauthorized)
        self.assertEqual(self.backend, [])

    def test_admin_user_attributed_call_is_allowed(self):
        for service in self.CALLS:
            self.call(service, "admin-1")
        self.assertEqual(self.backend, list(self.CALLS))

    def test_automation_context_without_user_id_is_allowed(self):
        for service in self.CALLS:
            self.call(service, None)
        self.assertEqual(self.backend, list(self.CALLS))
        self.assertEqual(self.hass.auth.lookups, [], "no user to look up, none was")

    def test_exactly_these_five_services_are_an_administrators(self):
        """announce_now and its cancel, the request, start-radio and the
        thumbs stay open: household automations and voice assistants use
        them, and they change no voice."""
        registered = self.hass.services.async_services()[integration.DOMAIN]
        gated = {name for name, fn in registered.items()
                 if getattr(fn, "requires_admin", False)}
        self.assertEqual(gated, set(self.CALLS))
        self.assertIn("announce_now", registered)


def block(start, end):
    i = PANEL.index(start)
    return PANEL[i:PANEL.index(end, i)]


class ThePanelIsReadOnlyForEveryoneElse(unittest.TestCase):
    def test_optional_services_are_held_by_one_disabled_fieldset(self):
        b = block("  _renderOptionalServices() {", "  _renderVoiceEngine(v) {")
        self.assertIn("const locked = this._srcReadOnly();", b)
        self.assertRegex(b, r'<fieldset[^>]*\$\{locked \? "disabled" : ""\}')
        # the voice engine, the writer (and with them every Test, Find and
        # pick button) are inside it; Save is not drawn when locked
        inner = b[b.index("<fieldset"):b.index("</fieldset>")]
        self.assertIn("_renderVoiceEngine", inner)
        self.assertIn("_renderWriterService", inner)
        after = b[b.index("</fieldset>"):]
        self.assertRegex(after, r'\$\{locked \? `<div class="hint">Only a Home Assistant '
                                r'administrator can change this\.</div>` : `')
        self.assertLess(after.index("locked ?"), after.index('id="svc-save"'))

    def test_the_speaker_picker_is_locked(self):
        b = block("  _renderSpeakerPicker(fallbackRows) {", "  /* CAPABILITY")
        self.assertIn("const locked = this._srcReadOnly();", b)
        self.assertRegex(b, r'data-spk="[^"]*"\s*\n\s*\$\{[^}]*\} \$\{locked \? "disabled" : ""\}')
        self.assertIn('${locked ? "" : `<button id="spk-save"', b)

    def test_the_admin_gates_error_reads_as_a_sentence(self):
        b = block("  async _ws(type, extra) {", "  _nowUri() {")
        self.assertIn('err.code === "unauthorized"', b)
        self.assertIn("Only a Home Assistant administrator can change this.", b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
