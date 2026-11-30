"""Custom Voice Reliability V1 on the Home Assistant side: the Lab's 9d42589
(2026-10-10), hand-ported onto the Alpha 5 line (owner decision R-3, 11-18).

A voice the owner just created is in the Booth's LIVE library at once, but
the Voice select entity's options are the coordinator's cached shelf. Pinned
here, one class per port step (40-gap-vs-alpha5):

  4  (6/7) the voice_upload and voice_delete services refresh the shelf; a
     degraded answer carries each slot's has_sample only -- a new name,
     scope or voice in the same answer is kept
  5  (5a/5c) the Booth chooses the DJ voice BY ID through websocket
     voice_select (/voices/select, the one writer); a refusal comes back in
     the backend's words; a selection whose voice now holds another
     recording can be chosen again in one press
  6  (8a/8b) a structured 5xx ({"code", "message"}) reaches the panel as the
     backend's sentence; the client waits longer than the backend's speech
     check, so the answer shown is the one the backend gave
"""

import asyncio
import base64
import re
import unittest
from pathlib import Path

from harness import (BACKEND_SRC, CROSS_REPO, FakeResponse, FakeTransport,
                     coordinator_of, make_hass)
from test_custom_voice_enrollment import _Binary, _Conn

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio import api
from custom_components.parlorwave_radio.select import VoiceSelect

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
PANEL = (ROOT / "panel" / "parlorwave-radio-panel.js").read_text()


def run_ws(hass, name, msg=None):
    wanted = f"parlorwave_radio/{name}"
    for handler in hass.data.get("_fake_ws_commands", []):
        if handler.ws_schema.get("type") == wanted:
            conn = _Conn()
            asyncio.run(handler(hass, conn, {"id": 1, "type": wanted, **(msg or {})}))
            return conn
    raise AssertionError(f"{wanted} is not registered")


class ShelfBackend(FakeTransport):
    """A backend whose shelf a create changes, whose select may refuse in its
    own words, and whose library may answer degraded. Invented names only."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.customs = [{"voice_id": "custom_1", "name": "Custom 1",
                         "has_sample": False, "scope": "dj"}]
        self.selected = "lewis"
        self.degraded = False
        self.select_refusal = None
        self.timeouts = {}

    def library(self):
        customs = [dict(c, has_sample=None) if self.degraded else dict(c)
                   for c in self.customs]
        return {"ok": not self.degraded,
                "kokoro": [{"voice_id": "lewis", "name": "Lewis",
                            "available": True, "scope": "dj"}],
                "customs": customs, "home_assistant": [], "current": None,
                "cloning": {"configured": True, "available": True, "reason": ""},
                "selected": {"voice_id": self.selected},
                "dj": {"voice_id": self.selected, "in_force": True}}

    async def request(self, method, url, json=None, headers=None, timeout=None,
                      data=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        self.timeouts[path] = timeout
        if path == "/voices/library":
            self.calls.append({"method": method, "path": path})
            return FakeResponse(200, self.library())
        if path in ("/voices/select", "/voices/switch-dj"):
            self.calls.append({"method": method, "path": path, "json": json})
            if self.select_refusal:
                return FakeResponse(*self.select_refusal)
            self.selected = (json or {}).get("voice_id") or self.selected
            return FakeResponse(200, {"ok": True, "voice_id": self.selected,
                                      "changed": True})
        if path.startswith("/voices/custom/"):
            self.calls.append({"method": method, "path": path})
            if data is not None:            # the binary upload route
                return _Binary(200, {"ok": True, "voice_id": "custom_1"})
            return FakeResponse(200, {"ok": True, "voice_id": "custom_1"})
        return await super().request(method, url, json=json, headers=headers,
                                     timeout=timeout)


def setup(backend=None):
    backend = backend or ShelfBackend()
    hass, entry = make_hass(backend)
    asyncio.run(integration.async_setup_entry(hass, entry))
    c = coordinator_of(hass, entry)
    asyncio.run(c.async_refresh())
    return hass, entry, backend, c


def options(c, entry):
    return VoiceSelect(c, entry.entry_id).options


def invalidations(c):
    seen = []
    real = c.invalidate_voice_library
    c.invalidate_voice_library = lambda: (seen.append(True), real())
    return seen


# --- 4. (6/7) the shelf is never stale behind a write or a degraded answer ---------

class ServicesInvalidateTheShelf(unittest.TestCase):
    def test_upload_and_delete(self):
        hass, entry, backend, c = setup()
        seen = invalidations(c)
        asyncio.run(hass.services.async_call(
            "parlorwave_radio", "voice_upload",
            {"slot": "custom_1", "authorized": True,
             "sample_b64": base64.b64encode(b"RIFF" + b"\0" * 64).decode()},
            blocking=True))
        asyncio.run(hass.services.async_call(
            "parlorwave_radio", "voice_delete", {"slot": "custom_1"},
            blocking=True))
        self.assertEqual(seen, [True, True])

    def test_a_voice_uploaded_by_the_service_is_in_the_select_at_once(self):
        hass, entry, backend, c = setup()
        self.assertNotIn("Harbour Voice", options(c, entry))
        backend.customs = [{"voice_id": "custom_1", "name": "Harbour Voice",
                            "has_sample": True, "scope": "dj"}]
        asyncio.run(hass.services.async_call(
            "parlorwave_radio", "voice_upload",
            {"slot": "custom_1", "authorized": True,
             "sample_b64": base64.b64encode(b"RIFF" + b"\0" * 64).decode()},
            blocking=True))
        asyncio.run(c.async_refresh())
        self.assertIn("Harbour Voice", options(c, entry))


class DegradedCarriesHasSampleOnly(unittest.TestCase):
    def test_a_new_name_survives_a_degraded_answer(self):
        hass, entry, backend, c = setup()
        backend.customs = [{"voice_id": "custom_1", "name": "Custom 1",
                            "has_sample": True, "scope": "dj"}]
        c.invalidate_voice_library()
        asyncio.run(c.async_refresh())
        # renamed while the engine blinks: the answer is degraded
        backend.customs[0]["name"] = "Harbour Voice"
        backend.degraded = True
        c.invalidate_voice_library()
        asyncio.run(c.async_refresh())
        lib = c.data["voice_library"]
        self.assertEqual(lib["customs"][0]["name"], "Harbour Voice")
        self.assertIs(lib["customs"][0]["has_sample"], True)   # the engine fact carried
        self.assertIn("Harbour Voice", options(c, entry))

    def test_a_voice_created_during_a_degraded_answer_is_not_hidden(self):
        hass, entry, backend, c = setup()
        backend.customs.append({"voice_id": "custom_2", "name": "Lantern Voice",
                                "has_sample": True, "scope": "dj"})
        backend.degraded = True
        c.invalidate_voice_library()
        asyncio.run(c.async_refresh())
        ids = [v["voice_id"] for v in c.data["voice_library"]["customs"]]
        self.assertEqual(ids, ["custom_1", "custom_2"])



# --- 5. (5a/5c) choose by id ----------------------------------------------------

class ChooseById(unittest.TestCase):
    def test_a_just_created_voice_is_chosen_by_id_before_the_cache_knows_it(self):
        hass, entry, backend, c = setup()
        backend.customs = [{"voice_id": "custom_1", "name": "Harbour Voice",
                            "has_sample": True, "scope": "dj"}]
        self.assertNotIn("Harbour Voice", options(c, entry))      # the cache lags
        seen = invalidations(c)
        conn = run_ws(hass, "voice_select", {"voice_id": "custom_1"})
        self.assertIsNone(conn.error)
        self.assertEqual(backend.selected, "custom_1")
        self.assertEqual([x["json"] for x in backend.calls
                          if x["path"] == "/voices/select"], [{"voice_id": "custom_1"}])
        self.assertEqual(seen, [True])
        self.assertIn("Harbour Voice", options(c, entry))

    def test_a_refusal_comes_back_in_the_backends_words(self):
        hass, entry, backend, c = setup()
        backend.select_refusal = (422, {"detail": {
            "code": "voice_cannot_speak",
            "message": "Harbour Voice was not made the DJ: its speech service "
                       "failed when asked to speak. The DJ is unchanged."}})
        conn = run_ws(hass, "voice_select", {"voice_id": "custom_1"})
        self.assertEqual(conn.error[0], "backend")
        self.assertIn("The DJ is unchanged", conn.error[1])
        self.assertEqual(backend.selected, "lewis")

    def test_the_id_is_bounded(self):
        hass, entry, backend, c = setup()
        for handler in hass.data.get("_fake_ws_commands", []):
            if handler.ws_schema.get("type") == "parlorwave_radio/voice_select":
                schema = handler.ws_schema
        self.assertIn("voice_id", [str(k) for k in schema])


class PanelChoosesById(unittest.TestCase):
    def _method(self, name):
        body = PANEL[PANEL.index(f"  async {name}("):]
        return body[:body.index("\n  }\n")]

    def test_use_this_voice_chooses_by_id_and_keeps_the_done_screen_when_refused(self):
        use = self._method("_useVoice")
        self.assertIn("this._chooseVoice(voiceId", use)
        self.assertIn("c.useError", use)
        self.assertNotIn("attributes.options", use)
        self.assertNotIn("Almost there", PANEL)
        choose = self._method("_chooseVoice")
        self.assertIn('this._ws("parlorwave_radio/voice_select", { voice_id: voiceId })', choose)

    def test_the_radio_and_the_done_button_never_carry_a_name(self):
        self.assertNotIn('data-vpick="${this._esc(name)}"', PANEL)
        self.assertIn('data-vpick="${this._esc(v.voice_id)}"', PANEL)
        self.assertNotIn('data-vuse="${this._esc(c.done.name)}"', PANEL)
        self.assertIn('data-vuse="${this._esc(c.done.voice_id)}"', PANEL)
        self.assertIn("this._chooseVoice(r.dataset.vpick)", PANEL)
        self.assertNotIn("this._select(this._voice, r.dataset.vpick)", PANEL)

    def test_a_replaced_recording_can_be_chosen_again_in_one_press(self):
        standin = PANEL[PANEL.index("  _djStandIn(dj) {"):]
        standin = standin[:standin.index("\n  }\n")]
        self.assertIn('dj.reason === "voice_identity_changed"', standin)
        self.assertIn("data-vreselect", standin)
        self.assertIn("this._chooseVoice(b.dataset.vreselect)", PANEL)


# --- 6. (8a/8b) the client tells the truth -----------------------------------------

class StructuredServerErrors(unittest.TestCase):
    def test_5xx_detail_is_the_error(self):
        _hass, _entry, backend, c = setup()
        backend.select_refusal = (503, {"detail": {
            "code": "voice_engine_unavailable", "message": "Set the voice engine up first."}})
        with self.assertRaises(api.VoiceEngineError) as ctx:
            asyncio.run(c.client.voices_select("custom_1"))
        self.assertEqual((str(ctx.exception), ctx.exception.code, ctx.exception.status),
                         ("Set the voice engine up first.", "voice_engine_unavailable", 503))

    def test_a_502_voice_engine_failed_says_why_over_the_websocket(self):
        hass, _entry, backend, _c = setup()
        backend.select_refusal = (502, {"detail": {
            "code": "voice_engine_failed",
            "message": "The ParlorWave Voice Engine could not complete that."}})
        conn = run_ws(hass, "voice_select", {"voice_id": "custom_1"})
        self.assertEqual(conn.error[1], "The ParlorWave Voice Engine could not complete that.")
        self.assertNotIn("502", conn.error[1])

    def test_an_unstructured_5xx_stays_generic(self):
        _hass, _entry, backend, c = setup()
        backend.select_refusal = (500, {"detail": "Internal Server Error"})
        with self.assertRaises(api.RadioServiceError) as ctx:
            asyncio.run(c.client.voices_select("custom_1"))
        self.assertNotIsInstance(ctx.exception, api.VoiceEngineError)


class RoomToSpeak(unittest.TestCase):
    """Owner, 11-18: never a 30 s hard failure for a healthy but slow voice
    engine, and at least the Lab's original 60 s client allowance (9d42589).
    Every call that makes the engine speak before it answers waits longer
    than all the backend may spend on it (row 8b)."""

    def test_select_and_switch_wait_at_least_the_labs_sixty_seconds(self):
        _hass, _entry, backend, c = setup()
        asyncio.run(c.client.voices_select("custom_1"))
        asyncio.run(c.client.voice_switch_dj())
        self.assertGreaterEqual(backend.timeouts["/voices/select"], 60)
        self.assertGreaterEqual(backend.timeouts["/voices/switch-dj"], 60)
        self.assertEqual(api.VOICE_SELECT_TIMEOUT_S, 60.0)

    def test_each_allowance_outlasts_the_backend_work_it_waits_for(self):
        check = 45.0                       # voice_library.SPEAK_CHECK_TIMEOUT_S
        self.assertGreater(api.VOICE_SELECT_TIMEOUT_S, check)          # one check
        self.assertGreater(api.VOICE_SHIFTS_TIMEOUT_S, 3 * check)      # up to three shifts
        self.assertGreater(api.VOICE_PROOF_TIMEOUT_S, check + 30)      # an upload, then a check
        self.assertGreater(api.VOICE_PREVIEW_TIMEOUT_S, 75.0)          # VOICE_ENGINE_PREVIEW_TIMEOUT_S


@unittest.skipUnless(BACKEND_SRC is not None, CROSS_REPO)
class RoomToSpeakAgainstTheBackend(unittest.TestCase):
    """The same, read from the backend's own constants (private tree only)."""

    def constant(self, name):
        src = (BACKEND_SRC / "voice_library.py").read_text()
        m = re.search(rf"^{name} = ([0-9.]+)", src, re.M)
        self.assertIsNotNone(m, name)
        return float(m.group(1))

    def test_the_backend_bounds_sit_inside_the_client_allowances(self):
        check = self.constant("SPEAK_CHECK_TIMEOUT_S")
        preview = self.constant("VOICE_ENGINE_PREVIEW_TIMEOUT_S")
        self.assertGreaterEqual(check, 45.0, "never the rejected 30 s")
        self.assertGreater(api.VOICE_SELECT_TIMEOUT_S, check)
        self.assertGreater(api.VOICE_SHIFTS_TIMEOUT_S, 3 * check)
        self.assertGreater(api.VOICE_PROOF_TIMEOUT_S, check)
        self.assertGreater(api.VOICE_PREVIEW_TIMEOUT_S, preview)

if __name__ == "__main__":
    unittest.main()
