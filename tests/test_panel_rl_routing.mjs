/* The Request Line's two routing corrections (Owner, 11-18), EXECUTED
 * under node and pinned by what each message SENDS:
 *
 *   R1  "Never mind" is handled directly and is never a station (Owner,
 *       11-18): the panel's OWN pending station offer or station question
 *       is cancelled first, before anything is sent ("Okay, cancelled.
 *       Nothing was started."); otherwise the mix reader hears it (it
 *       cancels its own pending request, or answers "Okay, nothing to
 *       cancel." itself, shown as-is); handed back, or the reader
 *       unreachable, the panel says "Okay, nothing to cancel." No path
 *       offers or asks about a station called "never mind".
 *   R2  "Play <an artist>" is ordinary artist playback, not a song-title
 *       lookup: the backend answers artist_only (with the library's own
 *       spelling) and the line asks the EXISTING station question for that
 *       artist. Nothing starts until Go on air.
 *
 * Unchanged, and pinned: a named song with its artist, a bare song title,
 * "play something", station phrases, and every phrase of the Lab's V2
 * corpus reaching the mix reader first. Every name here is invented.
 *
 *   node ha/tests/test_panel_rl_routing.mjs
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
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};
globalThis.requestAnimationFrame = () => 0;
globalThis.cancelAnimationFrame = () => {};
const settle = () => new Promise((r) => setImmediate(r));

const mod = await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");
const { rlIntent } = mod.PW_REQUEST_LINE;

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

const NOT_MIX = { handled: false, ok: false, reason: "not_a_mix_request", reply: "" };
const OFF_AIR = { ok: true, active: false, state: "off" };
const ON_AIR = { ok: true, active: true, state: "on_air", station: { label: "Harbour Mix" } };
const DISMISSALS = ["never mind", "Never mind.", "nevermind", "nvm", "forget it",
                    "forget about it", "no thanks", "cancel that", "nothing"];

/* A Request Line whose every websocket call is recorded. `mix` answers the
 * mix reader (a value, or a function of the text; an Error rejects); `song`
 * answers request_song (a value or a function of its body). */
function rlPanel({ mix = NOT_MIX, song = null, live = OFF_AIR } = {}) {
  const el = new PanelClass();
  el._render = () => {};
  el._chat = { msgs: [], seq: 0 };
  el.calls = [];
  el._mixV2 = true;
  el._live = { at: 0, data: JSON.parse(JSON.stringify(live)) };
  el._ws = (type, extra) => {
    el.calls.push([type, extra]);
    if (type === "parlorwave_radio/mix") {
      const a = typeof mix === "function" ? mix(extra.text) : mix;
      return a instanceof Error ? Promise.reject(a) : Promise.resolve(a);
    }
    if (type === "parlorwave_radio/request_song") {
      const a = typeof song === "function" ? song(extra) : song;
      return Promise.resolve(a || { action: "none", result: { status: "local_not_found" } });
    }
    return Promise.resolve({});
  };
  el._rlSpeakerName = () => "Porch speaker";
  return el;
}
const say = async (el, text) => { el._reqLine.text = text; await el._rlSend(); await settle(); };
const sent = (el, type) => el.calls.filter(([t]) => t === type);
const lastDj = (el) => [...el._chat.msgs].reverse().find((m) => m.who === "dj");
const NOTHING_STARTED = (el) => {
  assert.equal(sent(el, "parlorwave_radio/station_live_start").length, 0, "no station started");
  assert.equal(sent(el, "parlorwave_radio/request_song").length, 0, "no song requested");
};

// ======================================================================
// R1. "Never mind" is handled directly, never a station
// ======================================================================
const NOTHING_TO_CANCEL = "Okay, nothing to cancel.";
const CANCELLED = "Okay, cancelled. Nothing was started.";
/* Never a station called "never mind" (or any dismissal), on any path. */
const NEVER_A_NEVER_MIND_STATION = (el, w) => {
  assert.ok(el._chat.msgs.every((m) => !m.offer), `${w}: no station offer left open`);
  assert.equal(el._reqLine.confirm, false, `${w}: no station question`);
  assert.ok(!DISMISSALS.some((d) => String(el._reqLine.asked || "").toLowerCase() === d.toLowerCase()),
            `${w}: never asked as a station`);
  for (const m of el._chat.msgs) {
    if (m.who !== "dj") continue;
    assert.doesNotMatch(m.text, /“(?:never ?mind|nvm|forget (?:about )?it|no thanks|cancel that|nothing)”/i,
                        `${w}: a dismissal named as a station`);
  }
  NOTHING_STARTED(el);
};

test("the dismissals are their own kind; longer sentences are not", () => {
  for (const w of DISMISSALS) assert.equal(rlIntent(w).kind, "dismiss", w);
  for (const w of ["never mind the harbour tapes", "nothing compares to quarry light",
                   "forget it all by the lanterns", "play nothing by the lanterns"]) {
    assert.notEqual(rlIntent(w).kind, "dismiss", w);
  }
});

test("THE OWNER'S CASE: nothing pending, the reader hands it back -- 'Okay, nothing to cancel.'", async () => {
  for (const w of DISMISSALS) {
    const el = rlPanel();
    await say(el, w);
    assert.deepEqual(el.calls.map(([t]) => t), ["parlorwave_radio/mix"], w);
    assert.deepEqual(sent(el, "parlorwave_radio/mix")[0][1], { text: w });
    assert.equal(lastDj(el).text, NOTHING_TO_CANCEL, w);
    assert.equal(lastDj(el).state, "info");
    NEVER_A_NEVER_MIND_STATION(el, w);
  }
});

test("the reader's own 'nothing to cancel' is shown as-is", async () => {
  for (const w of DISMISSALS) {
    const el = rlPanel({ mix: { handled: true, ok: true, reply: NOTHING_TO_CANCEL } });
    await say(el, w);
    assert.deepEqual(el.calls.map(([t]) => t), ["parlorwave_radio/mix"], w);
    assert.equal(lastDj(el).text, NOTHING_TO_CANCEL, w);
    NEVER_A_NEVER_MIND_STATION(el, w);
  }
});

test("the reader cancels its own pending request: ITS answer stands", async () => {
  const cancel = { handled: true, ok: true, reply: "Okay, no more of The Lanterns from me. Your music carries on as it was." };
  const el = rlPanel({ mix: cancel });
  await say(el, "never mind");
  assert.equal(lastDj(el).text, cancel.reply);
  assert.deepEqual(el.calls.map(([t]) => t), ["parlorwave_radio/mix"]);
  NEVER_A_NEVER_MIND_STATION(el, "never mind");
});

test("an ordinary bare term still gets its station offer", async () => {
  const el = rlPanel();
  await say(el, "harbour tapes");
  assert.equal(lastDj(el).offer && lastDj(el).offer.kind, "station");
});

test("the panel's own station OFFER is cancelled first, and nothing is sent", async () => {
  for (const w of DISMISSALS) {
    const el = rlPanel();
    await say(el, "harbour tapes");
    assert.ok(el._chat.msgs.some((m) => m.offer), "the offer was made");
    const before = el.calls.length;
    await say(el, w);
    assert.deepEqual(el.calls.slice(before), [], `${w}: nothing sent, not even to the reader`);
    assert.equal(lastDj(el).text, CANCELLED, w);
    NEVER_A_NEVER_MIND_STATION(el, w);
  }
});

test("the panel's own station QUESTION is cancelled first, and nothing starts", async () => {
  const el = rlPanel();
  await say(el, "lanterns radio");
  assert.equal(el._reqLine.confirm, true, "the station question is open");
  const before = el.calls.length;
  await say(el, "never mind");
  assert.deepEqual(el.calls.slice(before), [], "nothing sent, not even to the reader");
  assert.equal(lastDj(el).text, CANCELLED);
  NEVER_A_NEVER_MIND_STATION(el, "never mind");
  await say(el, "never mind");                       // nothing left of the panel's own
  assert.equal(lastDj(el).text, NOTHING_TO_CANCEL);
});

test("the reader unreachable: 'Okay, nothing to cancel.', nothing else sent", async () => {
  for (const w of ["never mind", "cancel that"]) {
    const el = rlPanel({ mix: new Error("lost") });
    await say(el, w);
    assert.equal(lastDj(el).text, NOTHING_TO_CANCEL, w);
    assert.deepEqual(el.calls.map(([t]) => t), ["parlorwave_radio/mix"], w);
    NEVER_A_NEVER_MIND_STATION(el, w);
  }
});

// ======================================================================
// R2. "Play <an artist>" is artist playback
// ======================================================================
const ARTIST_ONLY = { action: "none", result: { status: "artist_only", artist: "The Lanterns",
                                                query: { artist: null, title: "the Lanterns" } } };

test("THE OWNER'S CASE: an artist answer asks the station question for that artist; nothing starts", async () => {
  const el = rlPanel({ song: ARTIST_ONLY });
  await say(el, "Play the Lanterns");
  assert.deepEqual(sent(el, "parlorwave_radio/request_song").map(([, x]) => x), [{ title: "the Lanterns" }]);
  assert.equal(lastDj(el).text, "I can start a “The Lanterns” station.", "the library's own spelling");
  assert.equal(el._reqLine.confirm, true);
  assert.equal(el._reqLine.asked, "The Lanterns");
  assert.equal(sent(el, "parlorwave_radio/station_live_start").length, 0, "nothing starts before Go on air");
  assert.doesNotMatch(lastDj(el).text, /not in your Music Assistant library/);
});

test("with a station on air it offers to change to that artist", async () => {
  const el = rlPanel({ song: ARTIST_ONLY, live: ON_AIR });
  await say(el, "Play the Lanterns");
  assert.equal(lastDj(el).text, "I can change the station to “The Lanterns”.");
  assert.equal(sent(el, "parlorwave_radio/station_live_start").length, 0);
});

test("a backend without the artist answer (or no such artist) keeps today's words", async () => {
  const el = rlPanel();
  await say(el, "Play the Lanterns");
  assert.equal(lastDj(el).text, "“the Lanterns” is not in your Music Assistant library.");
  assert.equal(el._reqLine.confirm, false);
});

test("a song named with its artist is never turned into a station", async () => {
  const el = rlPanel({ song: (b) => (b.artist ? { action: "inserted_local_next",
    track: { title: "Quarry Light", artist: "The Lanterns" } } : ARTIST_ONLY) });
  await say(el, "play Quarry Light by The Lanterns");
  assert.deepEqual(sent(el, "parlorwave_radio/request_song").map(([, x]) => x),
                   [{ title: "Quarry Light", artist: "The Lanterns" }]);
  assert.equal(lastDj(el).text, "Up next: “Quarry Light” by The Lanterns.");
  assert.equal(el._reqLine.confirm, false);
});

test("an artist_only answer to a song WITH its artist stays a song answer", async () => {
  const el = rlPanel({ song: ARTIST_ONLY });
  await say(el, "play Quarry Light by The Lanterns");
  assert.equal(el._reqLine.confirm, false, "no station question for a named song");
});

test("a bare song title still plays the song", async () => {
  const el = rlPanel({ song: { action: "inserted_local_next", track: { title: "Slow Ferry", artist: "The Lanterns" } } });
  await say(el, "Play Slow Ferry");
  assert.deepEqual(sent(el, "parlorwave_radio/request_song").map(([, x]) => x), [{ title: "Slow Ferry" }]);
  assert.equal(lastDj(el).text, "Up next: “Slow Ferry” by The Lanterns.");
});

test("'play something' still asks which song, and sends no request", async () => {
  const el = rlPanel();
  await say(el, "play something");
  assert.match(lastDj(el).text, /^Which song\?/);
  assert.equal(sent(el, "parlorwave_radio/request_song").length, 0);
});

test("station phrases still ask the station question, with no song lookup", async () => {
  for (const w of ["lanterns radio", "start a harbour tapes station"]) {
    const el = rlPanel();
    await say(el, w);
    assert.equal(el._reqLine.confirm, true, w);
    assert.equal(sent(el, "parlorwave_radio/request_song").length, 0, w);
  }
});

test("every phrase of the Lab's V2 corpus still reaches the mix reader first", async () => {
  // the corpus's rows: its source here, the exported contract in a public checkout
  const { PJ3: pj3, rows } = backendContract().mix_reader_corpus;
  const phrases = new Set();
  assert.ok(pj3, "the corpus's PJ3 context line was read");
  for (const r of rows) phrases.add(r.phrase);
  assert.ok(phrases.size >= 60, `the corpus was read (${phrases.size} phrases)`);
  const handled = { handled: true, ok: true, reply: "Done." };
  for (const p of phrases) {
    // "never mind" is in the corpus too: a dismissal, but the mix reader
    // still hears it first and its answer stands
    const kind = rlIntent(p).kind;
    if (kind === "transport" || kind === "announce") continue;
    const el = rlPanel({ mix: handled });
    await say(el, p);
    assert.deepEqual(el.calls.map(([t, x]) => [t, x]), [["parlorwave_radio/mix", { text: p }]], p);
    assert.equal(lastDj(el).text, "Done.", p);
  }
});

test("the code: ordinary artist playback is ONE method, the station question", () => {
  const SRC = readFileSync(PANEL, "utf8");
  const body = (SRC.match(/\n {2}_rlArtist\(name, dj\) \{\n([\s\S]*?)\n {2}\}\n/) || [])[1];
  assert.ok(body, "_rlArtist exists");
  assert.equal(body.trim(), "return this._rlStationAsk(name, dj);");
  for (const fn of ["_rlDismiss", "_rlCancelStation"]) {
    const body = (SRC.match(new RegExp(`\\n {2}${fn}\\(\\) \\{\\n([\\s\\S]*?)\\n {2}\\}\\n`)) || [])[1];
    assert.ok(body, `${fn} exists`);
    for (const banned of ["_ws(", "station_live_start", "request_song", "offer = {", "_rlStationAsk"]) {
      assert.ok(!body.includes(banned), `${fn} mentions ${banned}`);
    }
  }
});

// ======================================================================
// conversational words around a station request
// ======================================================================
test("modifiers after a station phrase still read as that station, never 'Which station?'", () => {
  for (const [w, term] of [["play harbour tapes radio again please", "harbour tapes"],
                           ["start a 90s rock station please", "90s rock"],
                           ["lanterns radio now, thanks", "lanterns"],
                           ["Play Quarry Light Radio one more time.", "Quarry Light"]]) {
    const i = rlIntent(w);
    assert.equal(i.kind, "station", w);
    assert.equal(i.term, term, w);
  }
  // a word that is the term itself is kept
  assert.equal(rlIntent("start a please and thank you radio").kind, "station");
});

test("a saved station the reader starts is its answer; the panel adds nothing", async () => {
  const started = { handled: true, ok: true, reason: "station_started",
                    reply: "Starting your Pandora station “Lumen Row Radio”." };
  for (const w of ["play lumen row radio again please", "lumen row radio on pandora", "Lumen Row Radio"]) {
    const el = rlPanel({ mix: started });
    await say(el, w);
    assert.equal(lastDj(el).text, started.reply, w);
    assert.equal(el._reqLine.confirm, false, `${w}: no station question`);
    NOTHING_STARTED(el);
  }
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message}\n`);
    process.exitCode = 1;
  }
}
process.stdout.write(`\n${passed}/${tests.length} Request Line routing tests passed\n`);
