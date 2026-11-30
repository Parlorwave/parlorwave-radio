/* The Request Line's announcements (Alpha 5, owner 11-18): "tell everyone
 * dinner's ready" QUEUED in the add-on's announcement scheduler and spoken
 * by Announce Now as soon as nothing is ahead of it, EXECUTED under node.
 *
 * Pinned by what each message SENDS and SAYS:
 *   - only the explicit forms are announcements (now with "remind
 *     everyone"), and no song, station or mix sentence is (the Lab's
 *     70-phrase V2 corpus included);
 *   - only EXPLICIT scheduling intent -- a delivery time before the words
 *     -- is scheduling: a later update, nothing queued; a time inside the
 *     words is what is said ("the store closes at 9", "Monday is trash day");
 *   - the send is parlorwave_radio/announce_request with one request_id per
 *     typed line, reused only for the one retry; never the service, never
 *     urgent, no News/DJ pre-check (the add-on queues it behind them);
 *   - accepted is said as QUEUED; each wait is said once; "Announced on …"
 *     ONLY when the add-on reports it aired; every other ending said for
 *     what it is; following bounded, and stopped when the panel goes away.
 *
 *   node ha/tests/test_panel_rl_announce.mjs
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { backendContract } from "./backend_contract.mjs";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");

// --- the smallest host (as test_panel_dial_knob.mjs) --------------------------
class ClassList {
  constructor() { this._s = new Set(); }
  add(c) { this._s.add(c); }
  remove(c) { this._s.delete(c); }
  contains(c) { return this._s.has(c); }
}
class FakeEl {
  constructor() {
    this.classList = new ClassList();
    this.dataset = {};
    this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } };
    this.innerHTML = "";
  }
  addEventListener() {}
  removeEventListener() {}
  getElementById() { return null; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
}
globalThis.HTMLElement = class {
  constructor() {
    this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } };
  }
  attachShadow() { this.shadowRoot = new FakeEl(); return this.shadowRoot; }
};
let PanelClass = null;
globalThis.customElements = { get: () => undefined, define: (_n, c) => { PanelClass = c; } };
globalThis.document = { visibilityState: "visible", addEventListener() {}, removeEventListener() {} };
globalThis.window = { addEventListener() {}, removeEventListener() {}, matchMedia: undefined };
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
globalThis.requestAnimationFrame = () => 0;
globalThis.cancelAnimationFrame = () => {};

let NOW = 1_000_000;
const realNow = Date.now;
Date.now = () => NOW;
let timers = [];
let timerId = 1;
globalThis.setTimeout = (fn, ms) => { const id = timerId++; timers.push({ id, at: NOW + (ms || 0), fn }); return id; };
globalThis.clearTimeout = (id) => { timers = timers.filter((t) => t.id !== id); };
const settle = () => new Promise((r) => setImmediate(r));
/* Advance the clock one timer at a time, letting the panel's awaits run
 * between them (each poll is a timer, then a websocket answer). */
async function run(ms) {
  const until = NOW + ms;
  for (;;) {
    await settle();
    const due = timers.filter((t) => t.at <= until).sort((a, b) => a.at - b.at)[0];
    if (!due) break;
    timers = timers.filter((t) => t !== due);
    NOW = due.at;
    due.fn();
    await settle();
  }
  NOW = until;
  await settle();
}

const mod = await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");
const { rlAnnounce, rlIntent } = mod.PW_REQUEST_LINE;

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

const HOUSE_Q = "house-queue";
const OID = "0123456789abcdef";
const NOT_MIX = { handled: false, ok: false, reason: "not_a_mix_request", reply: "" };
const QUEUED = { id: OID, request_id: "rl-x", phase: "queued", queue_id: HOUSE_Q };

/* A panel whose every websocket call is recorded. `submit` answers
 * parlorwave_radio/announce_request (a value, an Error-like object to reject
 * with, or a function of the attempt number); `statuses` are
 * announce_request_status's answers in order (the last one repeats). */
function rlPanel({ submit = QUEUED, statuses = [{ ...QUEUED, phase: "aired", aired_at: "t" }],
                   sw = "on" } = {}) {
  timers = [];
  const el = new PanelClass();
  el._render = () => {};
  el._chat = { msgs: [], seq: 0 };
  el.calls = [];
  let attempt = 0;
  let polled = 0;
  el._ws = (type, extra) => {
    el.calls.push([type, extra]);
    if (type === "parlorwave_radio/announce_request") {
      const a = typeof submit === "function" ? submit(attempt++) : submit;
      return a && a.code !== undefined ? Promise.reject(a) : Promise.resolve(a);
    }
    if (type === "parlorwave_radio/announce_request_status") {
      const s = statuses[Math.min(polled++, statuses.length - 1)];
      return s instanceof Error ? Promise.reject(s) : Promise.resolve(s);
    }
    if (type === "parlorwave_radio/mix") return Promise.resolve(NOT_MIX);
    return Promise.resolve({});
  };
  el._rlSpeakerName = () => "All Rooms group";
  el._mixQueue = HOUSE_Q;
  const ents = { announce_now: sw === null ? null : { entity_id: "switch.parlorwave_radio_announce_now", state: sw, attributes: {} } };
  el._ent = (key) => ents[key] || null;
  return el;
}
const say = async (el, text) => { el._reqLine.text = text; await el._rlSend(); await settle(); };
const sent = (el, type) => el.calls.filter(([t]) => t === type);
const djLines = (el) => el._chat.msgs.filter((m) => m.who === "dj");
const lastDj = (el) => djLines(el)[djLines(el).length - 1];
const NOTHING_SENT = (el) => {
  assert.equal(sent(el, "parlorwave_radio/announce_request").length, 0, "nothing was queued");
  assert.equal(sent(el, "call_service").length, 0, "no service was called");
  assert.equal(sent(el, "parlorwave_radio/mix").length, 0, "the mix reader never hears it");
  assert.equal(sent(el, "parlorwave_radio/request_song").length, 0);
  assert.equal(sent(el, "parlorwave_radio/station_live_start").length, 0);
};

// ======================================================================
// 1. WHAT IS AN ANNOUNCEMENT, AND WHAT IS SCHEDULING (pure)
// ======================================================================
test("the explicit forms are announcements; the lead-in goes and the words stay", () => {
  const rows = [
    ["tell everyone dinner's ready", "Dinner's ready"],
    ["Hey DJ, tell everybody that the car is here", "The car is here"],
    ["tell everyone to come down for dinner", "Come down for dinner"],
    ["let everyone know the movie is starting", "The movie is starting"],
    ["announce that the pizza is here", "The pizza is here"],
    ["say dinner's ready to everyone", "Dinner's ready"],
    ["please tell everyone dinner's ready", "Dinner's ready"],
    ["can you tell everyone the game is on?", "The game is on"],
  ];
  for (const [text, message] of rows) {
    assert.deepEqual(rlAnnounce(text), { kind: "announce", message, timed: false }, text);
    assert.equal(rlIntent(text).kind, "announce", text);
  }
});

test("OWNER 11-18 (8): times inside the words are content, announced now as typed", () => {
  const rows = [
    ["Tell everyone the store closes at 9", "The store closes at 9"],
    ["Tell everyone Monday is trash day", "Monday is trash day"],
    ["tell everyone dinner is in 10 minutes", "Dinner is in 10 minutes"],
    ["tell everyone tomorrow is a school day", "Tomorrow is a school day"],
    ["tell everyone the plumber comes at 3:30 pm tomorrow", "The plumber comes at 3:30 pm tomorrow"],
    ["announce that the bus leaves at 7am", "The bus leaves at 7am"],
    ["let everyone know practice is every Tuesday", "Practice is every Tuesday"],
  ];
  for (const [text, message] of rows) {
    assert.deepEqual(rlAnnounce(text), { kind: "announce", message, timed: false }, text);
  }
});

test("OWNER 11-18 (9): remind everyone without a delivery time is an announcement now", () => {
  const rows = [
    ["remind everyone that the plumber is coming", "The plumber is coming"],
    ["Remind everyone to take the garbage out", "Take the garbage out"],
    ["hey DJ, remind everybody about the bake sale", "The bake sale"],
    ["remind everyone to feed the cat at 6", "Feed the cat at 6"],
  ];
  for (const [text, message] of rows) {
    assert.deepEqual(rlAnnounce(text), { kind: "announce", message, timed: false }, text);
  }
});

test("only explicit scheduling intent is scheduling: a delivery time before the words", () => {
  for (const text of [
    "at 6, tell everyone dinner's ready", "At 6pm tell everyone dinner's ready",
    "in 10 minutes remind everyone to feed the cat", "tomorrow, announce that school is closed",
    "tonight at 9 tell everyone the movie starts", "Hey DJ, at 6 tell everyone to come down",
    "tell everyone at 6 that dinner's ready", "tell everyone in ten minutes that we're leaving",
    "remind everyone tomorrow to bring a coat", "remind everyone at 7:30 to wake up",
    "tell everybody tomorrow at 8 that the bus is late", "let everyone know at noon that lunch is ready",
    "announce at 5 that the shop is closing", "say dinner's ready to everyone at 6",
    "tell everyone on Friday that it's pizza night", "remind everyone every morning to take vitamins",
    "schedule an announcement for tomorrow",
  ]) {
    const a = rlAnnounce(text);
    assert.ok(a && a.kind === "announce" && a.timed === true, `${text} -> ${JSON.stringify(a)}`);
  }
});

test("no words is still an announcement, asking for the words", () => {
  for (const text of ["tell everyone", "announce", "let everyone know", "remind everyone"]) {
    assert.deepEqual(rlAnnounce(text), { kind: "announce", message: "", timed: false }, text);
  }
});

test("songs, stations, transport, status and mix words are never announcements", () => {
  const rows = [
    // invented artists and titles: only the sentence shapes matter here
    "play Harbour Lights by Marlow Bay", "play Velvet Staircase", "Play Cold Orchard",
    "queue up Paper Crown", "play Harbour Lights by Marlow Bay next", "start a 90s rock station",
    "Marlow Bay radio", "skip", "pause", "louder", "what's playing?", "who is this", "which speaker",
    "is a mix running?", "add a holiday song every fourth song", "back to normal",
    "no more Marlow Bay", "more Marlow Bay", "less polka", "never mind",
    "only holiday songs", "make that every other song", "stop the station",
    "tell me what's playing", "say something", "play announcements", "what did the DJ announce",
    "everyone loves this song", "play something everyone likes", "play Tell Everybody by Marlow Bay",
    "remind me to buy milk",
  ];
  for (const text of rows) {
    assert.equal(rlAnnounce(text), null, text);
    assert.notEqual(rlIntent(text).kind, "announce", text);
  }
});

test("none of the Lab's V2 corpus phrases (or their context lines) is an announcement", () => {
  // the corpus's rows: its source here, the exported contract in a public checkout
  const { PJ3: pj3, rows } = backendContract().mix_reader_corpus;
  const phrases = new Set();
  assert.ok(pj3, "the corpus's PJ3 context line was read");
  for (const r of rows) {
    phrases.add(r.phrase);
    if (r.context_names_pj3) phrases.add(pj3);
    for (const c of r.context) phrases.add(c);
  }
  assert.ok(phrases.size >= 60, `the corpus was read (${phrases.size} phrases)`);
  for (const p of phrases) assert.equal(rlAnnounce(p), null, p);
});

// ======================================================================
// 2. QUEUED, NEVER CLAIMED UNTIL AIRED
// ======================================================================
test("THE OWNER'S EXAMPLE: queued through the scheduler, said as queued, then announced only when aired", async () => {
  const el = rlPanel({ statuses: [QUEUED, { ...QUEUED, phase: "sending" }, { ...QUEUED, phase: "aired", aired_at: "t" }] });
  await say(el, "Hey DJ, tell everyone dinner's ready");
  const [[, body]] = sent(el, "parlorwave_radio/announce_request");
  assert.equal(body.text, "Dinner's ready");
  assert.match(body.request_id, /^rl-[0-9a-f]{16}$/);
  assert.equal(sent(el, "call_service").length, 0, "never the announce_now service directly");
  assert.equal(sent(el, "parlorwave_radio/mix").length, 0, "the mix reader never hears it");
  assert.equal(lastDj(el).text,
    "Queued for All Rooms group. It plays as soon as nothing else is on the air; I'll say when it has played.");
  await run(2100);
  await run(2100);
  assert.ok(!djLines(el).some((m) => /Announced/.test(m.text)), "nothing claimed while queued or sending");
  await run(2100);
  assert.equal(lastDj(el).text, "Announced on All Rooms group.");
  const before = sent(el, "parlorwave_radio/announce_request_status").length;
  await run(10000);
  assert.equal(sent(el, "parlorwave_radio/announce_request_status").length, before, "it stops at the outcome");
});

test("each wait is said once, in words, while it waits", async () => {
  const el = rlPanel({ statuses: [
    { ...QUEUED, waiting_reason: "news_ahead" }, { ...QUEUED, waiting_reason: "news_ahead" },
    { ...QUEUED, waiting_reason: "break_ahead" }, { ...QUEUED, phase: "sending" },
    { ...QUEUED, phase: "aired" }] });
  await say(el, "tell everyone dinner's ready");
  for (let i = 0; i < 5; i++) await run(2100);
  const lines = djLines(el).map((m) => m.text);
  assert.equal(lines.filter((t) => t === "It's waiting for the news to finish, then it plays.").length, 1);
  assert.equal(lines.filter((t) => t === "It's waiting for the DJ to finish, then it plays.").length, 1);
  assert.equal(lines[lines.length - 1], "Announced on All Rooms group.");
});

test("an Endless Mix wait is said with what the listener can do", async () => {
  const el = rlPanel({ submit: { ...QUEUED, waiting_reason: "queue_incompatible" },
                       statuses: [{ ...QUEUED, waiting_reason: "queue_incompatible" },
                                  { ...QUEUED, phase: "expired", expire_reason: "queue_incompatible" }] });
  await say(el, "tell everyone dinner's ready");
  await run(2100);
  await run(2100);
  assert.equal(lastDj(el).text, "It didn't play: the Endless Mix was still on when its ten minutes ran out, so it was dropped.");
});

test("R-1: a mix whose pause is unverified is waited on and said plainly, then expires", async () => {
  const el = rlPanel({ submit: { ...QUEUED, waiting_reason: "dynamic_queue_unverified" },
                       statuses: [{ ...QUEUED, waiting_reason: "dynamic_queue_unverified" },
                                  { ...QUEUED, phase: "expired", expire_reason: "dynamic_queue_unverified" }] });
  await say(el, "tell everyone dinner's ready");
  await run(2100);
  await run(2100);
  assert.equal(lastDj(el).text, "It didn't play: the Endless Mix was still on when its ten minutes ran out, so it was dropped.");
  const waited = rlPanel({ statuses: [{ ...QUEUED, waiting_reason: "dynamic_queue_unverified" },
                                      { ...QUEUED, phase: "aired" }] });
  await say(waited, "tell everyone dinner's ready");
  await run(2100);
  assert.ok(djLines(waited).some((m) => m.text === "It's waiting: an announcement can't safely pause Music Assistant's "
    + "Endless Mix yet. Start an album, a playlist or a station within ten minutes and it plays then."));
  await run(2100);
  assert.equal(lastDj(waited).text, "Announced on All Rooms group.");
});

test("every ending is said for what it is", async () => {
  const cases = [
    [{ phase: "failed", expire_reason: "now_failed:render_failed", reason: "render_failed" }, "It didn't play: the voice couldn't speak it."],
    [{ phase: "failed", expire_reason: "now_failed:ma_refused", reason: "ma_refused" }, "It didn't play: Music Assistant couldn't play it."],
    [{ phase: "failed", expire_reason: "now_refused:busy", reason: "busy" }, "It didn't play: three announcements were already waiting for that speaker."],
    [{ phase: "failed", expire_reason: "now_refused:disabled", reason: "disabled" }, "It didn't play: Announce Now was switched off before it started."],
    [{ phase: "failed", expire_reason: "now_failed:boom", reason: "boom" }, "It didn't play: something went wrong on my side."],
    [{ phase: "unconfirmed", expire_reason: "unconfirmed_after_insert" }, "I can't confirm it played. Music Assistant may have played it; it won't be sent again."],
    [{ phase: "cancelled", expire_reason: "now_disabled" }, "It was cancelled before it played: Announce Now was switched off."],
    [{ phase: "cancelled", expire_reason: "now_cancelled:operator" }, "It was cancelled before it played."],
    [{ phase: "expired", expire_reason: "news_ahead" }, "It didn't play: the news was still on when its ten minutes ran out, so it was dropped."],
    [{ phase: "expired", expire_reason: "break_ahead" }, "It didn't play: the DJ was still on when its ten minutes ran out, so it was dropped."],
    [{ phase: "expired", expire_reason: "session_changed" }, "It didn't play: the music on All Rooms group changed before it could, so it was dropped."],
    [{ phase: "expired", expire_reason: "now_late" }, "It didn't play: it waited too long to start, so it was dropped."],
    [{ phase: "expired", expire_reason: "dynamic_queue_unverified" }, "It didn't play: the Endless Mix was still on when its ten minutes ran out, so it was dropped."],
    [{ phase: "expired", expire_reason: "queue_unreadable" }, "It didn't play: I couldn't read what the speaker was playing before its ten minutes ran out, so it was dropped."],
    [{ phase: "expired", expire_reason: "program_check_failed" }, "It didn't play: I couldn't tell whether the news or the DJ was on before its ten minutes ran out, so it was dropped."],
  ];
  for (const [rec, text] of cases) {
    const el = rlPanel({ statuses: [{ ...QUEUED, ...rec }] });
    await say(el, "tell everyone dinner's ready");
    await run(2100);
    assert.equal(lastDj(el).text, text, JSON.stringify(rec));
    assert.ok(!djLines(el).some((m) => /Announced/.test(m.text)), `${rec.phase} is never announced`);
  }
});

test("a queue the DJ is not on is not named", async () => {
  const el = rlPanel({ submit: { ...QUEUED, queue_id: "elsewhere" },
                       statuses: [{ ...QUEUED, queue_id: "elsewhere", phase: "aired" }] });
  el._isSelectedOutput = () => false;
  await say(el, "tell everyone dinner's ready");
  assert.match(lastDj(el).text, /^Queued for the station's speaker\./);
  await run(2100);
  assert.equal(lastDj(el).text, "Announced on the station's speaker.");
});

// ======================================================================
// 3. ONE ANNOUNCEMENT PER TYPED LINE
// ======================================================================
test("each typed line has its own request_id", async () => {
  const el = rlPanel();
  await say(el, "tell everyone dinner's ready");
  await say(el, "tell everyone the car is here");
  const ids = sent(el, "parlorwave_radio/announce_request").map(([, b]) => b.request_id);
  assert.equal(new Set(ids).size, 2);
});

test("a lost connection is retried ONCE with the same request_id", async () => {
  const el = rlPanel({ submit: (n) => (n === 0 ? { code: "connection_lost", message: "lost" } : QUEUED) });
  await say(el, "tell everyone dinner's ready");
  const ids = sent(el, "parlorwave_radio/announce_request").map(([, b]) => b.request_id);
  assert.equal(ids.length, 2);
  assert.equal(ids[0], ids[1]);
  assert.match(lastDj(el).text, /^Queued for/);
});

test("twice lost: said plainly, and not sent a third time", async () => {
  const el = rlPanel({ submit: () => ({ code: "connection_lost", message: "lost" }) });
  await say(el, "tell everyone dinner's ready");
  assert.equal(sent(el, "parlorwave_radio/announce_request").length, 2);
  assert.equal(lastDj(el).text, "I couldn't reach Home Assistant, so I can't tell whether it was queued. It won't be sent again on its own.");
});

test("the same words already waiting, or a replayed line, are followed and not queued again", async () => {
  for (const extra of [{ duplicate_of: OID }, { replayed: true }]) {
    const el = rlPanel({ submit: { ...QUEUED, ...extra } });
    await say(el, "tell everyone dinner's ready");
    assert.equal(lastDj(el).text, "Those words are already queued for All Rooms group. I'll say when they've played.");
  }
  const done = rlPanel({ submit: { ...QUEUED, phase: "aired", replayed: true } });
  await say(done, "tell everyone dinner's ready");
  assert.equal(lastDj(done).text, "Announced on All Rooms group.", "a replay of one that aired says so, once");
});

// ======================================================================
// 4. NOTHING QUEUED
// ======================================================================
test("a delivery time: scheduling is a later update, and nothing is queued or scheduled", async () => {
  for (const text of ["at 6, tell everyone dinner's ready", "remind everyone tomorrow to bring a coat"]) {
    const el = rlPanel();
    await say(el, text);
    assert.equal(lastDj(el).text, "Scheduling announcements from here comes in a later update, so nothing was announced. "
      + "To announce it now, say it without the time.");
    NOTHING_SENT(el);
  }
});

test("no words: asked for, nothing queued", async () => {
  const el = rlPanel();
  await say(el, "tell everyone");
  assert.equal(lastDj(el).text, "What should I announce? Say “tell everyone dinner's ready”.");
  NOTHING_SENT(el);
});

test("the switch off: said, with where it is, and nothing queued", async () => {
  const el = rlPanel({ sw: "off" });
  await say(el, "tell everyone dinner's ready");
  assert.equal(lastDj(el).text, "Announce Now is switched off in Settings, so nothing was announced. "
    + "It's the “Announce now” switch on the ParlorWave Radio device.");
  NOTHING_SENT(el);
});

test("each refusal from the add-on is said plainly and not retried", async () => {
  const cases = {
    disabled: "Announce Now is switched off in Settings, so nothing was announced. It's the “Announce now” switch on the ParlorWave Radio device.",
    announcements_disabled: "Announcements are switched off in Settings, so nothing was announced.",
    busy: "Three announcements are already waiting. Try again in a moment. Nothing was announced.",
    no_active_station: "Nothing is playing for the DJ right now, so there's no speaker to announce on. Nothing was announced.",
    too_long: "That's too long to announce. Keep it under 240 characters. Nothing was announced.",
  };
  for (const [reason, text] of Object.entries(cases)) {
    const el = rlPanel({ sw: null, submit: { refused: reason } });
    await say(el, "tell everyone dinner's ready");
    assert.equal(lastDj(el).text, text, reason);
    assert.equal(sent(el, "parlorwave_radio/announce_request").length, 1, `${reason} is not retried`);
    assert.equal(sent(el, "parlorwave_radio/announce_request_status").length, 0, "nothing to follow");
  }
});

test("an integration without the command says it needs the update", async () => {
  const el = rlPanel({ submit: { code: "unknown_command", message: "Unknown command." } });
  await say(el, "tell everyone dinner's ready");
  assert.equal(lastDj(el).text, "Announcements from here need the ParlorWave Radio integration's update, so nothing was announced.");
});

// ======================================================================
// 5. FOLLOWING IT: BOUNDED, AND STOPPED WITH THE PANEL
// ======================================================================
test("following is bounded: thirteen minutes, then said plainly", async () => {
  const el = rlPanel({ statuses: [QUEUED] });
  await say(el, "tell everyone dinner's ready");
  await run(13 * 60 * 1000 + 5000);
  assert.equal(lastDj(el).text, "I stopped checking, so I can't say yet whether it played.");
  const n = sent(el, "parlorwave_radio/announce_request_status").length;
  await run(60000);
  assert.equal(sent(el, "parlorwave_radio/announce_request_status").length, n);
});

test("following stops when the panel goes away", async () => {
  const el = rlPanel({ statuses: [QUEUED] });
  await say(el, "tell everyone dinner's ready");
  await run(2100);
  el.isConnected = false;
  const n = sent(el, "parlorwave_radio/announce_request_status").length;
  await run(60000);
  assert.equal(sent(el, "parlorwave_radio/announce_request_status").length, n);
});

test("three failed reads in a row: said plainly, and it stops", async () => {
  const lost = Object.assign(new Error("lost"), { code: "backend" });
  const el = rlPanel({ statuses: [lost] });
  await say(el, "tell everyone dinner's ready");
  await run(2100 * 3);
  assert.equal(lastDj(el).text, "I lost track of the announcement, so I can't say whether it played.");
});

// ======================================================================
// 6. THE CODE
// ======================================================================
test("the code: the scheduler's two commands only; never urgent, no calendar, no service, no transport", () => {
  const SRC = readFileSync(PANEL, "utf8");
  const door = SRC.slice(SRC.indexOf("  /* --- An announcement, right now (Alpha 5)"),
                         SRC.indexOf("  _rlTell(text, state) {"));
  const code = door.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  assert.deepEqual([...new Set([...code.matchAll(/_ws\("([^"]+)"/g)].map((m) => m[1]))].sort(),
                   ["parlorwave_radio/announce_request", "parlorwave_radio/announce_request_status"]);
  for (const banned of ["urgent", "calendar", "create_event", "call_service", "callService", "_svc(",
                        "media_player", "play_media", "station_live_start", "request_song",
                        "announce_now_status", "news_status"]) {
    assert.ok(!code.includes(banned), `the announcement door mentions ${banned}`);
  }
});

// R-B1 (Lab HA OS rehearsal, 11-18): Home Assistant's websocket owns `id`,
// its own integer message id, and home-assistant-js-websocket overwrites it.
// The status read sent { id } and the real core refused every one:
// "invalid_format: expected str at 'id'. Got 49". The real-core proof is
// ha/tests_core/test_rl_announce_core.py.
test("R-B1: the status read names the announcement as announcement_id, never id", async () => {
  const el = rlPanel({ statuses: [QUEUED, { ...QUEUED, phase: "aired", aired_at: "t" }] });
  await say(el, "tell everyone dinner's ready");
  await run(2100);
  await run(2100);
  const reads = sent(el, "parlorwave_radio/announce_request_status");
  assert.ok(reads.length >= 2, "followed");
  for (const [, extra] of reads) assert.deepEqual(extra, { announcement_id: OID });
  assert.equal(lastDj(el).text, "Announced on All Rooms group.");
});

test("R-B1: no websocket call in the panel sends a field called id", () => {
  const code = readFileSync(PANEL, "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  const calls = [...code.matchAll(/_ws\(\s*"parlorwave_radio\/[^"]+"\s*,\s*\{([^}]*)\}/g)];
  assert.ok(calls.length > 20, `found ${calls.length} calls with an object literal`);
  for (const [whole, body] of calls) {
    // the property NAMES of the literal (`{ id }` and `{ id: x }` both name id)
    const keys = body.split(",").map((p) => p.split(":")[0].trim().replace(/^\.\.\./, "")).filter(Boolean);
    assert.ok(!keys.includes("id"), `sends id: ${whole.slice(0, 120)}`);
  }
});

// Lab HA OS rehearsal, 11-18 (item 4): every outcome said once, and never a
// success that did not happen.
test("the same words sent again are ONE announcement: its outcome is said once", async () => {
  let n = 0;
  const el = rlPanel({
    submit: () => (n++ === 0 ? QUEUED : { ...QUEUED, duplicate_of: OID }),
    statuses: [QUEUED, QUEUED, { ...QUEUED, phase: "aired", aired_at: "t" }] });
  await say(el, "tell everyone dinner's ready");
  await say(el, "tell everyone dinner's ready");
  assert.equal(lastDj(el).text, "Those words are already queued for All Rooms group. I'll say when they've played.");
  for (let i = 0; i < 6; i++) await run(2100);
  const announced = djLines(el).filter((m) => /^Announced on/.test(m.text));
  assert.equal(announced.length, 1, djLines(el).map((m) => m.text).join(" | "));
});

test("a wait is said once per new reason, and nothing is said as played until it aired", async () => {
  const el = rlPanel({ statuses: [
    { ...QUEUED, waiting_reason: "news_ahead" }, { ...QUEUED, waiting_reason: "news_ahead" },
    { ...QUEUED, waiting_reason: "break_ahead" }, { ...QUEUED, phase: "sending" },
    { ...QUEUED, phase: "aired", aired_at: "t" }] });
  await say(el, "tell everyone dinner's ready");
  for (let i = 0; i < 4; i++) await run(2100);
  const said = djLines(el).map((m) => m.text);
  assert.equal(said.filter((s) => s === "It's waiting for the news to finish, then it plays.").length, 1);
  assert.equal(said.filter((s) => s === "It's waiting for the DJ to finish, then it plays.").length, 1);
  assert.ok(!said.some((s) => /Announced/.test(s)), "nothing claimed before aired");
  await run(2100);
  assert.equal(lastDj(el).text, "Announced on All Rooms group.");
});

// ======================================================================
// D7-1 (Lab, Delta 7): the same words a moment after they aired
// ======================================================================
const NOT_REPEATED = { ...QUEUED, id: "fedcba9876543210", phase: "not_repeated", state: "expired",
                       expire_reason: "not_repeated:already_announced", reason: "already_announced" };
const NOT_REPEATED_SAID = "Not repeated: those words were just announced on All Rooms group, so they weren't played again.";

test("D7-1: words that just aired are said as not repeated at once -- never announced, never followed", async () => {
  const el = rlPanel({ submit: NOT_REPEATED, statuses: [{ ...QUEUED, phase: "aired", aired_at: "t" }] });
  await say(el, "tell everyone dinner's ready");
  assert.equal(lastDj(el).text, NOT_REPEATED_SAID);
  for (let i = 0; i < 3; i++) await run(2100);
  assert.equal(sent(el, "parlorwave_radio/announce_request_status").length, 0, "an ended one is not followed");
  assert.ok(!djLines(el).some((m) => /Announced|Queued/.test(m.text)), djLines(el).map((m) => m.text).join(" | "));
});

test("D7-1: a queued line that ends not repeated is said so, never as announced", async () => {
  const el = rlPanel({ statuses: [QUEUED, NOT_REPEATED] });
  await say(el, "tell everyone dinner's ready");
  for (let i = 0; i < 3; i++) await run(2100);
  assert.equal(lastDj(el).text, NOT_REPEATED_SAID);
  assert.ok(!djLines(el).some((m) => /Announced on/.test(m.text)));
});

test("D7-1: the calendar card says a NOW event was not repeated, not that it aired", () => {
  const el = rlPanel();
  assert.equal(el._announceStatus({ state: "expired", expire_reason: "not_repeated:already_announced" }),
               "Not repeated — the same words had just aired");
  assert.equal(el._announceStatus({ state: "spent" }), "Aired");
  assert.equal(el._announceStatus({ state: "expired", expire_reason: "now_late" }), "Expired unaired");
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message}\n`);
    process.exitCode = 1;
  }
}
Date.now = realNow;
process.stdout.write(`\n${passed}/${tests.length} Request Line announcement tests passed\n`);
