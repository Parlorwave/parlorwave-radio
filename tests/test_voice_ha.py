"""Universal Voice Control V1 (2026-12-07): what a voice device hears,
answered by ParlorWave (voice.handle, the sentence trigger's and the LLM
tool's one door). Pinned:

  * the family's sentences are read as the right action, with no model;
  * transport is Home Assistant's own media_player service on the
    ParlorWave speaker's entity, and goes to HA's own media intent when no
    ParlorWave music is on there;
  * the speaker: one named in the words, else the ParlorWave speaker
    playing in the voice device's room, else the DJ's selected one --
    never the voice device itself, and words naming another player (a TV)
    are not ParlorWave's;
  * play-now first, then the Request Line as a listener (assist_unattributed),
    a question's answer goes back to the Request Line, an untimed
    announcement is sent now;
  * "stop the DJ for a while" is an hour and turns itself back on.
Every name and id is invented.
"""
import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import make_hass  # noqa: E402

from custom_components.parlorwave_radio import voice  # noqa: E402

WHOLE = "q-whole"
KITCHEN = "q-kitchen"
VOICE_PLAYER = "up20f83b0a51"


class FakeClient:
    def __init__(self):
        self.calls = []
        self.play_answer = {"handled": True, "ok": True, "reply": "Playing Lumen Row from Pandora."}
        self.strict_answer = None
        self.mix_answer = {"handled": False, "reason": "not_a_mix_request", "reply": ""}
        self.players = [
            {"player_id": WHOLE, "display_name": "Every-room speaker", "state": "playing"},
            {"player_id": KITCHEN, "display_name": "Kitchen speaker", "state": "idle"},
            {"player_id": VOICE_PLAYER, "display_name": "Living Room Voice", "state": "idle"},
        ]
        self.selected = WHOLE
        self.card = {"queue_id": WHOLE, "state": "playing", "kind": "music",
                     "title": "Ophelia", "artist": "Lumen Row"}

    async def outputs(self):
        return {"ok": True, "selected": self.selected, "outputs": self.players}

    async def voice_play(self, text, queue_id="", *, strict=False):
        self.calls.append(("voice_play", text, queue_id, strict))
        if strict and self.strict_answer is not None:
            return self.strict_answer
        return self.play_answer

    async def mix(self, text, player="", *, caller_is_admin=False, caller_source=""):
        self.calls.append(("mix", text, player, caller_is_admin, caller_source))
        return self.mix_answer

    async def voice_normal(self, queue_id=""):
        self.calls.append(("voice_normal", queue_id))
        return {"ok": True, "reply": "Back to your radio."}

    async def voice_stations(self):
        self.calls.append(("voice_stations",))
        return {"ok": True, "reply": "You have one Pandora station: Iron Hollow + more."}

    async def set_dj_speech_enabled(self, on):
        self.calls.append(("dj_speech", on))
        return {"ok": True}

    async def now_playing_card(self):
        return {"ok": True, "playing": self.card}

    async def announce_request(self, text, request_id, delivery=None):
        self.calls.append(("announce", text, delivery))
        return {"ok": True}

    async def listener_play(self, queue_id):
        self.calls.append(("listener_play", queue_id))
        return {"ok": True}


class FakeRoom:
    """Areas: the voice device sits in the living room; the Every-room
    group in the network cupboard; the voice device's own player in the
    living room too."""

    AREAS = {"media_player.every_room": "networking", "media_player.kitchen": "kitchen",
             "media_player.living_room_voice": "living_room"}
    NAMES = {"networking": "Networking", "kitchen": "Kitchen", "living_room": "Living Room"}

    def __init__(self, device_area="living_room"):
        self.device_area = device_area

    def area_of_device(self, device_id):
        return self.device_area if device_id else None

    def area_of_entity(self, entity_id):
        return self.AREAS.get(entity_id)

    def area_name(self, area_id):
        return self.NAMES.get(area_id, "")

    def voice_device_keys(self):
        return {"stem:living_room_voice", "name:living room voice"}


ENTITY = {WHOLE: "media_player.every_room", KITCHEN: "media_player.kitchen",
          VOICE_PLAYER: "media_player.living_room_voice"}


class Base(unittest.TestCase):
    def setUp(self):
        self.hass, _entry = make_hass()
        self.client = FakeClient()
        self.coord = SimpleNamespace(client=self.client)
        self.media = []
        for svc in ("media_play", "media_pause", "media_next_track", "volume_set"):
            self.hass.services.async_register("media_player", svc, self._recorder(svc))
        self.set_state("media_player.every_room", "playing", volume_level=0.5)
        self.set_state("media_player.kitchen", "idle")
        self.set_state("media_player.living_room_voice", "idle")
        self.room = FakeRoom()

    def _recorder(self, svc):
        async def _rec(call):
            self.media.append((svc, dict(call.data)))
        return _rec

    def set_state(self, eid, state, **attrs):
        self.hass.states.async_set(eid, state, attrs)

    def say(self, text, device="dev-living"):
        return asyncio.run(voice.handle(self.hass, self.coord, text, device_id=device,
                                        room=self.room, entity_for=lambda h, pid: ENTITY.get(pid)))

    def backend(self, name):
        return [c for c in self.client.calls if c[0] == name]


class Words(unittest.TestCase):
    def test_the_familys_sentences(self):
        table = {
            "Skip": "skip", "skip this song": "skip", "next song": "skip",
            "Pause": "pause", "Stop the music": "pause", "stop playing music": "pause",
            "Resume": "resume", "resume the music": "resume", "keep playing": "resume",
            "play music": "resume", "Play the radio": "resume", "play some music": "resume",
            "Turn it down": "volume_down", "turn down the music": "volume_down",
            "Turn it up": "volume_up", "a little louder": "volume_up",
            "set the volume to 30 percent": "volume_set",
            "What's playing?": "whats_playing", "what song is this": "whats_playing",
            "who sings this": "whats_playing",
            "Stop the DJ for a while": "dj_off", "turn off the DJ": "dj_off",
            "tell the dj to be quiet for 20 minutes": "dj_off",
            "Turn the DJ back on": "dj_on", "Is the DJ on or off right now": "dj_status",
            "is the dj still off": "dj_status", "bring back the dj": "dj_on",
            "What Pandora stations do I have?": "stations", "list my stations": "stations",
            "Which stations have I got saved on Pandora": "stations",
            "Any Pandora stations saved?": "stations",
            "Go back to my normal radio station": "normal", "back to my regular radio": "normal",
            "Play Lumen Row": "request", "Play Black by Pine Harbor": "request",
            "Play some Christmas music": "request", "Play some relaxing music": "request",
            "I love this song": "request", "I don't like this song": "request",
            "Play more like this": "request", "Play my Iron Hollow station on Pandora": "request",
            "Announce after 8 PM that Rufus needs to go outside": "request",
            "back to normal": "request",
        }
        for text, kind in table.items():
            self.assertEqual(voice.classify(voice.normalize(text))[0], kind, text)

    def test_how_long_the_dj_is_quiet(self):
        self.assertEqual(voice.quiet_minutes("for a while"), 60)
        self.assertEqual(voice.quiet_minutes("for 20 minutes"), 20)
        self.assertEqual(voice.quiet_minutes("for two hours"), 120)
        self.assertIsNone(voice.quiet_minutes(None))
        _k, info = voice.classify(voice.normalize("Stop the DJ for a while."))
        self.assertEqual(voice.quiet_minutes(info.get("dur", "").strip()), 60)

    def test_the_trigger_sentences_are_plain_templates(self):
        for s in voice.TRIGGER_SENTENCES:
            self.assertNotRegex(s, r"[.,!?;:]", s)
            self.assertEqual(s, s.lower(), s)
            self.assertEqual(s.count("("), s.count(")"), s)
            self.assertEqual(s.count("["), s.count("]"), s)


class Transport(Base):
    def test_skip_pause_and_volume_act_on_the_parlorwave_speaker(self):
        self.assertTrue(self.say("Skip")["handled"])
        self.assertTrue(self.say("Turn it down")["handled"])
        self.assertTrue(self.say("Pause")["handled"])
        self.assertEqual(self.media, [
            ("media_next_track", {"entity_id": "media_player.every_room"}),
            ("volume_set", {"entity_id": "media_player.every_room", "volume_level": 0.42}),
            ("media_pause", {"entity_id": "media_player.every_room"})])
        self.assertEqual(self.client.calls, [])         # no backend, no model

    def test_resume_tells_the_backend_a_person_pressed_play(self):
        self.set_state("media_player.every_room", "paused")
        self.assertTrue(self.say("Resume the music")["handled"])
        self.assertEqual(self.media, [("media_play", {"entity_id": "media_player.every_room"})])
        self.assertEqual(self.backend("listener_play"), [("listener_play", WHOLE)])

    def test_with_no_parlorwave_music_on_home_assistant_answers(self):
        self.set_state("media_player.every_room", "idle")
        r = self.say("Pause")
        self.assertEqual((r["handled"], r["native"]), (False, "HassMediaPause"))
        self.assertEqual(self.media, [])
        self.assertEqual(self.say("Skip")["native"], "HassMediaNext")

    def test_whats_playing_is_the_song_on_the_speaker(self):
        self.assertEqual(self.say("What's playing?")["reply"], "This is Ophelia by Lumen Row.")
        self.client.card = {"queue_id": WHOLE, "state": "playing", "kind": "dj",
                            "title": "DJ break"}
        self.assertEqual(self.say("what is this")["reply"],
                         "That's the DJ break on ParlorWave Radio.")


class Speaker(Base):
    def test_never_the_voice_device_and_never_another_rooms_session(self):
        # the voice device's own player plays in the living room: not ParlorWave's speaker
        self.set_state("media_player.living_room_voice", "playing")
        self.say("Play Lumen Row")
        self.assertEqual(self.backend("voice_play")[0][2], WHOLE)

    def test_a_parlorwave_speaker_playing_in_this_room_comes_first(self):
        self.client.players[1]["state"] = "playing"
        self.set_state("media_player.kitchen", "playing", volume_level=0.3)
        self.room.device_area = "kitchen"
        self.say("Skip")
        self.assertEqual(self.media, [("media_next_track", {"entity_id": "media_player.kitchen"})])

    def test_a_named_speaker_wins_and_its_name_is_not_the_request(self):
        self.say("Play Lumen Row in the kitchen")
        self.assertEqual(self.backend("voice_play")[0][1:3], ("play lumen row", KITCHEN))

    def test_another_player_named_is_not_parlorwaves(self):
        self.set_state("media_player.family_room_tv", "idle", friendly_name="Family Room TV")
        r = self.say("Play cartoons on the family room tv")
        self.assertEqual((r["handled"], r["delegate"]), (False, True))
        self.assertEqual(self.client.calls, [])


class Requests(Base):
    def test_play_now_first(self):
        r = self.say("Play Lumen Row")
        self.assertEqual(r["reply"], "Playing Lumen Row from Pandora.")
        self.assertEqual(self.backend("voice_play"), [("voice_play", "Play Lumen Row", WHOLE, True)])
        self.assertEqual(self.backend("mix"), [])

    def test_everything_else_is_the_request_line_as_a_listener(self):
        self.client.strict_answer = {"handled": False, "reason": "not_play_now"}
        self.client.mix_answer = {"handled": True, "ok": True,
                                  "reply": "Starting your Pandora station “Iron Hollow + more”."}
        r = self.say("Play my Iron Hollow station on Pandora")
        self.assertEqual(r["reply"], "Starting your Pandora station “Iron Hollow + more”.")
        self.assertEqual(self.backend("mix"),
                         [("mix", "Play my Iron Hollow station on Pandora", WHOLE, False,
                           "assist_unattributed")])

    def test_a_question_is_answered_by_the_next_words_not_read_as_skip(self):
        self.client.strict_answer = {"handled": False, "reason": "not_play_now"}
        self.client.mix_answer = {"handled": True, "ok": True, "reason": "clarify",
                                  "reply": "Want a jazz song next, or should I work more jazz "
                                           "into the rotation?"}
        self.say("play jazz in the rotation")
        self.client.mix_answer = {"handled": True, "ok": True, "reply": "Okay: a jazz song next."}
        r = self.say("next")
        self.assertEqual(r["reply"], "Okay: a jazz song next.")
        self.assertEqual(self.media, [])
        # answered: the next "next" is a skip again
        self.say("next")
        self.assertEqual(self.media, [("media_next_track", {"entity_id": "media_player.every_room"})])

    def test_an_announcement_for_now_is_sent(self):
        self.client.strict_answer = {"handled": False}
        self.client.mix_answer = {"handled": True, "ok": True, "announce_now": True,
                                  "message": "Rufus needs to go outside"}
        r = self.say("Announce that Rufus needs to go outside")
        self.assertEqual(self.backend("announce"), [("announce", "Rufus needs to go outside", "now")])
        self.assertEqual(r["reply"], "Okay, I'll announce: Rufus needs to go outside")

    def test_an_announcement_for_a_paused_speaker_is_refused_in_words(self):
        from custom_components.parlorwave_radio.api import RefusedError

        async def refuse(text, request_id, delivery=None):
            self.client.calls.append(("announce", text, delivery))
            raise RefusedError("dj_speaker_not_playing", status=409)
        self.client.announce_request = refuse
        self.client.strict_answer = {"handled": False}
        self.client.mix_answer = {"handled": True, "ok": True, "announce_now": True,
                                  "message": "Rufus needs to go outside"}
        r = self.say("Announce that Rufus needs to go outside")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reply"], "The speaker the DJ is on isn't playing right now, so I didn't send "
                                     "it, and I won't send it to another speaker. If you moved the music, "
                                     "the DJ keeps the paused speaker for up to half an hour.")

    def test_cancel_that_right_after_parlorwave_answered_is_parlorwaves(self):
        self.client.strict_answer = {"handled": False}
        self.client.mix_answer = {"handled": True, "ok": True,
                                  "reply": "Scheduled: “Dinner” Saturday at 9:00 PM."}
        self.say("Announce on Saturday at 9 PM that dinner is ready")
        self.client.mix_answer = {"handled": True, "ok": True,
                                  "reply": "Okay, “Dinner” is off the announcements calendar."}
        r = self.say("cancel that")
        self.assertEqual(r["reply"], "Okay, “Dinner” is off the announcements calendar.")
        self.assertEqual(self.backend("mix")[-1][1], "cancel that")
        # on another device, or with nothing of ParlorWave's said: not ours
        before = len(self.backend("mix"))
        r = self.say("cancel that", device="dev-office")
        self.assertEqual((r["handled"], r["delegate"]), (False, True))
        self.assertEqual(len(self.backend("mix")), before)

    def test_words_that_are_nobodys_go_to_the_agent(self):
        self.client.strict_answer = {"handled": False}
        r = self.say("turn on the porch light")
        self.assertEqual((r["handled"], r["delegate"]), (False, True))

    def test_normal_radio_and_stations(self):
        self.assertEqual(self.say("Go back to my normal radio station")["reply"],
                         "Back to your radio.")
        self.assertEqual(self.backend("voice_normal"), [("voice_normal", WHOLE)])
        self.assertIn("Iron Hollow", self.say("What Pandora stations do I have?")["reply"])


class DjQuiet(Base):
    def test_is_the_dj_on(self):
        self.coord.data = {"dj_settings": {"speech_enabled": True}}
        self.assertEqual(self.say("Is the DJ on or off right now?")["reply"], "The DJ is on.")
        self.coord.data = {"dj_settings": {"speech_enabled": False}}
        self.assertEqual(self.say("is the dj still off")["reply"],
                         "The DJ is off until you turn it back on.")

    def test_a_question_that_is_no_action_gets_the_music_systems_state(self):
        self.coord.data = {"dj_settings": {"speech_enabled": True}}
        ctx = asyncio.run(voice.music_context(self.hass, self.coord, "dev-living"))
        self.assertEqual(ctx, {"speaker": "Every-room speaker",
                               "now_playing": "This is Ophelia by Lumen Row.",
                               "dj": "The DJ is on.",
                               "stations": "You have one Pandora station: Iron Hollow + more."})

    def test_for_a_while_is_an_hour_and_back_on_cancels_it(self):
        r = self.say("Stop the DJ for a while")
        self.assertEqual(r["reply"], "Okay, no DJ for an hour. The music keeps playing.")
        self.assertEqual(self.backend("dj_speech"), [("dj_speech", False)])
        vs = voice.state_of(self.hass)
        self.assertIsNotNone(vs.quiet_until)
        r = self.say("Turn the DJ back on")
        self.assertEqual(r["reply"], "The DJ is back on.")
        self.assertEqual(self.backend("dj_speech")[-1], ("dj_speech", True))
        self.assertIsNone(vs.quiet_until)


if __name__ == "__main__":
    unittest.main()
