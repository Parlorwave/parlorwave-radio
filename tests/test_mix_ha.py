"""Mix directives through Home Assistant: the panel's websocket commands and
Assist's `parlorwave_radio.mix` service are two doors to ONE backend reader
(POST /mix). Pinned:

  * `mix` and `mix_status` are registered; `mix` carries only bounded text
    (the backend picks the speaker), `mix_status` is a read;
  * the service returns the DJ's reply (supports_response OPTIONAL), so a
    conversation automation can say it, and it never enqueues anything
    itself: no Music Assistant call, no other backend route;
  * both doors send the SAME body to the SAME route;
  * the service is removed with the rest on unload.
"""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import FakeResponse, FakeTransport, make_hass  # noqa: E402

import custom_components.parlorwave_radio as integration  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
INIT = (ROOT / "__init__.py").read_text()

REPLY = {"handled": True, "ok": True, "reason": None,
         "reply": "You got it: a Christmas song every third song, mixed into "
                  "what's playing, until 6:00 PM.",
         "mix": {"label": "a Christmas song every third song", "until": "6:00 PM"}}


class MixTransport(FakeTransport):
    def __init__(self, answer=None, **kw):
        super().__init__(**kw)
        self.answer = answer or REPLY

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/mix" and method == "POST":
            self.calls.append({"method": method, "path": path, "json": json})
            return FakeResponse(200, self.answer)
        if path == "/mix/status":
            self.calls.append({"method": method, "path": path, "json": json})
            return FakeResponse(200, {"mix": REPLY["mix"], "queue_id": "q1"})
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
    return hass, entry


def handler_for(hass, name):
    for handler in hass.data.get("_fake_ws_commands", []):
        if handler.ws_schema.get("type") == f"parlorwave_radio/{name}":
            return handler
    raise AssertionError(f"{name} is not registered")


def ws(hass, name, msg=None):
    conn = FakeConnection()
    payload = {"id": 1, "type": f"parlorwave_radio/{name}", **(msg or {})}
    asyncio.run(handler_for(hass, name)(hass, conn, payload))
    return conn.result, conn.error


class PanelDoor(unittest.TestCase):

    def test_mix_sends_the_words_and_returns_the_reply(self):
        t = MixTransport()
        hass, _ = setup(t)
        result, error = ws(hass, "mix", {"text": "add a Christmas song every third song"})
        self.assertIsNone(error)
        self.assertEqual(result, REPLY)
        posts = [c for c in t.calls if c["path"] == "/mix"]
        # the panel's caller rides along (E6, OD-A6-01); this fake
        # connection has no signed-in administrator
        self.assertEqual(posts, [{"method": "POST", "path": "/mix",
                                  "json": {"text": "add a Christmas song every third song",
                                           "caller_is_admin": False,
                                           "caller_source": "panel"}}])

    def test_the_command_carries_only_bounded_text(self):
        block = INIT[INIT.index('_command("parlorwave_radio/mix"'):]
        block = block[:block.index('_command("parlorwave_radio/mix_status"')]
        self.assertIn('vol.Required("text"): vol.All(str, vol.Length(min=1, max=300))', block)
        for word in ("queue_id", "player", "target", "admin=True"):
            self.assertNotIn(word, block)

    def test_status_is_a_read(self):
        t = MixTransport()
        hass, _ = setup(t)
        result, error = ws(hass, "mix_status")
        self.assertIsNone(error)
        self.assertEqual(result["mix"]["label"], "a Christmas song every third song")
        self.assertEqual([c["method"] for c in t.calls if c["path"].startswith("/mix")],
                         ["GET"])


class AssistDoor(unittest.TestCase):

    def test_the_service_returns_the_reply_for_assist_to_say(self):
        t = MixTransport()
        hass, _ = setup(t)
        self.assertEqual(hass.services.supports_response[("parlorwave_radio", "mix")],
                         "optional")
        out = asyncio.run(hass.services.async_call(
            "parlorwave_radio", "mix", {"text": "make that every other song"},
            blocking=True, return_response=True))
        self.assertEqual(out["reply"], REPLY["reply"])
        self.assertTrue(out["ok"] and out["handled"])
        self.assertEqual([c for c in t.calls if c["path"] == "/mix"][0]["json"],
                         {"text": "make that every other song", "caller_is_admin": False,
                          "caller_source": "assist_unattributed"})

    def test_the_same_body_reaches_the_same_route_from_both_doors(self):
        t = MixTransport()
        hass, _ = setup(t)
        ws(hass, "mix", {"text": "back to normal"})
        asyncio.run(hass.services.async_call("parlorwave_radio", "mix",
                                             {"text": "back to normal"},
                                             blocking=True, return_response=True))
        bodies = [c["json"] for c in t.calls if c["path"] == "/mix"]
        # the same words to the same route; only who is asking differs (E6)
        self.assertEqual([{k: v for k, v in b.items() if not k.startswith("caller_")}
                          for b in bodies], [{"text": "back to normal"}] * 2)
        self.assertEqual([b["caller_source"] for b in bodies], ["panel", "assist_unattributed"])

    def test_words_not_about_the_mix_get_a_spoken_answer(self):
        t = MixTransport(answer={"handled": False, "ok": False,
                                 "reason": "not_a_mix_request", "reply": ""})
        hass, _ = setup(t)
        out = asyncio.run(hass.services.async_call(
            "parlorwave_radio", "mix", {"text": "what's the weather"},
            blocking=True, return_response=True))
        self.assertFalse(out["handled"])
        self.assertTrue(out["reply"])

    def test_it_never_enqueues_anything_itself(self):
        t = MixTransport()
        hass, _ = setup(t)
        before = [c for c in hass.services.calls if c[0] == "music_assistant"]
        asyncio.run(hass.services.async_call("parlorwave_radio", "mix",
                                             {"text": "add a christmas song every third song"},
                                             blocking=True, return_response=True))
        after = [c for c in hass.services.calls if c[0] == "music_assistant"]
        self.assertEqual(before, after)
        block = INIT[INIT.index("async def mix(call: ServiceCall)"):]
        block = block[:block.index("hass.services.async_register(", 10)]
        self.assertNotIn("music_assistant", block)
        self.assertNotIn("play_media", block)

    def test_a_player_may_be_named(self):
        t = MixTransport()
        hass, _ = setup(t)
        asyncio.run(hass.services.async_call(
            "parlorwave_radio", "mix",
            {"text": "back to normal", "player": "media_player.kitchen"},
            blocking=True, return_response=True))
        self.assertEqual([c for c in t.calls if c["path"] == "/mix"][0]["json"],
                         {"text": "back to normal", "player": "media_player.kitchen",
                          "caller_is_admin": False, "caller_source": "assist_unattributed"})

    def test_unload_removes_it(self):
        t = MixTransport()
        hass, entry = setup(t)
        asyncio.run(integration.async_unload_entry(hass, entry))
        self.assertFalse(hass.services.has_service("parlorwave_radio", "mix"))


if __name__ == "__main__":
    unittest.main()
