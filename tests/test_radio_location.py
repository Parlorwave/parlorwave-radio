"""Where the radio is: the station speaker and the next station speaker,
never one shown under the other's name (Radio Experience V1, 2026-11-25).

Before then the "Active DJ speaker" select could name one speaker while
the station, its DJ and its News played on another -- the
selection only aims the NEXT station start (ma_observer.resolve_target: an
active session wins). These pin the two facts the integration now
publishes, from the backend's own words, and that publishing them changes
nothing anywhere:

  * coordinator.next_station_output: resolve_target steps 2-4, exactly --
    never the enabled[0] guess selected_output() keeps for older callers;
  * coordinator.station_output: the observer's target only while a
    listening session is active there; "cannot say" when it cannot;
  * the select ("Next station speaker") and the new sensor ("Station
    playing on") read coordinator data only.
"""

import ast
import asyncio
import unittest
from pathlib import Path

import harness  # noqa: F401  -- puts the fakes and the package on sys.path

from custom_components.parlorwave_radio import coordinator as C  # noqa: E402
from custom_components.parlorwave_radio import readiness as R  # noqa: E402
from custom_components.parlorwave_radio import select as S  # noqa: E402
from custom_components.parlorwave_radio import sensor as SN  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "custom_components" / "parlorwave_radio"
X, Y, Z = "hall-id", "lounge-id", "den-id"
NAMES = {X: "Hall speaker", Y: "Lounge", Z: "Den"}
CO = C.ParlorwaveRadioCoordinator


def data(selected=Y, enabled=(X, Y), obs=None, health_obs=None):
    d = {"dj_settings": {"outputs": {"default_request_output": selected,
                                     "enabled": list(enabled)}},
         "outputs": {"outputs": [{"player_id": k, "name": v} for k, v in NAMES.items()]},
         "observer_live": obs}
    if health_obs is not None:
        d["health"] = {"features": {"observer": health_obs}}
    return d


def live(reason="active_session", target=X, running=True, mode="auto"):
    return {"resolved_queue_id": target, "target_reason": reason,
            "target_mode": mode, "running": running, "feeding": running}


class NextStationSpeaker(unittest.TestCase):
    def test_the_resolver_table(self):
        cases = [
            ((Y, (X, Y)), Y),            # selected and allowed
            ((Z, (X, Y)), None),         # selected, not allowed, several
            ((Z, (X,)), X),              # selected, not allowed, one allowed
            ((None, (X,)), X),           # nothing selected, one allowed
            ((None, (X, Y)), None),      # nothing selected, several: unknown
            ((None, ()), None),
        ]
        for (sel, en), want in cases:
            with self.subTest(sel=sel, en=en):
                self.assertEqual(CO.next_station_output(data(sel, en)), want)

    def test_never_the_enabled_first_guess(self):
        d = data(None, (X, Y))
        self.assertEqual(CO.selected_output(d), X, "the old accessor keeps its fallback")
        self.assertIsNone(CO.next_station_output(d))


class StationSpeaker(unittest.TestCase):
    def test_each_observer_reason(self):
        cases = {
            "active_session": (X, True),
            "ambiguous_sessions": (X, True),
            "selected_output": (None, True),
            "configured_fallback": (None, True),
            "selection_not_enabled": (None, True),
            "none": (None, True),
        }
        for reason, (pid, known) in cases.items():
            with self.subTest(reason):
                got = CO.station_output(data(obs=live(reason)))
                self.assertEqual((got["player_id"], got["known"]), (pid, known))
                self.assertEqual(got["source"], "observer")

    def test_not_running_is_cannot_say(self):
        got = CO.station_output(data(obs=live(running=False)))
        self.assertEqual((got["player_id"], got["known"]), (None, False))

    def test_fixed_mode_is_named_as_such(self):
        got = CO.station_output(data(obs=live("fixed", mode="fixed")))
        self.assertEqual((got["player_id"], got["reason"]), (X, "fixed"))

    def test_the_health_copy_when_the_live_read_is_missing(self):
        got = CO.station_output(data(obs=None, health_obs={
            "running": True, "queue_id": X, "target_reason": "active_session"}))
        self.assertEqual((got["player_id"], got["source"]), (X, "health"))

    def test_neither_source_is_cannot_say(self):
        got = CO.station_output(data(obs=None))
        self.assertEqual(got, {"player_id": None, "reason": None, "known": False, "source": None})

    def test_differs_only_when_both_are_there_and_not_equal(self):
        self.assertTrue(CO.radio_location(data(obs=live()))["differs"])
        self.assertFalse(CO.radio_location(data(selected=X, obs=live()))["differs"])
        self.assertFalse(CO.radio_location(data(obs=live("selected_output", Y)))["differs"])
        self.assertFalse(CO.radio_location(data(None, (X, Y), obs=live()))["differs"])


class ObserverRead(unittest.TestCase):
    def co(self, answer):
        co = object.__new__(CO)

        class Client:
            async def observer_status(self):
                if isinstance(answer, Exception):
                    raise answer
                return answer
        co.client = Client()
        return co

    def test_only_the_bounded_keys_are_kept(self):
        got = asyncio.run(self.co({"ok": True, "running": True, "feeding": True,
                                   "resolved_queue_id": X, "target_reason": "active_session",
                                   "target_mode": "auto", "recent": ["a ring"],
                                   "polls": 9})._observer_live())
        self.assertEqual(set(got), set(C.OBSERVER_LIVE_KEYS))

    def test_a_failure_is_none_never_a_failed_update(self):
        for answer in (C.RadioServiceError("down"), RuntimeError("old client"),
                       {"ok": False}, "nonsense"):
            with self.subTest(answer=answer):
                self.assertIsNone(asyncio.run(self.co(answer)._observer_live()))

    def test_the_watched_player_follows_the_station(self):
        co = object.__new__(CO)
        self.assertEqual(co.watched_output(data(obs=live())), X)
        self.assertEqual(co.watched_output(data(obs=live("selected_output", Y))), Y)
        self.assertEqual(co.watched_output(data(None, (X, Y), obs=None)), X,
                         "nothing resolvable: today's selection fallback")


def coordinator(d):
    co = object.__new__(CO)
    co.data = d
    co.output_names = {}
    return co


class TheSelect(unittest.TestCase):
    def entity(self, d):
        e = S.OutputSelect(coordinator(d), "entry1")
        e.hass = None
        return e

    def test_its_name_says_what_it_is(self):
        self.assertEqual(S.OutputSelect._attr_name, "Next station speaker")

    def test_state_is_the_next_station_speaker_never_a_guess(self):
        self.assertEqual(self.entity(data(obs=live())).current_option, "Lounge")
        self.assertIsNone(self.entity(data(None, (X, Y), obs=live())).current_option)

    def test_attributes_carry_both_facts(self):
        a = self.entity(data(obs=live())).extra_state_attributes
        self.assertEqual(a["player_id"], Y)
        self.assertEqual(a["station_player_id"], X)
        self.assertEqual(a["station_speaker"], "Hall speaker")
        self.assertTrue(a["differs"])
        self.assertTrue(a["station_known"])

    def test_selecting_still_awaits_only_the_write_and_the_refresh(self):
        src = (ROOT / "select.py").read_text()
        cls = next(n for n in ast.walk(ast.parse(src))
                   if isinstance(n, ast.ClassDef) and n.name == "OutputSelect")
        fn = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef)
                  and n.name == "async_select_option")
        awaited = sorted({n.value.func.attr for n in ast.walk(fn)
                          if isinstance(n, ast.Await) and isinstance(n.value, ast.Call)
                          and isinstance(n.value.func, ast.Attribute)})
        self.assertEqual(awaited, ["async_request_refresh", "set_default_output"])
        self.assertIn("expire()", ast.get_source_segment(src, fn))

    # --- a Next station speaker Music Assistant is not listing (Lab 11-25, F3) ---
    def gone(self, remembered=None, selected=Z, enabled=(X, Z), listing=None):
        d = data(selected, enabled, obs=live("selected_output", selected))
        d["outputs"] = listing if listing is not None else {"ok": True, "outputs": [
            {"player_id": X, "name": NAMES[X]}]}        # Z left Music Assistant
        e = self.entity(d)
        e.coordinator.output_names = dict(remembered or {})
        return e

    def test_an_unlisted_speaker_is_named_never_its_raw_id(self):
        e = self.gone({Z: "Den"})
        self.assertEqual(e.current_option, "Den (unavailable)")
        self.assertEqual(e.options, ["Den (unavailable)", "Hall speaker"])
        a = e.extra_state_attributes
        self.assertEqual((a["player_id"], a["next_speaker"], a["next_available"]),
                         (Z, "Den", False))

    def test_a_speaker_never_seen_is_an_unavailable_speaker(self):
        e = self.gone()
        self.assertEqual(e.current_option, "Unavailable speaker")
        self.assertNotIn(Z, e.options)
        a = e.extra_state_attributes
        self.assertEqual((a["next_speaker"], a["next_available"]), (None, False))
        two = self.gone(enabled=(X, Y, Z), listing={"ok": True, "outputs": []})
        self.assertEqual(two.options, ["Unavailable speaker", "Unavailable speaker 2",
                                       "Unavailable speaker 3"])

    def test_listed_but_unavailable_and_an_unread_list_are_told_apart(self):
        off = self.gone(listing={"ok": True, "outputs": [
            {"player_id": X, "name": NAMES[X]},
            {"player_id": Z, "name": "Den", "available": False}]})
        self.assertEqual(off.current_option, "Den")
        self.assertEqual(off.extra_state_attributes["next_available"], False)
        unread = self.gone({Z: "Den"}, listing={"ok": False, "reason": "ma_unreachable"})
        self.assertIsNone(unread.extra_state_attributes["next_available"])
        here = self.entity(data(obs=live()))
        self.assertEqual((here.extra_state_attributes["next_speaker"],
                          here.extra_state_attributes["next_available"]), ("Lounge", True))

    def test_the_unavailable_label_still_selects_that_speaker(self):
        e = self.gone({Z: "Den"}, selected=X)
        sent = []

        class Client:
            async def set_default_output(self, pid):
                sent.append(pid)

        async def refresh():
            return None
        e.coordinator.client = Client()
        e.coordinator.async_request_refresh = refresh
        e.coordinator.expire_health = lambda: None
        asyncio.run(e.async_select_option("Den (unavailable)"))
        asyncio.run(e.async_select_option(Z))              # an automation's raw id
        self.assertEqual(sent, [Z, Z])


class TheSensor(unittest.TestCase):
    def entity(self, d):
        e = SN.StationSpeakerSensor(coordinator(d), "entry1")
        e.hass = None
        return e

    def test_state_per_case(self):
        self.assertEqual(self.entity(data(obs=live())).native_value, "Hall speaker")
        self.assertEqual(self.entity(data(obs=live("selected_output", Y))).native_value, "none")
        self.assertEqual(self.entity(data(obs=live(running=False))).native_value, "unknown")
        self.assertEqual(self.entity(data(obs=None)).native_value, "unknown")
        unlisted = data(obs=live(target="gone-id"))
        self.assertEqual(self.entity(unlisted).native_value,
                         "a speaker Music Assistant is not listing")

    def test_attributes(self):
        a = self.entity(data(obs=live())).extra_state_attributes
        self.assertEqual(a["player_id"], X)
        self.assertEqual(a["next_player_id"], Y)
        self.assertEqual(a["next_station_speaker"], "Lounge")
        self.assertTrue(a["differs"])
        self.assertEqual(a["reason"], "active_session")

    def test_it_reads_only_coordinator_data(self):
        src = (ROOT / "sensor.py").read_text()
        tree = ast.parse(src)
        cls = next(n for n in ast.walk(tree)
                   if isinstance(n, ast.ClassDef) and n.name == "StationSpeakerSensor")
        body = ast.get_source_segment(src, cls)
        for banned in ("client.", "await ", "call_service", "media_player.",
                       "play_media", "volume"):
            self.assertNotIn(banned, body, banned)

    def test_the_platform_creates_it(self):
        made = []

        class Entry:
            entry_id = "entry1"

        class Hass:
            data = {"parlorwave_radio": {"entry1": coordinator(data())}}
        asyncio.run(SN.async_setup_entry(Hass(), Entry(), made.extend))
        self.assertIn("StationSpeakerSensor", [type(e).__name__ for e in made])


class Readiness(unittest.TestCase):
    def test_the_new_warning_has_words_and_is_attention_not_a_blocker(self):
        title, detail, where, kind = R._COPY["station_speaker_differs"]
        self.assertEqual(title, "The station is playing on another speaker")
        self.assertIn("Choosing a speaker never moves a playing station", detail)
        self.assertEqual(kind, R.ATTENTION)

    def test_no_copy_still_says_active_dj_speaker(self):
        src = (ROOT / "readiness.py").read_text()
        self.assertNotIn("Active DJ speaker", src)


if __name__ == "__main__":
    unittest.main()
