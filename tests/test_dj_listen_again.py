"""Listen again for a DJ break, the Home Assistant side (2026-12-05).

  * the view names a break by its public ref and nothing else, checks the
    ref's shape before anything is asked, and forwards to the backend's
    read-only replay route with the service key attached on this side;
  * an expired recording arrives as 410 with words the panel can show; any
    other refusal as 404; the browser never learns the backend;
  * the DJ status sensor passes on the backend's own answer about the
    recording, and the panel offers the control from that answer only;
  * replay is local: nothing in its path names a queue, a player or a
    service call.
"""

import asyncio
import importlib.util
import unittest
from pathlib import Path

from harness import FakeTransport, make_hass

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio.const import BREAK_AUDIO_URL
from custom_components.parlorwave_radio.http import BreakAudioView

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
PANEL = (ROOT / "panel" / "parlorwave-radio-panel.js").read_text()
INIT = (ROOT / "__init__.py").read_text()
API = (ROOT / "api.py").read_text()
HTTP = (ROOT / "http.py").read_text()
SENSOR = (ROOT / "sensor.py").read_text()
HAS_AIOHTTP = importlib.util.find_spec("aiohttp") is not None

REF = "0123456789abcdef"
SOUND = b"ID3 the original recording"


class _Binary:
    def __init__(self, status, payload, ctype="application/json"):
        import json as _json
        self.status = status
        self.headers = {"Content-Type": ctype}
        self._body = payload if isinstance(payload, bytes) else _json.dumps(payload).encode()

    async def read(self):
        return self._body

    async def json(self):
        import json as _json
        return _json.loads(self._body)


class ReplayTransport(FakeTransport):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.forwarded = []
        self.answer = (200, SOUND, "audio/mpeg")

    async def request(self, method, url, json=None, headers=None, timeout=None, data=None):
        full = "/" + url.split("//", 1)[-1].split("/", 1)[1]
        if full.startswith("/dj/breaks/"):
            self.forwarded.append((method, full, dict(headers or {}), json, data))
            return _Binary(*self.answer)
        return await super().request(method, url, json=json, headers=headers, timeout=timeout)


class _Req:
    def __init__(self, hass, query):
        self.app = {"hass": hass}
        self.query = query


def setup():
    transport = ReplayTransport()
    hass, entry = make_hass(transport)
    asyncio.run(integration.async_setup_entry(hass, entry))
    return hass, transport


def get(hass, query):
    return asyncio.run(BreakAudioView().get(_Req(hass, query)))


class TheView(unittest.TestCase):
    def test_it_is_registered_authenticated_and_one_spelling(self):
        self.assertIn("hass.http.register_view(BreakAudioView())", INIT)
        self.assertTrue(BreakAudioView.requires_auth)
        self.assertEqual(BreakAudioView.url, BREAK_AUDIO_URL)
        self.assertEqual(BREAK_AUDIO_URL, "/api/parlorwave_radio/break_audio")
        self.assertIn(f'const BREAK_AUDIO_PATH = "{BREAK_AUDIO_URL}";', PANEL)

    def test_a_ref_that_is_not_a_ref_never_reaches_the_backend(self):
        hass, transport = setup()
        for bad in ("", "nope", "A" * 16, "0" * 15, "0" * 17, "../" + "0" * 13,
                    "0123456789abcde/", "a1" * 16):
            resp = get(hass, {"id": bad})
            self.assertEqual((resp.status, resp.body["code"]), (400, "bad_id"), bad)
        self.assertEqual(get(hass, {}).status, 400)
        self.assertEqual(transport.forwarded, [])

    @unittest.skipUnless(HAS_AIOHTTP, "aiohttp is not installed here")
    def test_the_recording_comes_back_as_it_is(self):
        hass, transport = setup()
        resp = get(hass, {"id": REF})
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.body, SOUND)
        self.assertEqual(resp.content_type, "audio/mpeg")

    def test_one_read_of_the_replay_route_with_the_key_attached_here(self):
        hass, transport = setup()
        try:
            get(hass, {"id": REF})
        except ModuleNotFoundError:
            pass                                   # no aiohttp to build the answer with
        self.assertEqual(len(transport.forwarded), 1)
        method, path, headers, body, data = transport.forwarded[0]
        self.assertEqual((method, path), ("GET", f"/dj/breaks/{REF}/audio"))
        self.assertTrue(headers.get("X-Api-Key"))
        self.assertIsNone(body)
        self.assertIsNone(data)

    def test_an_expired_recording_says_so_in_words(self):
        hass, transport = setup()
        transport.answer = (410, {"ok": False, "code": "expired",
                                  "message": "That recording is no longer kept."})
        resp = get(hass, {"id": REF})
        self.assertEqual((resp.status, resp.body["code"]), (410, "expired"))
        self.assertIn("no longer available", resp.body["message"])
        self.assertIn("about a day", resp.body["message"])

    def test_any_other_refusal_is_unavailable_and_leaks_nothing(self):
        hass, transport = setup()
        for status in (404, 500, 503):
            transport.answer = (status, {"ok": False, "code": "unknown",
                                         "message": "x"})
            resp = get(hass, {"id": REF})
            self.assertEqual((resp.status, resp.body["code"]), (404, "unavailable"))
            blob = str(resp.body)
            for leak in ("http://", "/dj/breaks", "5005", "X-Api-Key"):
                self.assertNotIn(leak, blob)

    def test_not_set_up_is_said_plainly(self):
        hass, _ = make_hass(ReplayTransport())
        resp = get(hass, {"id": REF})
        self.assertEqual((resp.status, resp.body["code"]), (503, "not_ready"))


class TheClient(unittest.TestCase):
    def block(self):
        block = API[API.index("async def break_audio("):]
        return block[:block.index("\n    # --- the two optional services")]

    def test_it_reads_the_replay_route_and_nothing_else(self):
        block = self.block()
        self.assertIn('"GET", f"/dj/breaks/{ref}/audio"', block)
        code = "\n".join(l for l in block.splitlines()
                         if not l.strip().startswith(('"""', "#"))
                         and "Music Assistant" not in l)
        self.assertNotIn("/broadcast/audio", code)
        for banned in ("queue", "enqueue", "play_media", "insert", "POST", "PUT"):
            self.assertNotIn(banned, code)

    def test_the_view_does_nothing_but_read(self):
        view = HTTP[HTTP.index("class BreakAudioView("):]
        view = view[:view.index("\nclass ")] if "\nclass " in view[10:] else view
        body = view[view.index("async def get("):]
        for banned in ("async_call", "services", "media_player", "async_set",
                       "bus.", "break_audio(token"):
            self.assertNotIn(banned, body)
        self.assertEqual(body.count("coordinator.client."), 1)


class TheSensorAndThePanel(unittest.TestCase):
    def test_the_sensor_passes_on_the_backends_answer(self):
        self.assertIn('"last_break_audio": bool(last.get("audio_available"))', SENSOR)

    def render(self, name, end):
        block = PANEL[PANEL.index(name):]
        return block[:block.index(end)]

    def test_the_card_and_the_rows_offer_it_from_the_backends_word_only(self):
        card = self.render("  _renderLastBreak() {", "  _renderDrawer() {")
        self.assertIn("this._breakListenControl(ref, !!a.last_break_audio)", card)
        self.assertIn("!live && spoken", card, "not while the break is on air")
        rows = self.render("  _renderHistory(featured) {", "  _voiceName(assetOrId) {")
        self.assertIn("this._breakListenControl(it.id, !!it.audio_available)", rows)
        self.assertIn('it.type !== "news_bulletin"', rows)

    def test_replay_is_local_and_reaches_nothing_in_the_house(self):
        block = self.render("  async _listenBreak(id) {", "  _breakListenControl(id, available) {")
        self.assertIn("BREAK_AUDIO_PATH", block)
        self.assertIn("this._playPreview(new Audio(url), url,", block)
        self.assertIn("this._authHeaders()", block)
        code = "\n".join(l for l in block.splitlines()
                         if not l.strip().startswith(("*", "/*", "//")))
        for banned in ("media_player", "play_media", "queue", "enqueue",
                       "_svc(", "callService", "this._ws(", "http://", ":5005"):
            self.assertNotIn(banned, code, f"listen again reaches {banned}")

    def test_the_words_match_the_bulletins(self):
        control = self.render("  _breakListenControl(id, available) {",
                              "  /* THE TWO OPTIONAL SERVICES.")
        self.assertIn("Listen again", control)
        self.assertIn("Loading…", control)
        self.assertIn('class="ghost small"', control)
        self.assertIn("hist-gone", control)


if __name__ == "__main__":
    unittest.main()
