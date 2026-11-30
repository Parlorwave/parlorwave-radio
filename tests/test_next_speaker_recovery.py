"""An upgrade that leaves two or more DJ speakers and none to follow
recovers by the established rule (Lab 5930afc F6, Owner L3).

alpha.4's Settings showed the first enabled speaker as active while its
observer followed nobody (F-02-01). After the upgrade to 0.1.0-alpha.5 the
truth showed -- "2 speakers are enabled and none is picked to follow" --
and the DJ stayed silent on every speaker until someone picked one. Every
save since F-02-01 names a speaker in the same write
(config_flow.default_output_for); the coordinator now applies that same rule,
once, to the state an earlier release left behind:

  * one settings write (the Next station speaker select's own), nothing else:
    no transport call, no Home Assistant service, nothing played;
  * an explicit selection, a single enabled speaker, an unreadable speaker
    list, or not knowing where a station plays: nothing is written;
  * a station playing on an enabled speaker is the one named, so nothing moves;
  * a write that did not land is not repeated on every poll.
"""

import asyncio
import unittest
from unittest import mock

import harness
from custom_components.parlorwave_radio import coordinator as coordinator_module
from custom_components.parlorwave_radio.api import RadioServiceClient
from custom_components.parlorwave_radio.config_flow import default_output_for
from custom_components.parlorwave_radio.coordinator import (
    OUTPUT_RECOVERY_RETRY_S, ParlorwaveRadioCoordinator,
    recovered_next_station_speaker)

DEN = "media_player.den"          # listed, available, a single player
UTILITY = "00000000-aaaa"         # listed, unavailable
WEB = "ma_web123"                 # listed, available, a single player
GONE = "media_player.attic"       # not listed by Music Assistant at all


def observer(running=True, reason="none", target=None):
    return {"resolved_queue_id": target, "target_reason": reason,
            "target_mode": "auto", "running": running, "feeding": running}


def snapshot(enabled, selected=None, *, outputs_ok=True, obs=None):
    """One coordinator cycle's data, as _async_update_data assembles it."""
    outputs = ({"ok": True, "outputs": [dict(o) for o in harness.OUTPUTS],
                "selected": selected} if outputs_ok
               else {"ok": False, "reason": "ma_unreachable"})
    return {"dj_settings": {"enabled": True,
                            "outputs": {"enabled": list(enabled),
                                        "default_request_output": selected}},
            "outputs": outputs,
            "observer_live": observer() if obs is None else obs}


class TheDecision(unittest.TestCase):
    """recovered_next_station_speaker: pure."""

    def test_the_upgrade_state_gets_the_established_rules_pick(self):
        data = snapshot([UTILITY, DEN, WEB])
        pick = recovered_next_station_speaker(data)
        self.assertEqual(pick, DEN, "the first awake single player, never the asleep one")
        self.assertEqual(pick, default_output_for([UTILITY, DEN, WEB], data["dj_settings"],
                                                  data["outputs"]))

    def test_an_explicit_selection_is_never_touched(self):
        self.assertIsNone(recovered_next_station_speaker(snapshot([DEN, WEB], WEB)))

    def test_one_enabled_speaker_is_already_followed(self):
        self.assertIsNone(recovered_next_station_speaker(snapshot([WEB])))

    def test_no_speaker_list_this_cycle_writes_nothing(self):
        self.assertIsNone(recovered_next_station_speaker(snapshot([DEN, WEB], outputs_ok=False)))

    def test_not_knowing_where_a_station_plays_writes_nothing(self):
        for obs in ({}, observer(running=False)):
            with self.subTest(obs=obs):
                self.assertIsNone(recovered_next_station_speaker(snapshot([DEN, WEB], obs=obs)))

    def test_a_playing_station_keeps_its_speaker(self):
        data = snapshot([DEN, WEB], obs=observer(reason="active_session", target=WEB))
        self.assertEqual(recovered_next_station_speaker(data), WEB, "named where it already is")

    def test_a_station_on_a_speaker_not_enabled_is_left_alone(self):
        data = snapshot([DEN, WEB], obs=observer(reason="active_session", target=GONE))
        self.assertIsNone(recovered_next_station_speaker(data))

    def test_nobody_awake_is_nobody_named(self):
        self.assertIsNone(recovered_next_station_speaker(snapshot([UTILITY, GONE])))

    def test_two_sessions_or_a_health_copy_cannot_tell(self):
        # Dev's review of L3: both read as known to station_output
        ambiguous = snapshot([DEN, WEB], obs=observer(reason="ambiguous_sessions"))
        self.assertIsNone(recovered_next_station_speaker(ambiguous))
        from_health = snapshot([DEN, WEB])
        from_health["observer_live"] = None
        from_health["health"] = {"features": {"observer": {
            "running": True, "target_reason": "none", "queue_id": None}}}
        self.assertTrue(ParlorwaveRadioCoordinator.station_output(from_health)["known"])
        self.assertIsNone(recovered_next_station_speaker(from_health))


class Transport(harness.FakeTransport):
    """The harness backend with a running observer that follows nobody."""

    def __init__(self, enabled, selected=None, obs=None):
        super().__init__(enabled=enabled, selected=selected)
        self.dj["enabled"] = True
        self.obs = observer() if obs is None else obs

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/observer/status":
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            return harness.FakeResponse(200, dict(self.obs, ok=True))
        return await super().request(method, url, json=json, headers=headers,
                                     timeout=timeout)

    def writes(self):
        return [c for c in self.calls if c["method"] != "GET"]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class CoordinatorCase(unittest.TestCase):
    """A real coordinator over a fake backend, on a hand-moved clock."""

    def make(self, transport):
        self.transport = transport
        self.hass, _entry = harness.make_hass(transport)
        self.coordinator = ParlorwaveRadioCoordinator(
            self.hass, RadioServiceClient(transport, "http://radio.example:5005"))
        self.clock = Clock()
        patcher = mock.patch.object(coordinator_module, "time", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def refresh(self):
        self.coordinator.data = asyncio.run(self.coordinator._async_update_data())
        return self.coordinator.data


class TheCoordinator(CoordinatorCase):

    def test_one_settings_write_and_nothing_played(self):
        self.make(Transport([UTILITY, DEN, WEB]))
        data = self.refresh()
        self.assertEqual(self.transport.writes(), [
            {"method": "PUT", "path": "/settings/dj",
             "json": {"outputs": {"default_request_output": DEN}},
             "headers": self.transport.writes()[0]["headers"]}])
        self.assertEqual(self.hass.services.calls, [], "no Home Assistant service, nothing played")
        # the allow-list is exactly what it was; the selection is the pick
        self.assertEqual(self.transport.dj["outputs"]["enabled"], [UTILITY, DEN, WEB])
        self.assertEqual(ParlorwaveRadioCoordinator.next_station_output(data), DEN)
        # and the next poll has nothing left to do
        self.clock.now += 10
        self.refresh()
        self.assertEqual(len(self.transport.writes()), 1)

    def test_an_explicit_selection_is_kept_and_nothing_is_written(self):
        self.make(Transport([DEN, WEB], selected=WEB))
        self.refresh()
        self.assertEqual(self.transport.writes(), [])
        self.assertEqual(self.transport.dj["outputs"]["default_request_output"], WEB)

    def test_a_playing_station_is_named_where_it_plays(self):
        self.make(Transport([DEN, WEB], obs=observer(reason="active_session", target=WEB)))
        self.refresh()
        self.assertEqual([c["json"] for c in self.transport.writes()],
                         [{"outputs": {"default_request_output": WEB}}])
        self.assertEqual(self.hass.services.calls, [])

    def test_an_observer_that_cannot_say_writes_nothing(self):
        self.make(Transport([DEN, WEB], obs=observer(running=False)))
        self.refresh()
        self.assertEqual(self.transport.writes(), [])

    def test_a_choice_made_during_the_cycle_is_never_overwritten(self):
        # Dev's review of L3: the cycle read the settings seconds before the
        # write; the person picks WEB in between (or a station start names
        # its own speaker). The second read sees it, and nothing is written.
        class PicksMeanwhile(Transport):
            reads = 0

            async def request(self, method, url, json=None, headers=None, timeout=None):
                if method == "GET" and url.split("?", 1)[0].endswith("/settings/dj"):
                    self.reads += 1
                    if self.reads == 2:
                        self.dj["outputs"]["default_request_output"] = WEB
                return await super().request(method, url, json=json, headers=headers,
                                             timeout=timeout)
        self.make(PicksMeanwhile([UTILITY, DEN, WEB]))
        self.refresh()
        self.assertEqual(self.transport.writes(), [])
        self.assertEqual(self.transport.dj["outputs"]["default_request_output"], WEB)

    def test_a_refused_write_waits_before_it_is_tried_again(self):
        self.make(Transport([DEN, WEB]))
        self.transport.put_status = 500
        self.refresh()
        self.assertEqual(len(self.transport.writes()), 1)
        for _ in range(5):                       # ordinary polls: not again
            self.clock.now += 10
            self.refresh()
        self.assertEqual(len(self.transport.writes()), 1)
        self.transport.put_status = 200
        self.clock.now += OUTPUT_RECOVERY_RETRY_S
        self.refresh()
        self.assertEqual(len(self.transport.writes()), 2)
        self.assertEqual(self.transport.dj["outputs"]["default_request_output"], DEN)


GROUP = "cast-group-study"       # a Cast group, awake
SPK_A = "cast-speaker-a"          # its speakers, asleep at first
SPK_B = "cast-speaker-b"


def cast_listing(a_awake=False, b_awake=False):
    return [{"player_id": GROUP, "name": "Study", "provider": "chromecast",
             "type": "group", "available": True, "state": "idle"},
            {"player_id": SPK_A, "name": "Speaker A", "provider": "chromecast",
             "type": "player", "available": a_awake, "state": "idle"},
            {"player_id": SPK_B, "name": "Speaker B", "provider": "chromecast",
             "type": "player", "available": b_awake, "state": "idle"}]


class NeverAGroup(unittest.TestCase):
    """NMD-02 (Carbon High) scenario B: the next station speaker is where a
    station starts, a station never starts on a group, and a speaker of the
    group takes one only as the speaker named. Naming the awake Cast group
    because its speakers were asleep at that moment left every speaker in
    the house unable to start a station while Settings said Ready. Nobody is
    named instead, Settings says a speaker is still to be picked, and the
    first single speaker is named once it wakes."""

    def data(self, listing, selected=None, obs=None):
        d = snapshot([GROUP, SPK_A, SPK_B], selected, obs=obs)
        d["outputs"]["outputs"] = listing
        return d

    def test_asleep_speakers_and_an_awake_group_name_nobody(self):
        self.assertIsNone(recovered_next_station_speaker(self.data(cast_listing())))

    def test_the_first_speaker_to_wake_is_named(self):
        self.assertEqual(recovered_next_station_speaker(self.data(cast_listing(b_awake=True))), SPK_B)
        self.assertEqual(recovered_next_station_speaker(
            self.data(cast_listing(a_awake=True, b_awake=True))), SPK_A, "the enabled order")

    def test_music_followed_on_the_group_does_not_name_the_group(self):
        on_group = observer(reason="active_session", target=GROUP)
        self.assertIsNone(recovered_next_station_speaker(self.data(cast_listing(), obs=on_group)))
        self.assertEqual(recovered_next_station_speaker(
            self.data(cast_listing(a_awake=True), obs=on_group)), SPK_A)

    def test_a_group_the_owner_picked_is_kept(self):
        self.assertIsNone(recovered_next_station_speaker(self.data(cast_listing(), selected=GROUP)))

    def test_settings_says_a_speaker_is_still_to_be_picked(self):
        # the incomplete state, never "Ready" on a destination that cannot work
        import test_panel_settings as T
        from custom_components.parlorwave_radio import readiness
        doc = readiness.build({"health": T.health(outputs={"dj_enabled": True,
                                                          "enabled": [GROUP, SPK_A, SPK_B],
                                                          "selected": None}),
                               "outputs": {"ok": True, "outputs": cast_listing()}},
                              tts_entities=1)
        step = next(c for c in doc["checklist"] if c["key"] == "outputs")
        self.assertFalse(step["done"])
        self.assertEqual(doc["state"], readiness.NEEDS_SETUP)


class CastTransport(Transport):
    """Transport whose Music Assistant listing the test steers."""

    def __init__(self, listing, **kw):
        super().__init__([GROUP, SPK_A, SPK_B], **kw)
        self.listing = listing

    async def request(self, method, url, json=None, headers=None, timeout=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/outputs":
            self.calls.append({"method": method, "path": path, "json": json,
                               "headers": dict(headers or {})})
            return harness.FakeResponse(200, {"ok": True, "outputs": [dict(o) for o in self.listing],
                                              "selected": self.dj["outputs"]["default_request_output"]})
        return await super().request(method, url, json=json, headers=headers, timeout=timeout)


class NeverAGroupAcrossPolls(CoordinatorCase):
    def test_nothing_is_written_while_only_the_group_is_awake_then_the_speaker_is_named(self):
        self.make(CastTransport(cast_listing()))
        for _ in range(3):
            self.refresh()
            self.clock.now += 10
        self.assertEqual(self.transport.writes(), [], "never the group")
        self.assertIsNone(self.transport.dj["outputs"]["default_request_output"])
        self.transport.listing = cast_listing(a_awake=True)      # Speaker A wakes
        self.refresh()
        self.assertEqual([c["json"] for c in self.transport.writes()],
                         [{"outputs": {"default_request_output": SPK_A}}])
        self.assertEqual(self.hass.services.calls, [], "nothing played")


if __name__ == "__main__":
    unittest.main()
