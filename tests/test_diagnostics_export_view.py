"""Diagnostics Export V1, the Home Assistant side: the Download control on the Broadcast Diagnostics card and
the administrator view behind it.

  * only an administrator gets a bundle: the view refuses anybody else, not merely hides the button;
  * a closed set of windows and nothing else reaches the backend; the support bundle is refused, never faked;
  * the backend's own refusal (an export already running) arrives in its own words;
  * the panel fetches through Home Assistant with the same refreshed credential Listen Again uses, never the
    backend, and says plainly what the private bundle holds.
"""

import asyncio
import importlib.util
import unittest
from pathlib import Path

from harness import FakeTransport, make_hass

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio.const import DIAGNOSTICS_EXPORT_URL
from custom_components.parlorwave_radio.http import DiagnosticsExportView

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
PANEL = (ROOT / "panel" / "parlorwave-radio-panel.js").read_text()
INIT = (ROOT / "__init__.py").read_text()
HAS_AIOHTTP = importlib.util.find_spec("aiohttp") is not None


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


class ExportTransport(FakeTransport):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.forwarded = []
        self.answer = (200, b"PK\x03\x04zip", "application/zip")

    async def request(self, method, url, json=None, headers=None, timeout=None, data=None):
        full = "/" + url.split("//", 1)[-1].split("/", 1)[1]
        if full.startswith("/dj/diagnostics/export"):
            self.forwarded.append((full, dict(headers or {}), timeout))
            return _Binary(*self.answer)
        return await super().request(method, url, json=json, headers=headers, timeout=timeout)


class _User:
    def __init__(self, admin):
        self.is_admin = admin


class _Req:
    def __init__(self, hass, query, admin=True):
        self.app = {"hass": hass}
        self.query = query
        self._user = _User(admin) if admin is not None else None

    def get(self, key, default=None):
        return self._user if key == "hass_user" else default


def setup():
    transport = ExportTransport()
    hass, entry = make_hass(transport)
    asyncio.run(integration.async_setup_entry(hass, entry))
    return hass, transport


def get(hass, query, admin=True):
    return asyncio.run(DiagnosticsExportView().get(_Req(hass, query, admin)))


class OnlyAnAdministrator(unittest.TestCase):

    def test_nobody_else_reaches_the_backend(self):
        hass, transport = setup()
        for admin in (False, None):
            resp = get(hass, {"window": "24h"}, admin=admin)
            self.assertEqual((resp.status, resp.body["code"]), (403, "admin_required"))
        self.assertEqual(transport.forwarded, [])

    def test_the_view_is_registered_and_authenticated(self):
        self.assertEqual(DiagnosticsExportView.url, DIAGNOSTICS_EXPORT_URL)
        self.assertTrue(DiagnosticsExportView.requires_auth)
        self.assertIn("hass.http.register_view(DiagnosticsExportView())", INIT)


class AClosedSetOfQuestions(unittest.TestCase):

    def test_only_known_windows_and_no_other_field(self):
        hass, transport = setup()
        for query in ({"window": "1y"}, {"window": "24h", "host": "evil"}, {"window": "all", "path": "/etc"},
                      {"window": "24h; rm"}):
            with self.subTest(query=query):
                resp = get(hass, query)
                self.assertEqual((resp.status, resp.body["code"]), (400, "bad_request"))
        self.assertEqual(transport.forwarded, [])

    def test_the_support_bundle_is_refused_not_faked(self):
        hass, transport = setup()
        for mode in ("support", "redacted", "MASKED"):
            resp = get(hass, {"window": "all", "mode": mode})
            self.assertEqual((resp.status, resp.body["code"]), (501, "support_bundle_unavailable"), mode)
        self.assertEqual(transport.forwarded, [])

    def test_the_masked_mode_reaches_the_backend_as_asked(self):
        hass, transport = setup()
        client = hass.data["parlorwave_radio"][next(iter(hass.data["parlorwave_radio"]))].client
        asyncio.run(client.diagnostics_export("24h", "masked"))
        (full, _headers, _timeout), = transport.forwarded
        self.assertEqual(full, "/dj/diagnostics/export?window=24h&mode=masked")
        with self.assertRaises(Exception):
            asyncio.run(client.diagnostics_export("24h", "support"))

    def test_the_client_sends_only_the_window_and_its_key(self):
        hass, transport = setup()
        client = hass.data["parlorwave_radio"][next(iter(hass.data["parlorwave_radio"]))].client
        body = asyncio.run(client.diagnostics_export("7d"))
        self.assertEqual(body, b"PK\x03\x04zip")
        (full, headers, timeout), = transport.forwarded
        self.assertEqual(full, "/dj/diagnostics/export?window=7d&mode=private")
        self.assertEqual(headers.get("X-Api-Key"), "k")
        self.assertGreaterEqual(timeout, 300)                          # the export may take a while
        with self.assertRaises(Exception):
            asyncio.run(client.diagnostics_export("forever"))

    def test_the_backend_s_refusal_in_its_own_words(self):
        hass, transport = setup()
        transport.answer = (409, {"detail": {"code": "export_running",
                                             "message": "An export is already being prepared."}})
        resp = get(hass, {"window": "24h"})
        self.assertEqual((resp.status, resp.body["code"]), (409, "export_running"))
        self.assertEqual(resp.body["message"], "An export is already being prepared.")

    @unittest.skipUnless(HAS_AIOHTTP, "the success path answers with aiohttp's Response")
    def test_a_bundle_is_an_attachment(self):
        hass, _t = setup()
        resp = get(hass, {"window": "all"})
        self.assertEqual(resp.content_type, "application/zip")
        self.assertRegex(resp.headers["Content-Disposition"], r'attachment; filename="parlorwave-diagnostics-all-')
        self.assertNotIn("-masked", resp.headers["Content-Disposition"])
        self.assertEqual(resp.headers["Cache-Control"], "no-store")

    @unittest.skipUnless(HAS_AIOHTTP, "the success path answers with aiohttp's Response")
    def test_a_masked_bundle_is_named_so(self):
        hass, transport = setup()
        resp = get(hass, {"window": "7d", "mode": "masked"})
        self.assertRegex(resp.headers["Content-Disposition"], r'parlorwave-diagnostics-7d-\d{8}-\d{4}-masked')
        self.assertEqual(transport.forwarded[0][0], "/dj/diagnostics/export?window=7d&mode=masked")


def _bundle(manifest):
    import io
    import json
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
    return buf.getvalue()


class ABundleSaysWhetherItIsComplete(unittest.TestCase):
    """Read from the bundle's own manifest, so an incomplete bundle is never saved as an ordinary success."""

    def test_complete_incomplete_and_unreadable(self):
        from custom_components.parlorwave_radio.http import bundle_completeness
        self.assertEqual(bundle_completeness(_bundle({"complete": True})), "complete")
        self.assertEqual(bundle_completeness(_bundle({"complete": False})), "incomplete")
        self.assertEqual(bundle_completeness(_bundle(
            {"completeness": "every line of every retained source was read and accounted for"})), "complete")
        self.assertEqual(bundle_completeness(_bundle({"completeness": "INCOMPLETE: see omissions"})),
                         "incomplete")
        self.assertEqual(bundle_completeness(b"PK\x03\x04zip"), "unknown")

    @unittest.skipUnless(HAS_AIOHTTP, "the success path answers with aiohttp's Response")
    def test_the_attachment_carries_it(self):
        hass, transport = setup()
        transport.answer = (200, _bundle({"complete": False}), "application/zip")
        resp = get(hass, {"window": "all"})
        self.assertEqual(resp.headers["X-Diagnostics-Completeness"], "incomplete")
        self.assertRegex(resp.headers["Content-Disposition"], r"-INCOMPLETE\.zip\"$")


class TheDownloadControl(unittest.TestCase):

    def method(self, name, until):
        start = PANEL.index(f"  {name}")
        return PANEL[start:PANEL.index(until, start + 1)]

    def test_on_the_card_with_three_windows(self):
        card = self.method("_renderBroadcastDiag()", "  /* DOWNLOAD DIAGNOSTICS")
        self.assertIn("${this._renderDiagExport()}", card)
        ui = self.method("_renderDiagExport()", "  async _diagDownload()")
        for value, label in (("24h", "Last 24 hours"), ("7d", "Last 7 days"), ("all", "Everything kept")):
            self.assertIn(f'opt("{value}", "{label}")', ui)
        self.assertIn('id="diag-export-mask"${masked ? " checked" : ""}', ui)
        self.assertIn("Mask personal information (recommended)</label>", ui)
        self.assertIn("const masked = x.mask !== false;", ui)            # ticked unless the owner unticked it
        self.assertIn("refused, what it aired, and any calendar or announcement text. It may contain personal\n"
                      "        information.", ui)
        self.assertIn("Masking is automatic and not perfect", ui)

    def test_fetched_through_home_assistant_with_a_fresh_credential(self):
        dl = self.method("async _diagDownload()", "  /* NOT THE WHOLE HISTORY")
        self.assertIn("fetch(`${DIAG_EXPORT_PATH}?window=${encodeURIComponent(x.window)}&mode=${mode}`", dl)
        self.assertIn('const mode = x.mask === false ? "private" : "masked";', dl)
        self.assertIn("headers: await this._authHeaders()", dl)
        self.assertIn("this._authRetry()", dl)
        self.assertIn('const DIAG_EXPORT_PATH = "/api/parlorwave_radio/diagnostics_export";', PANEL)
        self.assertNotIn(":5005", dl)
        self.assertIn('on("diag-export", () => this._diagDownload());', PANEL)


if __name__ == "__main__":
    unittest.main()
