"""Programming Calendar E6, the integration's half of the doors (OD-A6-01,
PC-5): Home Assistant establishes who is asking, and says so to the backend.
The backend's half -- standing programming refused admin_required for a
non-administrator -- is pinned in backend/music_brain/tests/
test_programming_doors.py.

The conversational door (`parlorwave_radio.mix` and the panel's websocket):

  caller                                   caller_is_admin   caller_source
  panel, an administrator signed in        True              panel
  panel, anyone else                       False             panel
  service, no user (an Assist satellite)   False             assist_unattributed
  service, an administrator's user id      True              assist_user
  service, a listener's user id            False             assist_user
  service, an id no user answers to        False             assist_unknown_user  (fails closed)

PC-ACC-31 / 41 (the mix half): an unattributed Assist call reaches the
backend as a listener, and its answer -- the one-shot scheduled, the
standing policy refused admin_required -- is relayed unchanged.

The admin services `parlorwave_radio.programming_save_policy` / `_cancel` /
`_suspend` (PC-ACC-41's first half, PC-ACC-42) are pinned in
test_programming_admin_ha.py: registered only while the backend's calendar
is on (with the N6 overlay, E3, a saved policy runs), and Home Assistant's
admin gate decides who may call them. With the calendar off,
test_a5_01_admin_gate's pin holds: the administrator's services are exactly
the five voice services.
"""

import asyncio
import unittest
from types import SimpleNamespace

from harness import make_hass

import custom_components.parlorwave_radio as integration
from test_mix_ha import FakeConnection, MixTransport


def setup(answer=None):
    t = MixTransport(answer=answer)
    hass, entry = make_hass(t)
    asyncio.run(integration.async_setup_entry(hass, entry))
    hass.auth.users = {"admin-1": SimpleNamespace(id="admin-1", is_admin=True),
                       "listener-1": SimpleNamespace(id="listener-1", is_admin=False)}
    return hass, t


def bodies(t):
    return [c["json"] for c in t.calls if c["path"] == "/mix"]


def say(hass, text, user_id):
    from homeassistant.core import Context
    return asyncio.run(hass.services.async_call(
        "parlorwave_radio", "mix", {"text": text}, blocking=True, return_response=True,
        context=Context(user_id=user_id)))


class TheServiceSaysWhoIsAsking(unittest.TestCase):

    def test_the_table(self):
        for user_id, want in ((None, (False, "assist_unattributed")),
                              ("admin-1", (True, "assist_user")),
                              ("listener-1", (False, "assist_user")),
                              ("ghost", (False, "assist_unknown_user"))):
            with self.subTest(user_id=user_id):
                hass, t = setup()
                say(hass, "make that every other song", user_id)
                (b,) = bodies(t)
                self.assertEqual((b["caller_is_admin"], b["caller_source"]), want)

    def test_no_user_is_never_looked_up_and_never_an_administrator(self):
        hass, t = setup()
        say(hass, "Every morning play more Beatles", None)
        self.assertEqual(hass.auth.lookups, [])
        self.assertIs(bodies(t)[0]["caller_is_admin"], False)

    def test_an_unknown_user_fails_closed(self):
        hass, t = setup()
        say(hass, "Every morning play more Beatles", "ghost")
        self.assertEqual(hass.auth.lookups, ["ghost"])
        self.assertEqual(bodies(t)[0]["caller_source"], "assist_unknown_user")
        self.assertIs(bodies(t)[0]["caller_is_admin"], False)


class PC_ACC_31_and_41_TheMixHalf(unittest.TestCase):
    """An unattributed Assist satellite: the one-shot is scheduled, the
    standing policy refused -- the backend's answers, relayed unchanged."""

    def test_a_one_shot_succeeds(self):
        hass, t = setup({"handled": True, "ok": True, "reason": None,
                         "reply": "Scheduled: a Christmas song around 8:00 PM tonight.",
                         "scheduled": "pc_1"})
        out = say(hass, "Play a Christmas song at 8 PM", None)
        self.assertTrue(out["ok"] and out["handled"])
        self.assertEqual(bodies(t)[0]["caller_source"], "assist_unattributed")

    def test_a_standing_policy_is_refused_admin_required(self):
        hass, t = setup({"handled": True, "ok": False, "reason": "admin_required",
                         "reply": "Setting up standing programming takes a Home Assistant "
                                  "administrator, so nothing changed."})
        out = say(hass, "Every morning play more Beatles", None)
        self.assertEqual((out["ok"], out["reason"]), (False, "admin_required"))
        self.assertIn("administrator", out["reply"])
        self.assertIs(bodies(t)[0]["caller_is_admin"], False)


class ThePanelSaysWhoIsSignedIn(unittest.TestCase):

    def send(self, user):
        hass, t = setup()
        conn = FakeConnection()
        conn.user = user
        handler = next(h for h in hass.data["_fake_ws_commands"]
                       if h.ws_schema.get("type") == "parlorwave_radio/mix")
        asyncio.run(handler(hass, conn, {"id": 1, "type": "parlorwave_radio/mix",
                                         "text": "more jazz"}))
        self.assertIsNone(conn.error)
        (b,) = bodies(t)
        return b["caller_is_admin"], b["caller_source"]

    def test_an_administrator_and_anyone_else(self):
        self.assertEqual(self.send(SimpleNamespace(is_admin=True)), (True, "panel"))
        self.assertEqual(self.send(SimpleNamespace(is_admin=False)), (False, "panel"))
        self.assertEqual(self.send(None), (False, "panel"))

    def test_the_command_is_still_open_to_every_signed_in_user(self):
        hass, _t = setup()
        handler = next(h for h in hass.data["_fake_ws_commands"]
                       if h.ws_schema.get("type") == "parlorwave_radio/mix")
        self.assertFalse(getattr(handler, "requires_admin", False))


if __name__ == "__main__":
    unittest.main()
