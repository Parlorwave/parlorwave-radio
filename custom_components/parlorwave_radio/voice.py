"""Universal Voice Control V1 (2026-12-07): ParlorWave through Assist.

People talk to the home's voice devices the way they would talk to a
smart speaker -- "Play Lumen Row", "Skip", "Turn it down", "I love this
song", "Stop the DJ for a while", "Announce after 8 PM that the dog needs to go
outside" -- without the panel, without special wording and without naming
ParlorWave. Two doors lead here, and both end in `handle`:

- ONE sentence trigger (registered only while Voice Control is turned on
  in Settings; opt-in), which Assist runs before the
  conversation agent. Ordinary transport and the fixed phrases are answered
  at once, with no language model. When the words are not ParlorWave's (a
  TV named, "pause" with no ParlorWave music on), the trigger hands them to
  Home Assistant's own media intent or to the pipeline's own agent.
- One LLM tool (llm.py) for everything the trigger's sentences miss.

What ParlorWave does with the words is the backend's: the Request Line
(POST /mix) reads mixes, songs NEXT, ratings, service stations and
announcements, and POST /voice/play plays something NOW. Transport is Home
Assistant's own media_player services on the ParlorWave speaker's Music
Assistant entity. Nothing here is an administrator: a voice has no user, so
it is "assist_unattributed" (mix_caller), and only a listener's controls are
offered.

Which speaker: one named in the words ("in the kitchen"), else the
ParlorWave speaker in the voice device's own room that is playing, else the
DJ's selected speaker. Never the voice device itself unless it is named,
and never a speaker playing in another room.
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Awaitable, Callable

_LOGGER = logging.getLogger(__name__)

DOMAIN = "parlorwave_radio"
CALLER = "assist_unattributed"
#: a ParlorWave question is answered by the next words from the same device
#: within this long
QUESTION_TTL_S = 120.0
#: "Stop the DJ for a while"
DJ_QUIET_DEFAULT_MIN = 60
DJ_QUIET_MAX_MIN = 12 * 60
VOLUME_STEP = 0.08

# --- the words -------------------------------------------------------------------------

_LEAD = re.compile(r"^(?:(?:hey|ok|okay|yo)\s+)?(?:please\s+)?")
_POLITE_TAIL = re.compile(r"(?:\s*,?\s+(?:please|thanks|thank you|for me))+$")


def normalize(text: str) -> str:
    t = str(text or "").replace("’", "'").replace("‘", "'").strip().lower()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[.!?,;]+$", "", t).strip()
    t = _LEAD.sub("", t, count=1)
    t = _POLITE_TAIL.sub("", t)
    return t.strip(" ,")


_MUSIC = r"(?:the\s+)?(?:music|song|track|radio|tunes|playback|this(?:\s+song)?|it|that)"
_CAN = r"(?:(?:can|could|would|will)\s+you\s+)?"

FIXED: list[tuple[str, re.Pattern[str]]] = [
    ("skip", re.compile(rf"^{_CAN}(?:skip(?:\s+{_MUSIC}|\s+ahead|\s+this\s+one)?|next(?:\s+(?:song|track))?|"
                        r"(?:play\s+)?(?:the\s+)?next\s+(?:song|track)|go\s+to\s+the\s+next\s+(?:song|track)|"
                        r"skip\s+to\s+the\s+next\s+(?:song|track))$")),
    ("pause", re.compile(rf"^{_CAN}(?:pause(?:\s+{_MUSIC})?|stop\s+{_MUSIC}|stop\s+playing(?:\s+music)?|"
                         r"(?:turn|shut)\s+(?:off\s+the\s+music|the\s+music\s+off)|hold\s+the\s+music)$")),
    ("resume", re.compile(rf"^{_CAN}(?:resume(?:\s+{_MUSIC})?|unpause(?:\s+{_MUSIC})?|"
                          rf"continue(?:\s+{_MUSIC}|\s+playing)?|keep\s+playing|"
                          r"(?:start|turn)\s+the\s+music\s+(?:back\s+on|again)|"
                          r"(?:turn\s+)?(?:the\s+)?music\s+back\s+on|play\s+the\s+music\s+again|"
                          r"start\s+(?:the\s+music|playing)\s+again|"
                          r"play(?:\s+(?:some|the|my))?\s+(?:music|radio|parlorwave)|play)$")),
    ("volume_down", re.compile(rf"^{_CAN}(?:turn\s+(?:it|this|that|the\s+music|the\s+volume|the\s+radio)\s+down|"
                               r"turn\s+down\s+(?:the\s+)?(?:music|volume|radio|it)|lower\s+the\s+(?:volume|music)|"
                               r"(?:make\s+it\s+)?(?:a\s+(?:bit|little)\s+)?(?:quieter|softer)|volume\s+down|"
                               r"(?:music|it'?s)\s+(?:is\s+)?too\s+loud)(?:\s+a\s+(?:bit|little|notch))?$")),
    ("volume_up", re.compile(rf"^{_CAN}(?:turn\s+(?:it|this|that|the\s+music|the\s+volume|the\s+radio)\s+up|"
                             r"turn\s+up\s+(?:the\s+)?(?:music|volume|radio|it)|raise\s+the\s+(?:volume|music)|"
                             r"(?:make\s+it\s+)?(?:a\s+(?:bit|little)\s+)?louder|volume\s+up|crank\s+it(?:\s+up)?|"
                             r"pump\s+it\s+up)(?:\s+a\s+(?:bit|little|notch))?$")),
    ("volume_set", re.compile(rf"^{_CAN}(?:set|turn|put)\s+(?:the\s+)?(?:volume|music)\s+(?:to|at)\s+"
                              r"(?P<pct>\d{1,3})(?:\s*(?:%|percent))?$")),
    ("whats_playing", re.compile(r"^(?:what(?:'s|\s+is)\s+(?:playing|this(?:\s+song)?|the\s+song|that\s+song|on)"
                                 r"(?:\s+(?:right\s+)?now)?|what\s+song\s+is\s+(?:this|that|playing)(?:\s+now)?|"
                                 r"who\s+(?:is\s+this|sings\s+this(?:\s+song)?|is\s+singing|is\s+playing)|"
                                 r"what(?:'s|\s+is)\s+the\s+name\s+of\s+this\s+song|name\s+this\s+song|"
                                 r"whats\s+playing)$")),
    ("dj_status", re.compile(r"^(?:is\s+the\s+dj\s+(?:on|off|talking|muted|quiet)(?:\s+or\s+(?:off|on|not))?"
                             r"(?:\s+(?:right\s+)?now|\s+tonight)?|is\s+the\s+dj\s+still\s+(?:off|on|quiet)|"
                             r"(?:when|what\s+time)\s+(?:is|does)\s+the\s+dj\s+(?:coming\s+back|come\s+back|back\s+on))$")),
    ("dj_on", re.compile(rf"^{_CAN}(?:turn|switch|put)\s+(?:the\s+)?dj\s+(?:back\s+)?on|"
                         rf"{_CAN}turn\s+(?:back\s+)?on\s+the\s+dj|(?:bring|let)\s+(?:back\s+)?the\s+dj"
                         r"(?:\s+back)?(?:\s+in)?|(?:start|resume|unmute|unpause)\s+the\s+dj(?:\s+again)?|"
                         r"the\s+dj\s+can\s+(?:talk|come\s+back)(?:\s+again)?(?:\s+now)?|dj\s+back\s+on|"
                         r"let\s+the\s+dj\s+talk(?:\s+again)?$")),
    ("dj_off", re.compile(rf"^{_CAN}(?:(?:stop|mute|pause|silence|disable|quiet)\s+the\s+dj(?:\s+talking)?|"
                          r"turn\s+(?:off\s+the\s+dj|the\s+dj\s+off)|"
                          r"(?:tell|have)\s+the\s+dj\s+to\s+(?:be\s+quiet|stop\s+talking|take\s+a\s+break)|"
                          r"the\s+dj\s+(?:can\s+)?(?:be\s+quiet|stop\s+talking|take\s+a\s+break)|no\s+more\s+dj|"
                          r"no\s+(?:more\s+)?dj\s+(?:talk|breaks))"
                          r"(?P<dur>\s+(?:for\s+.+|until\s+.+|tonight|today|right\s+now|now))?$")),
    ("stations", re.compile(r"^(?:what|which)\s+(?:(?:pandora|music|radio)\s+)?stations\s+(?:do\s+i|do\s+we|"
                            r"have\s+i\s+got|have\s+we\s+got|are\s+saved|are\s+on\s+pandora)"
                            r"(?:\s+have)?(?:\s+saved)?(?:\s+on\s+pandora)?|"
                            r"(?:do\s+(?:i|we)\s+have\s+)?any\s+pandora\s+stations(?:\s+saved)?|"
                            r"(?:list|tell\s+me)\s+(?:my|our)\s+(?:pandora\s+)?stations|"
                            r"what\s+are\s+(?:my|our)\s+(?:pandora\s+)?stations$")),
    ("normal", re.compile(r"^(?:go\s+|switch\s+|get\s+)?back\s+to\s+(?:my|our|the)\s+(?:normal|regular|usual)\s+"
                          r"(?:radio(?:\s+station)?|station|music|programming)|"
                          r"(?:play|resume|put\s+on)\s+(?:my|our|the)\s+(?:normal|regular|usual)\s+"
                          r"(?:radio(?:\s+station)?|station|music)|"
                          r"return\s+to\s+(?:my|our|the)\s+(?:normal|regular|usual)\s+(?:radio|station)$")),
]

_PLAY_VERB = re.compile(r"^(?:(?:can|could|would|will)\s+you\s+)?(?:play|put\s+on|throw\s+on|spin|"
                        r"i\s+want\s+to\s+hear|i'?d\s+like\s+to\s+hear|i\s+wanna\s+hear|let\s+me\s+hear|"
                        r"let'?s\s+hear|queue\s+up)\b")
#: words that only mean something right after ParlorWave answered on this device
_FOLLOW_UP = re.compile(r"^(?:(?:no\s*,?\s*)?(?:cancel|undo|scratch|delete|remove|drop)\s+(?:that|it|the\s+last\s+one)|"
                        r"take\s+(?:that|it)\s+back|never\s*mind|nevermind|forget\s+(?:that|it)|"
                        r"yes|yeah|yep|sure|ok(?:ay)?|no|nope|do\s+it|go\s+ahead)$")
_TRANSPORT = {"skip", "pause", "resume", "volume_down", "volume_up", "volume_set"}
_NATIVE = {"skip": "HassMediaNext", "pause": "HassMediaPause", "resume": "HassMediaUnpause"}


def classify(text: str) -> tuple[str, dict[str, Any]]:
    """("skip" | "pause" | ... | "request", details) for normalized words."""
    for kind, rx in FIXED:
        m = rx.match(text)
        if m:
            got = {k: v for k, v in m.groupdict().items() if v}
            return kind, got
    return "request", {}


_NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
              "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45,
              "forty-five": 45, "a couple of": 2, "a couple": 2, "a few": 3, "half an": 0.5}


def quiet_minutes(dur: str | None, now_local: Any = None) -> int | None:
    """How long "stop the DJ ..." lasts, in minutes. None: until turned back
    on ("turn off the DJ"); "for a while" is an hour."""
    d = str(dur or "").strip()
    if not d:
        return None
    if re.fullmatch(r"for\s+(?:a\s+(?:while|bit|little\s+while)|now|the\s+moment|a\s+minute)", d):
        return DJ_QUIET_DEFAULT_MIN
    m = re.fullmatch(r"for\s+(?:the\s+next\s+)?(?P<n>\d{1,3}|" + "|".join(
        sorted(map(re.escape, _NUM_WORDS), key=len, reverse=True)) +
        r")\s+(?P<u>minutes?|mins?|hours?|hrs?)", d)
    if m:
        n = float(m.group("n")) if m.group("n").isdigit() else float(_NUM_WORDS[m.group("n")])
        mins = n * (60 if m.group("u").startswith(("h",)) else 1)
        return int(max(1, min(DJ_QUIET_MAX_MIN, round(mins))))
    if re.fullmatch(r"for\s+an?\s+hour|for\s+one\s+hour", d):
        return 60
    if re.fullmatch(r"(?:for\s+)?(?:tonight|the\s+(?:night|evening)|for\s+the\s+rest\s+of\s+the\s+"
                    r"(?:night|evening|day)|today|the\s+rest\s+of\s+the\s+day|until\s+tomorrow(?:\s+morning)?)",
                    d):
        if now_local is None:
            return DJ_QUIET_MAX_MIN
        end = now_local.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return int(max(1, min(DJ_QUIET_MAX_MIN, (end - now_local).total_seconds() // 60)))
    if d in ("now", "right now"):
        return DJ_QUIET_DEFAULT_MIN
    return DJ_QUIET_DEFAULT_MIN


def is_play_request(text: str) -> bool:
    return bool(_PLAY_VERB.match(text))


# --- the speaker -----------------------------------------------------------------------

@dataclass
class Target:
    queue_id: str
    entity_id: str | None
    name: str
    state: str | None
    how: str          # named | room | selected | station


_WHERE = re.compile(r"\s+(?:on|in|through|to|in\s+the|on\s+the|through\s+the)\s+"
                    r"(?:the\s+)?(?P<n>[a-z0-9' ]{2,40}?)(?:\s+(?:speakers?|tv|television))?$")


def _key(s: Any) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(s or "").lower().replace("'", "")))


class Room:
    """Home Assistant's registries, read lazily (absent in the stdlib
    harness: then no room is known and nothing is excluded by device)."""

    def __init__(self, hass: Any) -> None:
        self.hass = hass

    def _regs(self):
        try:
            from homeassistant.helpers import (area_registry as ar, device_registry as dr,
                                               entity_registry as er)
            return ar.async_get(self.hass), dr.async_get(self.hass), er.async_get(self.hass)
        except Exception:  # noqa: BLE001
            return None, None, None

    def area_of_device(self, device_id: str | None) -> str | None:
        _ar, dr, _er = self._regs()
        if not (dr and device_id):
            return None
        dev = dr.async_get(device_id)
        return getattr(dev, "area_id", None) if dev else None

    def area_of_entity(self, entity_id: str | None) -> str | None:
        _ar, dr, er = self._regs()
        if not (er and entity_id):
            return None
        ent = er.async_get(entity_id)
        if ent is None:
            return None
        if getattr(ent, "area_id", None):
            return ent.area_id
        if dr and getattr(ent, "device_id", None):
            dev = dr.async_get(ent.device_id)
            return getattr(dev, "area_id", None) if dev else None
        return None

    def area_name(self, area_id: str | None) -> str:
        ar, _dr, _er = self._regs()
        if not (ar and area_id):
            return ""
        a = ar.async_get_area(area_id)
        return getattr(a, "name", "") if a else ""

    def voice_device_keys(self) -> set[str]:
        """Names and entity stems of every Assist voice device, so the
        voice device's own speaker is never ParlorWave's unless named."""
        out: set[str] = set()
        try:
            states = self.hass.states.async_all("assist_satellite")
        except Exception:  # noqa: BLE001
            states = []
        _ar, dr, er = self._regs()
        for st in states:
            eid = st.entity_id
            stem = eid.split(".", 1)[1]
            stem = re.sub(r"_assist_satellite$", "", stem)
            out.add("stem:" + stem)
            name = (st.attributes or {}).get("friendly_name")
            if name:
                out.add("name:" + _key(re.sub(r"\s+assist\s+satellite$", "", str(name), flags=re.I)))
            if er is not None and dr is not None:
                ent = er.async_get(eid)
                dev = dr.async_get(ent.device_id) if ent and getattr(ent, "device_id", None) else None
                for nm in (getattr(dev, "name", None), getattr(dev, "name_by_user", None)):
                    if nm:
                        out.add("name:" + _key(nm))
                for conn in getattr(dev, "connections", None) or ():
                    out.add("conn:" + str(conn[1]).lower().replace(":", "")[-6:])
        return out


def _is_voice_device(player: dict[str, Any], entity_id: str | None, keys: set[str]) -> bool:
    stem = entity_id.split(".", 1)[1] if entity_id else ""
    if stem and any(k == "stem:" + stem or (k.startswith("stem:") and stem.startswith(k[5:]))
                    for k in keys):
        return True
    if "name:" + _key(player.get("display_name") or player.get("name")) in keys:
        return True
    pid = str(player.get("player_id") or "").lower()
    return any(k.startswith("conn:") and len(k) > 7 and pid.endswith(k[5:]) for k in keys)


async def resolve_target(hass: Any, coordinator: Any, text: str, device_id: str | None, *,
                         room: Room | None = None,
                         entity_for: Callable[[Any, str], str | None] | None = None
                         ) -> tuple[Target | None, str, str | None]:
    """(target, words without the speaker, a named speaker that is NOT a
    ParlorWave one -- the words then belong to someone else)."""
    from .entity import ma_entity_for
    ent_of = entity_for or ma_entity_for
    room = room or Room(hass)
    try:
        outs = await coordinator.client.outputs()
    except Exception:  # noqa: BLE001
        outs = {}
    players = [p for p in (outs.get("outputs") or []) if isinstance(p, dict) and p.get("player_id")]
    selected = outs.get("selected")
    keys = room.voice_device_keys()
    rows = []
    for p in players:
        eid = ent_of(hass, str(p["player_id"]))
        st = hass.states.get(eid) if eid else None
        rows.append({"p": p, "eid": eid, "state": st.state if st else p.get("state"),
                     "area": room.area_of_entity(eid), "voice": _is_voice_device(p, eid, keys)})

    def target(r: dict, how: str) -> Target:
        return Target(str(r["p"]["player_id"]), r["eid"],
                      str(r["p"].get("display_name") or r["p"].get("name") or r["p"]["player_id"]),
                      r["state"], how)

    # 1. a speaker named in the words
    m = _WHERE.search(text)
    if m:
        want = _key(m.group("n"))
        for r in rows:
            names = {_key(r["p"].get("display_name")), _key(r["p"].get("name"))}
            names |= {n + " speaker" for n in names}
            if want in names or (r["area"] and want == _key(room.area_name(r["area"]))
                                 and not r["voice"]):
                return target(r, "named"), text[:m.start()].strip(), None
        if _names_other_player(hass, want):
            return None, text, want
    # 2. the voice device's own room, where a ParlorWave speaker is playing
    area = room.area_of_device(device_id)
    if area:
        here = [r for r in rows if r["area"] == area and not r["voice"]
                and r["state"] in ("playing", "paused")]
        if len(here) == 1:
            return target(here[0], "room"), text, None
    # 3. the DJ's selected speaker
    for r in rows:
        if r["p"]["player_id"] == selected:
            return target(r, "selected"), text, None
    return None, text, None


def _names_other_player(hass: Any, want: str) -> bool:
    """Do the words name a player that is not ParlorWave's ("on the TV",
    "on the family room TV")? Whole names only."""
    if want in ("tv", "television", "the tv"):
        return True
    try:
        states = hass.states.async_all("media_player")
    except Exception:  # noqa: BLE001
        return False
    for st in states:
        name = _key((st.attributes or {}).get("friendly_name") or st.entity_id.split(".", 1)[1])
        short = re.sub(r"\s+(?:tv|television|speaker|speakers|media player)$", "", name)
        if want and want in (name, short):
            return True
    return False


# --- memory: a question waiting, and the DJ's quiet time ------------------------------

@dataclass
class Pending:
    """ParlorWave asked this voice device which one ("“Night Drive” by Lumen
    Row, or by Pine Harbor?"): its answer is listened for, on THAT
    conversation only, until `until`."""
    conversation_id: str
    answers: list[str]
    until: float


class VoiceState:
    """Per Home Assistant: which voice devices were just asked a question,
    and when a "for a while" DJ quiet ends (persisted, so a restart turns
    the DJ back on on time).

    THE ANSWER TRIGGER. Assist hands ParlorWave only the words its sentence
    trigger knows, so "Copper Tide" on its own -- the natural answer to
    "which one?" -- went to the conversation agent, which never saw the
    question. While a question is pending, ONE extra sentence trigger
    listens for its answers (the options' names, "the first one", ...) and
    nothing else. A match from the device and conversation that were asked
    is ParlorWave's answer; the same words anywhere else go on to the
    pipeline's agent. It is rebuilt when the questions change and removed
    when the last is answered, superseded or expires (QUESTION_TTL_S);
    nothing about it is stored."""

    STORE_KEY = f"{DOMAIN}.voice"

    def __init__(self, hass: Any) -> None:
        self.hass = hass
        self.asked: dict[str, float] = {}
        self.spoke: dict[str, float] = {}
        self.pending: dict[str, Pending] = {}
        self.quiet_until: float | None = None
        self._unsub: Callable[[], None] | None = None
        self._store = None
        self._answer_unsub: Callable[[], None] | None = None
        self._expiry_unsub: Callable[[], None] | None = None
        #: registers the answer trigger: (sentences, callback) -> unsubscribe
        #: (Home Assistant's agent manager; a fake in the harness)
        self.register_fn: Callable[..., Callable[[], None] | None] = _register_sentences

    def asked_recently(self, who: str) -> bool:
        at = self.asked.get(who)
        return bool(at and time.time() - at < QUESTION_TTL_S)

    def note_reply(self, who: str, reply: str) -> None:
        self.spoke[who] = time.time()
        if str(reply or "").rstrip().endswith("?"):
            self.asked[who] = time.time()
        else:
            self.asked.pop(who, None)
            self.forget(who)

    # --- the answer trigger ----------------------------------------------------------

    def expect(self, who: str, conversation_id: str | None, answers: list[str]) -> None:
        """Listen for the answers to the question just asked on this device,
        in this conversation. No conversation, no answers: nothing."""
        sentences = answer_sentences(answers)
        if not (conversation_id and sentences):
            self.forget(who)
            return
        self.pending[who] = Pending(str(conversation_id), list(answers),
                                    time.time() + QUESTION_TTL_S)
        self._rebuild()

    def forget(self, who: str) -> None:
        if self.pending.pop(who, None) is not None:
            self._rebuild()

    def forget_all(self) -> None:
        self.pending.clear()
        self._rebuild()

    def pending_for(self, who: str, conversation_id: str | None) -> Pending | None:
        """The question asked on this device in this conversation, if its
        answer is still awaited."""
        p = self.pending.get(who)
        if p is None:
            return None
        if time.time() >= p.until:
            self.forget(who)
            return None
        return p if conversation_id and p.conversation_id == str(conversation_id) else None

    def _rebuild(self) -> None:
        now = time.time()
        for w in [w for w, p in self.pending.items() if p.until <= now]:
            del self.pending[w]
        for unsub in (self._answer_unsub, self._expiry_unsub):
            if unsub:
                try:
                    unsub()
                except Exception:  # noqa: BLE001
                    pass
        self._answer_unsub = self._expiry_unsub = None
        if not self.pending:
            return
        sentences: list[str] = []
        for p in self.pending.values():
            for t in answer_sentences(p.answers):
                if t not in sentences:
                    sentences.append(t)
        hass = self.hass

        async def _on_answer(user_input: Any, _result: Any) -> str | None:
            return await answer_follow_up(hass, user_input)
        try:
            self._answer_unsub = self.register_fn(hass, sentences, _on_answer)
        except Exception as exc:  # noqa: BLE001 - the question still stands
            _LOGGER.warning("ParlorWave voice: the answer trigger was not registered: %s", exc)
            self._answer_unsub = None
        first = min(p.until for p in self.pending.values())
        try:
            from homeassistant.helpers.event import async_call_later

            def _expire(_now=None) -> None:
                self._expiry_unsub = None
                self._rebuild()
            self._expiry_unsub = async_call_later(hass, max(1.0, first - now + 0.5), _expire)
        except Exception:  # noqa: BLE001 - harness: expiry is checked on every answer
            self._expiry_unsub = None

    def spoke_recently(self, who: str) -> bool:
        at = self.spoke.get(who)
        return bool(at and time.time() - at < QUESTION_TTL_S)

    async def _store_obj(self):
        if self._store is None:
            try:
                from homeassistant.helpers.storage import Store
                self._store = Store(self.hass, 1, self.STORE_KEY)
            except Exception:  # noqa: BLE001
                self._store = False
        return self._store or None

    async def async_load(self, turn_on: Callable[[], Awaitable[Any]]) -> None:
        st = await self._store_obj()
        data = (await st.async_load()) if st else None
        until = (data or {}).get("dj_quiet_until")
        if until:
            self._schedule(float(until), turn_on)

    async def set_quiet(self, minutes: int | None, turn_on: Callable[[], Awaitable[Any]]) -> None:
        self.cancel_quiet()
        until = time.time() + minutes * 60 if minutes else None
        st = await self._store_obj()
        if st:
            await st.async_save({"dj_quiet_until": until})
        if until:
            self._schedule(until, turn_on)

    async def clear_quiet(self) -> None:
        self.cancel_quiet()
        st = await self._store_obj()
        if st:
            await st.async_save({"dj_quiet_until": None})

    def _schedule(self, until: float, turn_on: Callable[[], Awaitable[Any]]) -> None:
        self.quiet_until = until
        delay = max(1.0, until - time.time())

        async def _fire(_now=None):
            self._unsub = None
            self.quiet_until = None
            try:
                await turn_on()
                _LOGGER.info("ParlorWave voice: the DJ is back on after a quiet time")
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning("ParlorWave voice: turning the DJ back on failed: %s", exc)
            st = await self._store_obj()
            if st:
                await st.async_save({"dj_quiet_until": None})
        try:
            from homeassistant.helpers.event import async_call_later
            self._unsub = async_call_later(self.hass, delay, _fire)
        except Exception:  # noqa: BLE001 - no event helper (harness): not scheduled
            self._unsub = None

    def cancel_quiet(self) -> None:
        if self._unsub:
            try:
                self._unsub()
            except Exception:  # noqa: BLE001
                pass
        self._unsub = None
        self.quiet_until = None


#: words that answer "which one?" whatever the options are called
_ORDINAL_SENTENCES = ["[the] (first|second|last|other) [one]"]


def answer_sentences(answers: list[str]) -> list[str]:
    """Sentence templates for the answers to a ParlorWave question: each
    option's name, alone or as "the one by ...", "I mean ...", "... please".
    A name that is already one of ParlorWave's own sentences (a band called
    "Skip") is left to that sentence."""
    out: list[str] = []
    for a in answers or []:
        for w in _spellings(a):
            if len(w) > 60 or _FOLLOW_UP.match(w) or classify(w)[0] != "request" \
                    or is_play_request(w):
                continue
            t = f"[i mean|it's|its|the one by|by|the] {w} [one|version] [please]"
            if t not in out:
                out.append(t)
    return out + _ORDINAL_SENTENCES if out else []


def _spellings(name: str) -> list[str]:
    """The ways speech-to-text may write a name, as template words: as
    written ("marée haute", "hounds n' harbors"), without accents or
    apostrophes ("maree haute", "hounds n harbors"), and run together where
    the name is letters split by punctuation ("q rt", "qrt"). No template
    syntax."""
    import unicodedata
    base = normalize(name).replace("&", " and ")
    plain = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    out: list[str] = []
    for v in (base, plain, plain.replace("'", "")):
        w = " ".join(re.findall(r"[^\W_]+(?:'[^\W_]*)*", v))
        if w and w not in out:
            out.append(w)
    if re.search(r"[a-z0-9][/.][a-z0-9]", plain):
        kept = " ".join(re.findall(r"[a-z0-9/.']+", plain)).strip(".")
        for w in (kept, kept + ".", re.sub(r"[/.]", "", kept)):
            if w and w not in out:
                out.append(w)
    return out


def _register_sentences(hass: Any, sentences: list[str],
                        callback: Callable[[Any, Any], Awaitable[str | None]]
                        ) -> Callable[[], None] | None:
    from homeassistant.components.conversation.agent_manager import get_agent_manager
    return get_agent_manager(hass).register_trigger(sentences=sentences,
                                                    trigger_callback=callback)


async def answer_follow_up(hass: Any, user_input: Any) -> str:
    """The answer trigger matched. From the device and conversation that
    were asked: ParlorWave's answer. From anywhere else: not ParlorWave's
    words, so the pipeline's own agent answers them, as if no trigger had."""
    who = getattr(user_input, "device_id", None) or "-"
    conv = getattr(user_input, "conversation_id", None)
    if state_of(hass).pending_for(who, conv) is None:
        return await _agent(hass, user_input)
    return await answer_trigger(hass, user_input)


def state_of(hass: Any) -> VoiceState:
    data = hass.data.setdefault(f"{DOMAIN}_voice", {})
    if "state" not in data:
        data["state"] = VoiceState(hass)
    return data["state"]


# --- answering -------------------------------------------------------------------------

def _out(reply: str, *, handled: bool = True, action: str = "", ok: bool = True,
         native: str | None = None, delegate: bool = False, **extra) -> dict[str, Any]:
    return {"reply": reply, "handled": handled, "action": action, "ok": ok,
            "native": native, "delegate": delegate, **extra}


async def handle(hass: Any, coordinator: Any, text: str, *, device_id: str | None = None,
                 context: Any = None, room: Room | None = None,
                 entity_for: Callable | None = None,
                 conversation_id: str | None = None) -> dict[str, Any]:
    """The answer to one thing said to a voice device.

    {"reply", "handled", "action", "ok", "native", "delegate"}: handled
    False with `native` = a Home Assistant media intent should answer (no
    ParlorWave music on); with `delegate` = the words are not ParlorWave's
    (the conversation agent answers)."""
    client = coordinator.client
    vs = state_of(hass)
    who = device_id or "-"
    words = normalize(text)
    if not words:
        return _out("", handled=False, delegate=True)
    tgt, bare, other = await resolve_target(hass, coordinator, words, device_id, room=room,
                                            entity_for=entity_for)
    kind, info = classify(bare)
    if other:
        return _out("", handled=False, delegate=True, action="other_speaker")

    # an answer to ParlorWave's own question comes first
    follow_up = bool(_FOLLOW_UP.match(bare))
    if follow_up and not vs.spoke_recently(who):
        # "cancel that" with nothing of ParlorWave's said here: not ours (a timer, ...)
        return _out("", handled=False, delegate=True, action="not_parlorwave")
    if (vs.asked_recently(who) or follow_up) \
            and kind not in ("pause", "volume_down", "volume_up", "volume_set"):
        res = await _mix(hass, coordinator, text, tgt)
        if res.get("handled"):
            _noted(vs, who, conversation_id, res)
            return res

    if kind in _TRANSPORT:
        return await _transport(hass, coordinator, kind, info, tgt)
    if kind == "whats_playing":
        return await _whats_playing(hass, coordinator, tgt)
    if kind == "dj_off":
        mins = quiet_minutes(info.get("dur"), _local_now(hass))
        await client.set_dj_speech_enabled(False)
        await vs.set_quiet(mins, lambda: client.set_dj_speech_enabled(True))
        await _refresh(coordinator)
        if mins is None:
            return _out("Okay, the DJ is off until you turn it back on. The music keeps playing.",
                        action="dj_off")
        return _out(f"Okay, no DJ for {_span(mins)}. The music keeps playing.", action="dj_off",
                    minutes=mins)
    if kind == "dj_on":
        await client.set_dj_speech_enabled(True)
        await vs.clear_quiet()
        await _refresh(coordinator)
        return _out("The DJ is back on.", action="dj_on")
    if kind == "dj_status":
        return _out(dj_status_sentence(hass, coordinator), action="dj_status")
    if kind == "stations":
        res = await client.voice_stations()
        return _out(str(res.get("reply") or "I couldn't read your stations."), action="stations",
                    ok=bool(res.get("ok", True)))
    if kind == "normal":
        res = await client.voice_normal(tgt.queue_id if tgt else "")
        return _out(str(res.get("reply") or "Done."), action="normal", ok=bool(res.get("ok")))

    # everything else: play now, or the Request Line
    qid = tgt.queue_id if tgt else ""
    send = _with_target_words_removed(text, words, bare)
    res = await client.voice_play(send, qid, strict=True)
    if res.get("handled"):
        return _played(res)
    res = await _mix(hass, coordinator, send, tgt)
    if res.get("handled"):
        _noted(vs, who, conversation_id, res)
        return res
    if is_play_request(bare):
        res = await client.voice_play(send, qid, strict=False)
        if res.get("handled"):
            return _played(res)
    return _out("", handled=False, delegate=True, action="not_parlorwave")


def _noted(vs: VoiceState, who: str, conversation_id: str | None, res: dict[str, Any]) -> None:
    """What the Request Line said here: a question waits for its answer on
    this conversation; anything else ends the wait."""
    vs.note_reply(who, res["reply"])
    if str(res.get("reply") or "").rstrip().endswith("?") and res.get("answers"):
        vs.expect(who, conversation_id, list(res["answers"]))


def dj_status_sentence(hass: Any, coordinator: Any) -> str:
    settings = (getattr(coordinator, "data", None) or {}).get("dj_settings") or {}
    on = settings.get("speech_enabled")
    until = state_of(hass).quiet_until
    if on is False and until:
        when = time.strftime("%-I:%M %p", time.localtime(until))
        return f"The DJ is off until about {when}. The music keeps playing."
    if on is False:
        return "The DJ is off until you turn it back on."
    if on is True:
        return "The DJ is on."
    return "I can't tell whether the DJ is on right now."


async def music_context(hass: Any, coordinator: Any, device_id: str | None) -> dict[str, Any]:
    """What the music system is doing, for a question that is no action:
    the speaker, what is playing there, the DJ, the saved stations."""
    tgt, _bare, _other = await resolve_target(hass, coordinator, "", device_id)
    playing = (await _whats_playing(hass, coordinator, tgt))["reply"]
    try:
        stations = (await coordinator.client.voice_stations()).get("reply")
    except Exception:  # noqa: BLE001
        stations = None
    return {"speaker": tgt.name if tgt else None, "now_playing": playing,
            "dj": dj_status_sentence(hass, coordinator), "stations": stations}


def _with_target_words_removed(text: str, words: str, bare: str) -> str:
    return bare if bare != words else str(text or "")


def _played(res: dict[str, Any]) -> dict[str, Any]:
    return _out(str(res.get("reply") or ("Playing." if res.get("ok") else "That didn't work.")),
                action="play", ok=bool(res.get("ok")), reason=res.get("reason"))


async def _mix(hass: Any, coordinator: Any, text: str, tgt: Target | None) -> dict[str, Any]:
    """The Request Line, as the panel and the `mix` service use it, with an
    announcement written to the announcements calendar or sent now."""
    from . import _mix_with_calendar
    client = coordinator.client
    try:
        res = await client.mix(text, tgt.queue_id if tgt else "", caller_is_admin=False,
                               caller_source=CALLER)
        res = await _mix_with_calendar(hass, coordinator, res, caller_is_admin=False,
                                       caller_source=CALLER)
    except Exception as exc:  # noqa: BLE001 - the Request Line is down: say so
        _LOGGER.warning("ParlorWave voice: the Request Line failed: %s", exc)
        return _out("I couldn't reach ParlorWave just now, so nothing changed.", ok=False,
                    action="mix_down")
    res = res if isinstance(res, dict) else {}
    if not res.get("handled"):
        return _out("", handled=False, action="not_mix")
    if res.get("announce_now") and res.get("message"):
        try:
            # "at the next break" is said as asked; otherwise now, as V1 did
            await client.announce_request(str(res["message"]), uuid.uuid4().hex,
                                          "next" if res.get("next_break") else "now")
        except Exception as exc:  # noqa: BLE001
            said = _ANNOUNCE_REFUSED_SAID.get(getattr(exc, "reason", None))
            return _out(said or f"I couldn't send that announcement: {exc}", ok=False, action="announce")
        return _out(f"Okay, I'll announce: {res['message']}", action="announce")
    return _out(str(res.get("reply") or ("Done." if res.get("ok") else "That didn't work.")),
                ok=bool(res.get("ok")), action="request_line", reason=res.get("reason"),
                answers=[str(a) for a in res.get("answers") or [] if a][:8])


# A remembered speaker that is paused, idle or no longer chosen (v0.7.0):
# nothing is sent anywhere else, and the listener is told what to do.
_ANNOUNCE_REFUSED_SAID = {
    "dj_speaker_not_playing": "The speaker the DJ is on isn't playing right now, so I didn't send "
                              "it, and I won't send it to another speaker. If you moved the music, "
                              "the DJ keeps the paused speaker for up to half an hour.",
    "dj_speaker_not_selected": "The DJ is still following a speaker that isn't one of its chosen "
                               "speakers anymore, so I didn't send it, and I won't send it to "
                               "another speaker.",
}


async def _transport(hass: Any, coordinator: Any, kind: str, info: dict[str, Any],
                     tgt: Target | None) -> dict[str, Any]:
    if tgt is None or not tgt.entity_id:
        return _out("", handled=False, native=_NATIVE.get(kind), action=kind)
    playing = tgt.state == "playing"
    paused = tgt.state == "paused"
    if kind == "resume":
        if not paused:
            if playing:
                return _out("It's already playing.", action=kind)
            return _out("", handled=False, native=_NATIVE[kind], action=kind)
        await hass.services.async_call("media_player", "media_play",
                                       {"entity_id": tgt.entity_id}, blocking=True,
                                       context=None)
        try:
            await coordinator.client.listener_play(tgt.queue_id)
        except Exception:  # noqa: BLE001 - a note only
            pass
        return _out("", action=kind)
    if not (playing or (paused and kind.startswith("volume"))):
        return _out("", handled=False, native=_NATIVE.get(kind), action=kind)
    if kind == "skip":
        await hass.services.async_call("media_player", "media_next_track",
                                       {"entity_id": tgt.entity_id}, blocking=True)
        return _out("", action=kind)
    if kind == "pause":
        await hass.services.async_call("media_player", "media_pause",
                                       {"entity_id": tgt.entity_id}, blocking=True)
        return _out("", action=kind)
    st = hass.states.get(tgt.entity_id)
    level = (st.attributes or {}).get("volume_level") if st else None
    if kind == "volume_set":
        new = max(0.0, min(1.0, int(info.get("pct") or 0) / 100.0))
    else:
        if level is None:
            return _out("", handled=False, native=None, action=kind)
        step = VOLUME_STEP if kind == "volume_up" else -VOLUME_STEP
        new = max(0.02, min(1.0, float(level) + step))
    await hass.services.async_call("media_player", "volume_set",
                                   {"entity_id": tgt.entity_id, "volume_level": round(new, 2)},
                                   blocking=True)
    return _out("", action=kind, volume=round(new, 2))


async def _whats_playing(hass: Any, coordinator: Any, tgt: Target | None) -> dict[str, Any]:
    card = {}
    try:
        got = await coordinator.client.now_playing_card()
        card = (got or {}).get("playing") or {}
    except Exception:  # noqa: BLE001
        card = {}
    if card and (tgt is None or card.get("queue_id") == tgt.queue_id) \
            and card.get("state") in ("playing", "paused"):
        if card.get("kind") not in (None, "music") and card.get("title"):
            return _out(f"That's the {card['title']} on ParlorWave Radio.", action="whats_playing")
        if card.get("title"):
            by = f" by {card['artist']}" if card.get("artist") else ""
            return _out(f"This is {card['title']}{by}.", action="whats_playing")
    st = hass.states.get(tgt.entity_id) if tgt and tgt.entity_id else None
    if st and st.state in ("playing", "paused"):
        a = st.attributes or {}
        if a.get("media_title"):
            by = f" by {a['media_artist']}" if a.get("media_artist") else ""
            return _out(f"This is {a['media_title']}{by}.", action="whats_playing")
    where = f" on {tgt.name}" if tgt else ""
    return _out(f"Nothing is playing{where} right now.", action="whats_playing")


async def _refresh(coordinator: Any) -> None:
    try:
        await coordinator.async_request_refresh()
    except Exception:  # noqa: BLE001
        pass


def _local_now(hass: Any):
    try:
        from homeassistant.util import dt as dt_util
        return dt_util.now()
    except Exception:  # noqa: BLE001
        return None


def _span(mins: int) -> str:
    if mins % 60 == 0:
        h = mins // 60
        return "an hour" if h == 1 else f"{h} hours"
    if mins > 90:
        return f"{mins // 60} hours and {mins % 60} minutes"
    return f"{mins} minutes"


# --- the sentence trigger --------------------------------------------------------------

#: Assist runs these before the conversation agent (hassil templates: no
#: punctuation; [optional], (alternative|alternative), {wildcard}).
TRIGGER_SENTENCES = [
    "play {query}", "put on {query}", "throw on {query}", "spin {query}",
    "(can|could|would|will) you play {query}", "i (want|would like|wanna) to hear {query}",
    "i want to hear {query}", "i'd like to hear {query}", "let me hear {query}",
    "(skip|next) [this] [song|track|one]", "skip [the] song", "skip ahead",
    "[play] [the] next (song|track)", "skip to the next (song|track)",
    "pause [the] [music|song|radio|it]", "stop [the] (music|radio|song)", "stop playing [music]",
    "(resume|unpause) [the] [music|song|radio|it]", "continue [the] (music|song|radio|playing)",
    "keep playing", "turn the music back on", "play",
    "turn (it|this|the music|the volume|the radio) (up|down) [a bit|a little|a notch]",
    "turn (up|down) [the] (music|volume|radio)",
    "[make it] [a bit|a little] (louder|quieter|softer)", "volume (up|down)",
    "(set|turn|put) [the] (volume|music) (to|at) {query}",
    "[i] (love|like|hate) this [song|one|track]", "i don't like this [song|one|track]",
    "i do not like this [song|one|track]", "thumbs (up|down)", "this song (rocks|sucks|is great)",
    "what's playing [right now|now]", "what is playing [right now|now]", "whats playing",
    "what song is (this|playing|that)", "what's this song", "what is this song",
    "who is (this|singing|playing)", "who sings this [song]",
    "play more like this", "more like this",
    "(stop|mute|pause|silence|quiet) the dj [talking] [{query}]",
    "turn (off the dj|the dj off) [{query}]",
    "(tell|have) the dj to (be quiet|stop talking|take a break) [{query}]",
    "no more dj [{query}]",
    "is the dj (on|off|talking|muted|quiet) [or (off|on|not)] [right now|now|tonight]",
    "is the dj still (off|on|quiet)", "(when|what time) (is|does) the dj (coming back|come back|back on)",
    "turn [the] dj [back] on", "turn [back] on the dj", "(bring back|resume|unmute) the dj",
    "let the dj talk [again]", "the dj can talk again",
    "(what|which) [pandora|music|radio] stations do (i|we) have [saved] [on pandora]",
    "(what|which) [pandora|music|radio] stations (have i got|have we got|are saved) [saved] [on pandora]",
    "[do (i|we) have] any pandora stations [saved]",
    "(list|tell me) (my|our) [pandora] stations", "what are (my|our) [pandora] stations",
    "[go] back to (my|our|the) (normal|regular|usual) (radio|station|radio station|music)",
    "(play|resume|put on) (my|our|the) (normal|regular|usual) (radio|station|radio station|music)",
    "[no] (cancel|undo|scratch|delete|remove|drop) (that|it|the last one)", "take (that|it) back",
    "never mind", "nevermind", "forget (that|it)",
    "announce {query}", "make an announcement {query}", "(tell|remind) everyone {query}",
    "(tell|remind) everybody {query}",
]


def register_trigger(hass: Any) -> Callable[[], None] | None:
    """ONE sentence trigger for all of the above. Its callback answers
    every match: Assist cannot hand a trigger's match back, so words that
    are not ParlorWave's go on to Home Assistant's own media intent or the
    pipeline's own conversation agent from here. None when this Home
    Assistant has no conversation agent manager."""
    try:
        from homeassistant.components.conversation.agent_manager import get_agent_manager
    except Exception:  # noqa: BLE001
        return None

    async def _on_trigger(user_input: Any, _result: Any) -> str | None:
        return await answer_trigger(hass, user_input)

    try:
        return get_agent_manager(hass).register_trigger(
            sentences=TRIGGER_SENTENCES, trigger_callback=_on_trigger)
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning("ParlorWave voice: the sentence trigger was not registered: %s", exc)
        return None


async def answer_trigger(hass: Any, user_input: Any) -> str:
    from . import _coordinator
    text = str(getattr(user_input, "text", "") or "")
    device_id = getattr(user_input, "device_id", None)
    try:
        coordinator = _coordinator(hass)
        res = await handle(hass, coordinator, text, device_id=device_id,
                           context=getattr(user_input, "context", None),
                           conversation_id=getattr(user_input, "conversation_id", None))
    except Exception as exc:  # noqa: BLE001 - never a silent failure on a voice
        _LOGGER.warning("ParlorWave voice failed on %r: %s", text[:80], exc)
        return "ParlorWave didn't answer just now, so nothing changed."
    _LOGGER.info("ParlorWave voice %r -> %s handled=%s", text[:80], res.get("action"),
                 res.get("handled"))
    if res.get("handled"):
        return res["reply"] or "Done."
    if res.get("native"):
        return await _native(hass, res["native"], user_input)
    return await _agent(hass, user_input)


async def _native(hass: Any, intent_type: str, user_input: Any) -> str:
    """Home Assistant's own media intent (no ParlorWave music on here: the
    TV in this room, for instance)."""
    try:
        from homeassistant.helpers import intent
        resp = await intent.async_handle(
            hass, DOMAIN, intent_type, {}, text_input=getattr(user_input, "text", None),
            context=getattr(user_input, "context", None),
            language=getattr(user_input, "language", None), assistant="conversation",
            device_id=getattr(user_input, "device_id", None),
            satellite_id=getattr(user_input, "satellite_id", None))
        speech = (resp.speech or {}).get("plain", {}).get("speech", "")
        return speech or "Done."
    except Exception as exc:  # noqa: BLE001
        _LOGGER.info("ParlorWave voice: %s found nothing to act on: %s", intent_type, exc)
        return "Nothing is playing here right now."


async def _agent(hass: Any, user_input: Any) -> str:
    """The pipeline's own conversation agent answers words that are not
    ParlorWave's. Never the built-in agent (it runs this trigger itself)."""
    agent_id = getattr(user_input, "agent_id", None)
    if not agent_id or agent_id in ("conversation.home_assistant", "homeassistant"):
        return "Sorry, I couldn't do that."
    try:
        from homeassistant.components import conversation
        # a fresh session: the pipeline holds this conversation's chat log
        # open while the trigger runs (the same id would be "busy")
        result = await conversation.async_converse(
            hass, getattr(user_input, "text", ""), None,
            getattr(user_input, "context", None), getattr(user_input, "language", None),
            agent_id=agent_id, device_id=getattr(user_input, "device_id", None),
            satellite_id=getattr(user_input, "satellite_id", None))
        return result.response.speech.get("plain", {}).get("speech", "") or "Done."
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning("ParlorWave voice: handing on to %s failed: %s", agent_id, exc)
        return "Sorry, I couldn't do that."
