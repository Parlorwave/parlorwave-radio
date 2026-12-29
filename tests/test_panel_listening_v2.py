"""Listening V2 (2026-12-08), pinned at the source.

  * Air Check shows the break's whole script: the sensor published 500
    characters, which cut a ninety-word break mid-sentence; a long one now
    scrolls inside the card.
  * Now Playing says what is choosing the music ("Music programming: Pandora
    -- <station>") and which service the song streams from, from the
    backend's card (Music Assistant's own queue), never guessed here.
  * What's Planned names the music source and each entry's note under it.
  * A question back from the Request Line is a turn in the conversation and
    never shows in the error colour.

Every name here is invented.
"""

import asyncio
import unittest
from pathlib import Path

from harness import FakeTransport, coordinator_of, make_hass

import custom_components.parlorwave_radio as integration
from custom_components.parlorwave_radio import sensor as S
from custom_components.parlorwave_radio.sensor import DjStatusSensor, NowPlayingSensor

PANEL = (Path(__file__).resolve().parent.parent / "custom_components"
         / "parlorwave_radio" / "panel" / "parlorwave-radio-panel.js")
SRC = PANEL.read_text()
STYLE = SRC[SRC.index("<style>"):SRC.index("</style>")]


def setup():
    hass, entry = make_hass(FakeTransport())
    asyncio.run(integration.async_setup_entry(hass, entry))
    return hass, entry


class AirCheckWholeScript(unittest.TestCase):

    def test_a_long_break_is_published_whole(self):
        hass, entry = setup()
        coordinator = coordinator_of(hass, entry)
        words = ("Copper Lantern just played us out with a song about paper boats, and if you have "
                 "ever folded one you know they sink by the second puddle. ") * 8
        self.assertGreater(len(words), 900)
        coordinator.data["dj_status"]["dj"].update({
            "status": "idle", "last_break": {"air_start": "2030-01-01T19:00:00", "spoken_text": words},
            "current_break": {"on_air": True, "spoken_text": words, "state": "airing"}})
        attrs = DjStatusSensor(coordinator, entry.entry_id).extra_state_attributes
        self.assertEqual(attrs["last_spoken"], words)
        self.assertEqual(attrs["on_air_spoken"], words)
        self.assertEqual(S.SPOKEN_MAX, 2000)

    def test_the_card_scrolls_instead_of_cutting(self):
        self.assertIn(".lastbreak blockquote.said { max-height:16em; overflow-y:auto;", STYLE)


class NowPlayingSource(unittest.TestCase):

    def test_the_sensor_passes_the_backends_words(self):
        hass, entry = setup()
        coordinator = coordinator_of(hass, entry)
        coordinator.data["now_card"] = {"kind": "music", "title": "Paper Boats", "state": "playing",
                                        "programming": {"kind": "service_station", "service": "Pandora",
                                                        "name": "Lumen Row Radio",
                                                        "label": "Pandora — Lumen Row Radio"},
                                        "track_service": "Pandora"}
        attrs = NowPlayingSensor(coordinator, entry.entry_id).extra_state_attributes
        self.assertEqual(attrs["programming"]["label"], "Pandora — Lumen Row Radio")
        self.assertEqual(attrs["track_service"], "Pandora")

    def test_the_panel_draws_them_and_decides_nothing(self):
        on_air = SRC[SRC.index("  _renderOnAir() {"):SRC.index("  /* --- Rotary hardware knobs")]
        self.assertIn('<div class="np-source">Music programming: ${this._esc(tr.programming.label)}</div>',
                      on_air)
        self.assertIn('<span class="track-service"> · via ${this._esc(tr.service)}</span>', on_air)
        track = SRC[SRC.index("  _track() {"):SRC.index("  /* The backend's confirmed")]
        self.assertIn("programming: (na.programming && na.programming.label) ? na.programming : null",
                      track)
        for css in (".np-source {", ".track-service {"):
            self.assertIn(css, STYLE)


class WhatsPlannedSource(unittest.TestCase):

    def test_the_source_and_each_entrys_note(self):
        card = SRC[SRC.index("  _renderAgendaCard() {"):SRC.index("  _agendaPending(d) {")]
        self.assertIn("Music programming: ${this._esc(d.music.programming.label)}", card)
        row = SRC[SRC.index("  _renderAgendaRow(e, group, now, all) {"):]
        row = row[:row.index("\n  }\n")]
        self.assertIn("e.source_note", row)


class QuestionsAreNotErrors(unittest.TestCase):

    def test_both_mix_answers_use_the_question_test(self):
        self.assertEqual(SRC.count('state: m.ok ? "ok" : (this._rlAsked(m) ? "info" : "err")'), 2)
        self.assertNotIn('return { state: m.ok ? "ok" : "err",', SRC)

    def test_the_question_test(self):
        block = SRC[SRC.index("  _rlAsked(m) {"):SRC.index("  _rlFill(m, text, state) {")]
        for need in ("if (m.question) return true;", 'm.reason.startsWith("clarify")',
                     "\\?[”\"']?\\s*$"):
            self.assertIn(need, block)


class NoBacktickInTheStyle(unittest.TestCase):
    """The CSS lives in a template literal: one backtick blanks the panel."""

    def test_no_backtick(self):
        self.assertNotIn("`", STYLE)


if __name__ == "__main__":
    unittest.main()
