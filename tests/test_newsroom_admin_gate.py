"""The Newsroom's configuration write is an administrator's command.

Saving the Newsroom chooses which public feeds the station fetches and
reads on air and, since RSS Newsroom M7, which bulletins it generates.
Before this gate any signed-in Home Assistant user could do that (the Lab's
M7 acceptance, observation O1). Now `news_save` carries Home Assistant's
own administrator gate (websocket_api.require_admin), exactly as the
Sources write and the diagnostics reads do; the Newsroom's reads and its
two Tests stay open to every signed-in user, because they write nothing.

EXECUTED against the harness: which commands carry the gate. PINNED AT THE
SOURCE: the gate is the real `admin=True` on the real registration, and the
panel tells a non-administrator who can change the Newsroom instead of
offering a Save that cannot work.
"""

import asyncio
import unittest
from pathlib import Path

from harness import FakeTransport, make_hass

import custom_components.parlorwave_radio as integration

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
INIT = (ROOT / "__init__.py").read_text()
PANEL = (ROOT / "panel" / "parlorwave-radio-panel.js").read_text()
NEWSROOM = PANEL[PANEL.index("  _renderNewsroom() {"):PANEL.index("\n  /* --- Station ---")]

NEWS_COMMANDS = ("news_status", "news_save", "news_history", "news_test", "news_profile")
WRITES = {"news_save"}


def setup():
    hass, entry = make_hass(FakeTransport())
    asyncio.run(integration.async_setup_entry(hass, entry))
    return hass


def handler_for(hass, name):
    wanted = f"parlorwave_radio/{name}"
    for handler in hass.data.get("_fake_ws_commands", []):
        if handler.ws_schema.get("type") == wanted:
            return handler
    raise AssertionError(f"{wanted} is not registered")


def news_block():
    """The Newsroom's registrations, from the first News command to the
    first command after them (the optional services)."""
    start = INIT.index('_command("parlorwave_radio/news_status"')
    end = INIT.index('_command("parlorwave_radio/services"', start)
    return INIT[start:end]


class TheGate(unittest.TestCase):
    def test_the_save_is_an_administrators_command(self):
        hass = setup()
        self.assertTrue(getattr(handler_for(hass, "news_save"), "requires_admin", False))

    def test_the_reads_and_the_tests_are_open_to_every_signed_in_user(self):
        hass = setup()
        for name in NEWS_COMMANDS:
            if name in WRITES:
                continue
            self.assertFalse(getattr(handler_for(hass, name), "requires_admin", False), name)

    def test_the_gate_is_home_assistants_own_on_the_real_registration(self):
        # the helper wraps with websocket_api.require_admin when admin=True...
        self.assertIn("websocket_api.require_admin(handler)", INIT)
        # ...and exactly one Newsroom registration asks for it: the Save
        block = news_block()
        self.assertEqual(block.count("admin=True"), 1)
        save = block[block.index('_command("parlorwave_radio/news_save"'):]
        save = save[:save.index(")\n", save.index("vol.Required(\"bulletins\")")) + 1]
        self.assertIn("admin=True", save)

    def test_every_newsroom_command_is_still_registered(self):
        hass = setup()
        for name in NEWS_COMMANDS:
            handler_for(hass, name)


class ThePanelTellsANonAdministrator(unittest.TestCase):
    """A browser is not available here; these are rules about what the
    file can render. The executed half is test_panel_newsroom_kinds.mjs."""

    def test_the_rule_mirrors_the_sources_card(self):
        self.assertIn("_newsReadOnly() {", PANEL)
        body = PANEL[PANEL.index("_newsReadOnly() {"):]
        body = body[:body.index("}\n")]
        self.assertIn("u.is_admin === false", body)

    def test_the_save_blocker_names_who_can_change_the_newsroom_first(self):
        blocker = PANEL[PANEL.index("  _newsSaveBlocker() {"):]
        blocker = blocker[:blocker.index("\n  }\n")]
        first_line = blocker.splitlines()[1].strip()
        self.assertEqual(first_line, "if (this._newsReadOnly()) return this._newsAdminOnly();")
        self.assertIn('"Only a Home Assistant administrator can change the Newsroom."', PANEL)

    def test_the_save_button_is_disabled_and_the_sentence_is_shown(self):
        save = NEWSROOM[NEWSROOM.index('<button id="news-save"'):]
        save = save[:save.index("</button>")]
        self.assertIn("this._newsReadOnly()", save)
        self.assertIn('class="hint news-admin-only"', NEWSROOM)

    def test_typing_does_not_re_enable_a_save_the_person_cannot_make(self):
        # the Lab's M1 fix enables Save on input; it must stay disabled for a non-administrator
        handler = PANEL[PANEL.index('for (const [attr, key] of [["srcname", "name"], ["srcurl", "feed_url"]])'):]
        handler = handler[:handler.index("[data-srcmin]")]
        self.assertIn("if (save && !this._newsReadOnly()) save.disabled = false;", handler)


if __name__ == "__main__":
    unittest.main()
