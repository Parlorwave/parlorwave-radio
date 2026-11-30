"""The Request Line's announcements through Home Assistant (Alpha 5,
owner 11-18): queued in the add-on's announcement scheduler, never sent
straight to Announce Now. Two websocket commands, pinned:

  * announce_request is ONE POST of {text, request_id} to
    /announcements/request -- the scheduler decides when it airs; the
    integration resolves no speaker, holds nothing and calls no service;
  * a refusal comes back as an ANSWER, {"refused": reason}, so the panel
    says it in its own words; a backend failure is a websocket error;
  * announce_request_status is ONE GET of that announcement and nothing else;
  * both pass on only what a listener's sentence needs (the backend's words,
    session and payload fingerprint stay there);
  * the schemas bound the request_id to the panel's own shape and the id to
    the scheduler's (16 hex), so nothing else reaches the path; no
    administrator gate, like the announce_now service.
"""

import asyncio
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import FakeResponse, FakeTransport, make_hass  # noqa: E402

import custom_components.parlorwave_radio as integration  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
INIT = (ROOT / "__init__.py").read_text()
OID = "0123456789abcdef"
RID = "rl-00112233aabbccdd"

VIEW = {"id": OID, "request_id": RID, "phase": "queued", "state": "scheduled",
        "queue_id": "q1", "created_at": "2026-11-18T18:00:00-06:00",
        "wait_until": "2026-11-18T18:10:00-06:00", "waiting_reason": "news_ahead",
        "payload": "Dinner's ready", "session_id": "s-1", "payload_sha": "abc"}


class RequestTransport(FakeTransport):
    def __init__(self, view=None, status=200, detail=None, **kw):
        super().__init__(**kw)
        self.view, self.status, self.detail = view or VIEW, status, detail
        self.req_calls = []

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path.startswith("/announcements/request"):
            self.req_calls.append({"method": method, "path": path, "json": json})
            if self.status != 200:
                return FakeResponse(self.status, {"detail": self.detail or "Not Found"})
            return FakeResponse(200, self.view)
        return await super().request(method, url, json=json, headers=headers,
                                     timeout=timeout)


class FakeConnection:
    def __init__(self):
        self.result = self.error = None

    def send_result(self, _id, result):
        self.result = result

    def send_error(self, _id, code, message):
        self.error = (code, message)


def setup(transport):
    hass, entry = make_hass(transport)
    asyncio.run(integration.async_setup_entry(hass, entry))
    return hass


def handler_for(hass, name):
    for handler in hass.data.get("_fake_ws_commands", []):
        if handler.ws_schema.get("type") == f"parlorwave_radio/{name}":
            return handler
    raise AssertionError(f"{name} is not registered")


def ws(hass, name, msg=None):
    # `id` is Home Assistant's own message id (an integer). A test that set
    # it here replaced it silently -- which is how R-B1 (a command schema
    # that redefined `id`) passed this harness and failed on a real core.
    assert "id" not in (msg or {}), "a command's own fields never use `id`"
    conn = FakeConnection()
    payload = {"id": 1, "type": f"parlorwave_radio/{name}", **(msg or {})}
    asyncio.run(handler_for(hass, name)(hass, conn, payload))
    return conn.result, conn.error


class SubmitCommand(unittest.TestCase):

    def test_it_is_one_post_to_the_scheduler(self):
        t = RequestTransport()
        hass = setup(t)
        result, error = ws(hass, "announce_request", {"text": "Dinner's ready", "request_id": RID})
        self.assertIsNone(error)
        self.assertEqual([(c["method"], c["path"], c["json"]) for c in t.req_calls],
                         [("POST", "/announcements/request",
                           {"text": "Dinner's ready", "request_id": RID})])
        self.assertEqual(result["phase"], "queued")

    def test_only_what_a_sentence_needs_is_passed_on(self):
        hass = setup(RequestTransport())
        result, _ = ws(hass, "announce_request", {"text": "Dinner's ready", "request_id": RID})
        self.assertEqual(result, {"id": OID, "request_id": RID, "phase": "queued", "queue_id": "q1",
                                  "wait_until": "2026-11-18T18:10:00-06:00",
                                  "waiting_reason": "news_ahead"})
        for kept_back in ("payload", "session_id", "payload_sha", "state", "created_at"):
            self.assertNotIn(kept_back, result)

    def test_a_refusal_is_an_answer(self):
        for status, reason in ((403, "disabled"), (409, "busy"), (422, "no_active_station"),
                               (400, "too_long")):
            hass = setup(RequestTransport(status=status, detail={"refused": reason}))
            result, error = ws(hass, "announce_request", {"text": "Hi.", "request_id": RID})
            self.assertIsNone(error, reason)
            self.assertEqual(result, {"refused": reason})

    def test_a_backend_failure_is_an_error(self):
        hass = setup(RequestTransport(status=500))
        result, error = ws(hass, "announce_request", {"text": "Hi.", "request_id": RID})
        self.assertIsNone(result)
        self.assertEqual(error[0], "backend")


class StatusCommand(unittest.TestCase):

    def test_it_is_one_get_of_that_announcement(self):
        t = RequestTransport(view=dict(VIEW, phase="aired", aired_at="2026-11-18T18:01:00-06:00"))
        hass = setup(t)
        result, error = ws(hass, "announce_request_status", {"announcement_id": OID})
        self.assertIsNone(error)
        self.assertEqual([(c["method"], c["path"]) for c in t.req_calls],
                         [("GET", f"/announcements/request/{OID}")])
        self.assertEqual((result["phase"], result["aired_at"]), ("aired", "2026-11-18T18:01:00-06:00"))
        self.assertNotIn("payload", result)

    def test_unknown_is_an_error_not_a_state(self):
        hass = setup(RequestTransport(status=404))
        result, error = ws(hass, "announce_request_status", {"announcement_id": OID})
        self.assertIsNone(result)
        self.assertEqual(error[0], "backend")


class Schemas(unittest.TestCase):

    def block(self, fn):
        b = INIT[INIT.index(f"    async def {fn}("):]
        return b[:b.index("\n\n")]

    def test_the_schemas_bound_what_reaches_the_path_and_there_is_no_admin_gate(self):
        submit = self.block("_announce_request")
        self.assertIn('vol.Required("request_id"): vol.All(str, vol.Match(r"^rl-[0-9a-f]{16}$"))', submit)
        self.assertIn('vol.Required("text"): vol.All(str, vol.Length(min=1, max=240))', submit)
        self.assertEqual(re.findall(r"client\.(\w+)\(", submit), ["announce_request"])
        status = self.block("_announce_request_status")
        self.assertIn('{vol.Required("announcement_id"): vol.All(str, vol.Match(r"^[0-9a-f]{16}$"))})', status)
        self.assertEqual(re.findall(r"client\.(\w+)\(", status), ["announce_request_get"])
        for b in (submit, status):
            self.assertNotIn("admin=True", b)
        hass = setup(RequestTransport())
        for name in ("announce_request", "announce_request_status"):
            self.assertFalse(getattr(handler_for(hass, name), "requires_admin", False))
        oid = re.compile(r"^[0-9a-f]{16}$")
        for bad in ("../../dj/status", "0123456789abcdef/x", "abc", "", "0123456789ABCDEF"):
            self.assertIsNone(oid.match(bad), bad)

    def test_the_old_direct_status_command_is_gone(self):
        self.assertNotIn("announce_now_status", INIT)
        self.assertNotIn("announce_now_get", (ROOT / "api.py").read_text())

    def test_the_client_methods(self):
        api = (ROOT / "api.py").read_text()
        post = api[api.index("    async def announce_request("):]
        post = post[:post.index("\n\n")]
        self.assertIn('self._call("POST", "/announcements/request",', post)
        get = api[api.index("    async def announce_request_get("):]
        get = get[:get.index("\n\n")]
        self.assertIn('self._call("GET", f"/announcements/request/{occurrence_id}")', get)




class TheMessageIdIsHomeAssistants(unittest.TestCase):
    """R-B1 (Lab HA OS rehearsal, 11-18): Home Assistant's websocket owns
    `id`, its integer message id. A command schema that declares `id`
    replaces that rule, so every message is refused before the handler
    runs: "invalid_format: expected str at 'id'. Got 49". The real-core
    proof is ha/tests_core/test_rl_announce_core.py; this is the cheap one."""

    def test_no_command_declares_id(self):
        hass = setup(RequestTransport())
        commands = [h for h in hass.data.get("_fake_ws_commands", [])
                    if str(h.ws_schema.get("type", "")).startswith("parlorwave_radio/")]
        self.assertGreater(len(commands), 40)
        for h in commands:
            keys = {str(getattr(k, "schema", k)) for k in h.ws_schema}
            self.assertNotIn("id", keys, h.ws_schema.get("type"))

    def test_the_status_read_names_the_announcement_by_its_own_field(self):
        t = RequestTransport(view=dict(VIEW, phase="queued"))
        hass = setup(t)
        result, error = ws(hass, "announce_request_status", {"announcement_id": OID})
        self.assertIsNone(error)
        self.assertEqual(t.req_calls[-1]["path"], f"/announcements/request/{OID}")

if __name__ == "__main__":
    unittest.main()
