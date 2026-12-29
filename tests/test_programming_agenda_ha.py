"""The programming agenda through Home Assistant: one websocket command,
`parlorwave_radio/programming`, that relays the backend's GET /programming
unchanged. A READ for every signed-in listener (the calendar plan's UI-8:
viewing is for everyone); it sends no body and changes nothing. The join
itself is pinned in backend/music_brain/tests/test_programming_agenda.py.

Every title here is invented."""

import unittest

from harness import FakeResponse, FakeTransport
from test_mix_ha import handler_for, setup, ws

AGENDA = {"ok": True, "now": "2026-11-26T14:00:00-06:00",
          "sources": {"announcements": "on", "calendar": "on", "mix": "on"},
          "counts": {"on_now": 1, "coming_up": 1, "resting": 0, "recent": 0, "problems": 0},
          "on_now": [{"id": "calendar:pc_00000001", "kind": "standing", "source": "calendar",
                      "title": "Copper Lantern", "state": "on_now"}],
          "coming_up": [{"id": "announcements:a1", "kind": "announcement", "source": "announcements",
                         "title": "Dinner is ready", "state": "coming_up"}],
          "resting": [], "recent": [], "problems": []}


class AgendaTransport(FakeTransport):
    def __init__(self, status=200, answer=None, **kw):
        super().__init__(**kw)
        self.status, self.answer = status, AGENDA if answer is None else answer

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path in ("/programming", "/programming/act"):
            self.calls.append({"method": method, "path": path, "json": json})
            return FakeResponse(self.status, self.answer)
        return await super().request(method, url, json=json, headers=headers, timeout=timeout)


def asked(t):
    return [c for c in t.calls if c["path"].startswith("/programming")]


def acted(t):
    return [c for c in t.calls if c["path"] == "/programming/act"]


class TheAgendaCommand(unittest.TestCase):

    def test_it_relays_the_backends_answer_unchanged(self):
        t = AgendaTransport()
        hass, _ = setup(t)
        result, error = ws(hass, "programming")
        self.assertIsNone(error)
        self.assertEqual(result, AGENDA)

    def test_it_is_one_get_with_no_body_and_nothing_else(self):
        t = AgendaTransport()
        hass, _ = setup(t)
        before = len(t.calls)
        ws(hass, "programming")
        new = t.calls[before:]
        self.assertEqual([(c["method"], c["path"], c["json"]) for c in new], [("GET", "/programming", None)])

    def test_it_takes_no_arguments(self):
        hass, _ = setup(AgendaTransport())
        self.assertEqual(set(handler_for(hass, "programming").ws_schema), {"type"})

    def test_it_is_not_behind_the_administrators_gate(self):
        hass, _ = setup(AgendaTransport())
        handler = handler_for(hass, "programming")
        self.assertFalse(getattr(handler, "ws_admin", False) or getattr(handler, "_admin", False))
        import custom_components.parlorwave_radio as integration
        import inspect
        source = inspect.getsource(integration)
        line = source[source.index('_command("parlorwave_radio/programming"'):]
        self.assertNotIn("admin=True", line[:line.index("\n    _command(") if "\n    _command(" in line else 200])

    def test_an_older_backend_is_a_backend_error_not_an_empty_agenda(self):
        t = AgendaTransport(status=404, answer={"detail": "Not Found"})
        hass, _ = setup(t)
        result, error = ws(hass, "programming")
        self.assertIsNone(result)
        self.assertEqual(error[0], "backend")


class TheControls(unittest.TestCase):
    """`parlorwave_radio/programming_act`: one POST /programming/act that
    carries the entry, the action and who is asking, as Home Assistant
    established it. The backend holds who may do what."""

    def act(self, msg, answer=None):
        t = AgendaTransport(answer=answer or {"ok": True, "reason": None, "message": "Done.",
                                              "stored": True})
        hass, _ = setup(t)
        result, error = ws(hass, "programming_act", msg)
        return t, result, error

    def test_it_relays_one_post_with_the_panels_caller(self):
        t, result, error = self.act({"entry_id": "calendar:pc_00000001", "action": "rest"})
        self.assertIsNone(error)
        self.assertEqual(result["message"], "Done.")
        self.assertEqual([(c["method"], c["path"], c["json"]) for c in acted(t)],
                         [("POST", "/programming/act",
                           {"entry_id": "calendar:pc_00000001", "action": "rest", "confirm": False,
                            "caller_is_admin": False, "caller_source": "panel"})])

    def test_confirm_rides_along_only_when_sent(self):
        t, _, _ = self.act({"entry_id": "calendar:pc_00000001", "action": "cancel", "confirm": True})
        self.assertIs(acted(t)[0]["json"]["confirm"], True)

    def test_a_refusal_is_an_answer_not_an_error(self):
        refusal = {"ok": False, "reason": "admin_required", "message": "Nothing changed.",
                   "stored": False}
        _, result, error = self.act({"entry_id": "calendar:pc_00000001", "action": "cancel"}, refusal)
        self.assertIsNone(error)
        self.assertEqual(result, refusal)

    def test_the_command_takes_an_entry_an_action_and_an_optional_confirm(self):
        import inspect
        import custom_components.parlorwave_radio as integration
        hass, _ = setup(AgendaTransport())
        keys = {str(k) for k in handler_for(hass, "programming_act").ws_schema}
        self.assertEqual(keys, {"type", "entry_id", "action", "confirm", "text"})
        source = inspect.getsource(integration)
        block = source[source.index('_command("parlorwave_radio/programming_act"'):][:900]
        self.assertIn('vol.In(("rest", "resume", "cancel", "back_to_normal",\n'
                      '                                              "edit"))', block)
        self.assertIn("vol.Length(min=1, max=200)", block)

    def test_it_is_for_every_signed_in_listener_and_the_admin_flag_is_the_users_own(self):
        import inspect
        import custom_components.parlorwave_radio as integration
        source = inspect.getsource(integration)
        block = source[source.index('_command("parlorwave_radio/programming_act"'):]
        block = block[:block.index("with_user=True)") + 20]
        self.assertNotIn("admin=True", block)
        self.assertIn("caller_is_admin=bool(user is not None and user.is_admin)", block)


if __name__ == "__main__":
    unittest.main()
