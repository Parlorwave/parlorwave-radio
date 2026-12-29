"""Natural follow-ups through Assist: "which one?" answered by
just the name.

Assist hands ParlorWave only the words its sentence trigger knows, so a bare
answer ("Copper Tide") went to the conversation agent, which never saw the
question. Pinned:

  * a ParlorWave question that names its answers registers ONE extra
    sentence trigger for just those answers (and "the first one", ...);
  * an answer from the device AND conversation that were asked is
    ParlorWave's; the same words from another device, another conversation
    or after the question expired go to the pipeline's agent, untouched;
  * an answer, any other ParlorWave reply on that device, or expiry
    removes the trigger; two devices asked share one trigger;
  * names are written the ways speech-to-text spells them, and a name that
    is already one of ParlorWave's own sentences is left to it.
Every name and id is invented.
"""
import asyncio
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_voice_ha import ENTITY, WHOLE, Base  # noqa: E402

from custom_components.parlorwave_radio import voice  # noqa: E402

QUESTION = {"handled": True, "ok": True, "reason": "clarify",
            "reply": "“Night Drive” by Marlow Bay, or by Copper Tide?",
            "answers": ["Marlow Bay", "Long Way Home", "Copper Tide"]}
LINED_UP = {"handled": True, "ok": True, "reply": "Up next from Pandora: “Night Drive” by Copper Tide."}


class FollowUp(Base):
    def setUp(self):
        super().setUp()
        self.registered = []      # [sentences, callback, unsubscribed?]
        vs = voice.state_of(self.hass)
        vs.register_fn = self._register
        self.vs = vs
        self.client.strict_answer = {"handled": False, "reason": "song_ambiguous", "defer": True}
        p = mock.patch("custom_components.parlorwave_radio._coordinator",
                       return_value=self.coord)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(voice, "Room", lambda hass: self.room)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch("custom_components.parlorwave_radio.entity.ma_entity_for",
                       lambda h, pid: ENTITY.get(pid))
        p.start()
        self.addCleanup(p.stop)

    def _register(self, hass, sentences, callback):
        rec = [list(sentences), callback, False]
        self.registered.append(rec)

        def unsub():
            rec[2] = True
        return unsub

    def live(self):
        return [r for r in self.registered if not r[2]]

    def ask(self, device="dev-living", conv="conv-1"):
        self.client.mix_answer = QUESTION
        r = asyncio.run(voice.handle(self.hass, self.coord, "play night drive", device_id=device,
                                     room=self.room, entity_for=lambda h, pid: ENTITY.get(pid),
                                     conversation_id=conv))
        self.assertEqual(r["reply"], QUESTION["reply"])
        return r

    def answer(self, text, device="dev-living", conv="conv-1", agent_id="conversation.llm"):
        live = self.live()
        self.assertEqual(len(live), 1)
        ui = SimpleNamespace(text=text, device_id=device, conversation_id=conv,
                             agent_id=agent_id, context=None, language="en",
                             satellite_id=None)
        with mock.patch.object(voice, "_agent",
                               new=mock.AsyncMock(return_value="The agent answered.")) as ag:
            out = asyncio.run(live[0][1](ui, None))
        return out, ag

    def test_the_question_listens_for_its_answers_only(self):
        self.ask()
        [sentences, _cb, _gone] = self.live()[0]
        self.assertIn("[i mean|it's|its|the one by|by|the] copper tide [one|version] [please]",
                      sentences)
        self.assertIn("[the] (first|second|last|other) [one]", sentences)
        self.assertFalse(any("{" in s for s in sentences))     # no wildcard, ever

    def test_the_bare_name_from_the_asked_conversation_is_parlorwaves(self):
        self.ask()
        self.client.mix_answer = LINED_UP
        out, ag = self.answer("Copper Tide")
        self.assertEqual(out, LINED_UP["reply"])
        self.assertEqual(self.backend("mix")[-1][1:3], ("Copper Tide", WHOLE))
        ag.assert_not_called()
        self.assertEqual(self.live(), [])          # answered: listening stops

    def test_the_same_words_elsewhere_go_to_the_agent(self):
        self.ask()
        before = len(self.backend("mix"))
        for kw in ({"conv": "conv-2"}, {"device": "dev-office"}):
            with self.subTest(**kw):
                out, ag = self.answer("Copper Tide", **kw)
                self.assertEqual(out, "The agent answered.")
                ag.assert_called_once()
        self.assertEqual(len(self.backend("mix")), before)
        self.assertEqual(len(self.live()), 1)      # the asked device still may answer

    def test_an_expired_question_is_nobodys(self):
        self.ask()
        self.vs.pending["dev-living"].until = time.time() - 1
        out, ag = self.answer("Copper Tide")
        self.assertEqual(out, "The agent answered.")
        self.assertNotIn("dev-living", self.vs.pending)

    def test_any_other_reply_on_that_device_ends_the_wait(self):
        self.ask()
        self.client.mix_answer = {"handled": True, "ok": True, "reply": "Okay, more jazz."}
        self.say("more jazz please")
        self.assertEqual(self.live(), [])

    def test_two_devices_asked_share_one_trigger(self):
        self.ask()
        self.ask(device="dev-kitchen", conv="conv-k")
        self.assertEqual(len(self.live()), 1)
        self.client.mix_answer = LINED_UP
        out, _ag = self.answer("the second one", device="dev-kitchen", conv="conv-k")
        self.assertEqual(out, LINED_UP["reply"])
        self.assertEqual(list(self.vs.pending), ["dev-living"])
        self.assertEqual(len(self.live()), 1)

    def test_no_conversation_or_no_answers_registers_nothing(self):
        self.ask(conv=None)
        self.assertEqual(self.registered, [])
        self.client.mix_answer = {**QUESTION, "answers": []}
        asyncio.run(voice.handle(self.hass, self.coord, "play night drive", device_id="d",
                                 room=self.room, entity_for=lambda h, pid: ENTITY.get(pid),
                                 conversation_id="c"))
        self.assertEqual(self.registered, [])

    def test_unload_forgets_every_question(self):
        self.ask()
        self.vs.forget_all()
        self.assertEqual(self.live(), [])


class Spellings(unittest.TestCase):
    def test_names_as_speech_to_text_writes_them(self):
        got = voice._spellings
        self.assertEqual(got("Marée Haute"), ["marée haute", "maree haute"])
        self.assertEqual(got("Hounds N' Harbors"), ["hounds n' harbors", "hounds n harbors"])
        self.assertEqual(got("Q/RT"), ["q rt", "q/rt", "q/rt.", "qrt"])
        self.assertEqual(got("Pine & Fable"), ["pine and fable"])

    def test_a_name_that_is_already_a_parlorwave_sentence_is_left_to_it(self):
        self.assertEqual(voice.answer_sentences(["Skip", "Never Mind", "Play"]), [])
        self.assertEqual(len(voice.answer_sentences(["Skip", "Marlow Bay"])), 2)


if __name__ == "__main__":
    unittest.main()
