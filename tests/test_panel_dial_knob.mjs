/* The Dial on the right knob and the Request Line, EXECUTED.
 *
 * Both start a station, so both are pinned by what they SEND:
 *
 *   1. The Dial: turning only browses (the first turn only opens the
 *      selector), one push asks, a separate later push starts -- exactly
 *      once, with a preset id, origin "dial" and the backend's dial_target,
 *      and nothing else. A double-click is still OUTPUT. Idle, the display
 *      goes back to the Mouth.
 *   2. The Request Line (V2, 2026-11-17): one conversation with the DJ.
 *      Every message goes to the backend's mix reader first; the rest is
 *      routed to ONE existing action -- a song next, a station QUESTION
 *      (the start still sends exactly the term the question named, on the
 *      station's own speaker or one the person picked, never the house
 *      output, never a guess), or an answer. Nothing unrecognised starts.
 *
 * The clock and the timers are the test's: Date.now and setTimeout are
 * replaced, so "a double-click can never confirm" and "the display returns
 * after 11 s" are run, not read.
 *
 *   node ha/tests/test_panel_dial_knob.mjs        (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");
const SRC = readFileSync(PANEL, "utf8");

// --- the smallest host ------------------------------------------------------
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
const winListeners = {};
globalThis.document = { visibilityState: "visible", addEventListener() {}, removeEventListener() {} };
globalThis.window = {
  addEventListener(t, fn) { (winListeners[t] ||= []).push(fn); },
  removeEventListener() {},
  matchMedia: undefined,
};
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
globalThis.requestAnimationFrame = () => 0;
globalThis.cancelAnimationFrame = () => {};

/* THE CLOCK AND THE TIMERS belong to the test. */
let NOW = 1_000_000;
const realNow = Date.now;
Date.now = () => NOW;
let timers = [];
let timerId = 1;
globalThis.setTimeout = (fn, ms) => { const id = timerId++; timers.push({ id, at: NOW + (ms || 0), fn }); return id; };
globalThis.clearTimeout = (id) => { timers = timers.filter((t) => t.id !== id); };
function advance(ms) {
  const until = NOW + ms;
  for (;;) {
    const due = timers.filter((t) => t.at <= until).sort((a, b) => a.at - b.at)[0];
    if (!due) break;
    timers = timers.filter((t) => t !== due);
    NOW = due.at;
    due.fn();
  }
  NOW = until;
}
const settle = () => new Promise((r) => setImmediate(r));

await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

const LOFT_SPEAKER = "media_player.loft_speaker";
const WEST_WING = "00000000-west-wing";
const PRESETS = [
  { id: "preset_1", label: "Nineties", kind: "music", query: "90s Rock", enabled: true,
    last_test: { query: "90s Rock", tracks: 25, artists: 11, viable: true, builder_revision: 2 } },
  { id: "preset_2", label: "Country 70s", kind: "music", query: "70s Country", enabled: true,
    last_test: { query: "70s Country", tracks: 4, artists: 1, viable: false, builder_revision: 2 } },
  { id: "preset_3", label: "Hidden", kind: "music", query: "Metal", enabled: false },
  { id: "preset_4", label: "All News", kind: "news", source: "all_news", enabled: true },
  { id: "preset_5", label: "Radio Heads", kind: "music", query: "Night Crossing", enabled: true,
    last_test: { query: "Night Crossing", tracks: 25, artists: 6, viable: true, builder_revision: 2 } },
];
const OFF = { ok: true, active: false, state: "off", last: { label: "Old",
  target: { queue_id: LOFT_SPEAKER, name: "Loft speaker" } },
  dial_target: { queue_id: LOFT_SPEAKER, name: "Loft speaker", source: "last_station" } };
const ON_AIR = { ok: true, active: true, state: "on_air",
  station: { preset_id: "preset_1", label: "Nineties", query: "90s Rock", origin: "dial",
             strategy: "genre", target: { queue_id: LOFT_SPEAKER, name: "Loft speaker" },
             started_at: "2026-09-27T20:00:00", runway: { owned: 14, ahead: {} },
             refill: { low_water: 8, max_batch: 12, last: null }, problem: "" },
  dial_target: { queue_id: LOFT_SPEAKER, name: "Loft speaker", source: "on_air" } };
const TARGETS = { ok: true, targets: [
  { queue_id: LOFT_SPEAKER, name: "Loft speaker", eligible: true },
  { queue_id: WEST_WING, name: "West wing group", eligible: false, house_output: true,
    message: "That speaker belongs to a speaker group" },
] };

/* A panel with the Dial and the on-air state loaded; every websocket call
 * is recorded and answered by `answer` (or never, by default). */
function panel({ live = OFF, answer = null } = {}) {
  timers = [];
  const el = new PanelClass();
  el.renders = 0;
  el._render = () => { el.renders++; };
  el._mouthStart = () => {};
  el._mouthStop = () => {};
  el._dial = { at: NOW, data: { presets: JSON.parse(JSON.stringify(PRESETS)), builder_revision: 2 } };
  el._live = { at: NOW, data: JSON.parse(JSON.stringify(live)) };
  el.calls = [];
  el._ws = (type, extra) => {
    el.calls.push([type, extra]);
    if (type === "parlorwave_radio/station_live_start") {
      return answer ? Promise.resolve(answer) : new Promise(() => {});
    }
    if (type === "parlorwave_radio/station_live") return Promise.resolve(el._live.data);
    if (type === "parlorwave_radio/station_dial") return Promise.resolve(el._dial.data);
    if (type === "parlorwave_radio/station_live_targets") return Promise.resolve(TARGETS);
    return Promise.resolve({});
  };
  el._setNotice = (ok, text) => { el._notice = { ok, text }; };
  el._clearNotice = () => { el._notice = null; };
  return el;
}
const starts = (el) => el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start");

// ======================================================================
// 1. THE DIAL
// ======================================================================
test("the Dial lists only music stations that are on the Dial", () => {
  const el = panel();
  assert.deepEqual(el._dialStations().map((p) => p.id), ["preset_1", "preset_2", "preset_5"]);
});

test("rotation alone never starts a station, however far it turns", async () => {
  const el = panel();
  el._stationStep(1);
  assert.equal(el._stationMode, true, "the first turn opens the selector");
  assert.equal(el._stationIndex, 0, "...and only opens it");
  for (let i = 0; i < 40; i++) { el._stationStep(i % 3 ? 1 : -1); advance(100); }
  await settle();
  assert.equal(starts(el).length, 0);
  assert.equal(el._stationArmed, false);
});

test("push asks, a separate push starts, exactly once, with the id and nothing else", async () => {
  const el = panel();
  el._stationStep(1);                    // opens on the first station
  el._stationStep(1); el._stationStep(1);  // -> preset_5
  assert.equal(el._stationCandidate().id, "preset_5");
  el._stationPush();
  assert.equal(el._stationArmed, true, "the first push only asks");
  assert.equal(starts(el).length, 0);
  let html = el._renderStationLcd();
  assert.match(html, /PUSH AGAIN TO START/);
  assert.match(html, /→ Loft speaker/, "the display names the speaker it will start on");
  advance(150);
  el._stationPush();                     // the second half of a double-click
  assert.equal(starts(el).length, 0, "a double-click can never be the confirming push");
  advance(400);
  el._stationPush();
  assert.equal(starts(el).length, 1);
  assert.deepEqual(starts(el)[0][1], { target: LOFT_SPEAKER, preset_id: "preset_5", origin: "dial" });
  html = el._renderStationLcd();
  assert.match(html, /TUNING…/);
  for (let i = 0; i < 5; i++) { el._stationPush(); el._stationStep(1); advance(500); }
  assert.equal(starts(el).length, 1, "nothing more is sent while it is with the backend");
});

test("the answer is shown, then the Mouth comes back", async () => {
  const el = panel({ answer: { ok: true, opening_count: 25,
                               target: { queue_id: LOFT_SPEAKER, name: "Loft speaker" } } });
  el._stationStep(1); el._stationPush(); advance(500); el._stationPush();
  await settle();
  assert.equal(el._stationBusy, false);
  assert.match(el._renderStationLcd(), /ON AIR ✓/);
  assert.match(el._notice.text, /On air: "Nineties" on Loft speaker/);
  assert.ok(el.calls.some(([t]) => t === "parlorwave_radio/station_live"), "the card re-reads");
  advance(5000);
  assert.equal(el._stationMode, false);
});

test("a refusal is the backend's words, and nothing is retried", async () => {
  const el = panel({ answer: { ok: false, reason: "target_not_playing",
                               message: "Start something playing on that speaker first." } });
  el._stationStep(1); el._stationPush(); advance(500); el._stationPush();
  await settle();
  assert.match(el._renderStationLcd(), /NOT STARTED/);
  assert.match(el._notice.text, /Start something playing/);
  assert.equal(starts(el).length, 1);
});

test("turning away takes the question back", () => {
  const el = panel();
  el._stationStep(1); el._stationPush();
  assert.equal(el._stationArmed, true);
  el._stationStep(1);
  assert.equal(el._stationArmed, false);
  advance(1000); el._stationPush();
  assert.equal(starts(el).length, 0, "the push after a turn asks again");
});

test("a station Station Setup tested too thin cannot even be asked", () => {
  const el = panel();
  el._stationStep(1); el._stationStep(1);          // -> preset_2 (thin)
  assert.equal(el._stationCandidate().id, "preset_2");
  el._stationPush(); advance(500); el._stationPush();
  assert.equal(el._stationArmed, false);
  assert.equal(starts(el).length, 0);
  assert.match(el._renderStationLcd(), /Too thin to go live/);
  // a verdict on an older term is out of date: not thin -- it needs a retest
  el._dial.data.presets[1].query = "90s Rock";
  assert.equal(el._stationBlock(el._stationCandidate()), "Needs retest in Station Setup");
});

test("the Dial starts only a preset tested by THIS station builder", () => {
  const el = panel();
  const p = el._dial.data.presets[0];
  delete p.last_test.builder_revision;                      // tested before revisions
  el._stationStep(1);
  assert.equal(el._stationCandidate().id, "preset_1");
  el._stationPush(); advance(500); el._stationPush();
  assert.equal(starts(el).length, 0);
  assert.match(el._renderStationLcd(), /Needs retest in Station Setup/);
  p.last_test.builder_revision = 1;
  assert.equal(el._stationBlock(p), "Needs retest in Station Setup");
  delete p.last_test;
  assert.equal(el._stationBlock(p), "Test it in Station Setup first");
  // a retest stores the current revision and the preset is startable again
  p.last_test = { query: "90s Rock", tracks: 25, artists: 11, viable: true, builder_revision: 2 };
  assert.equal(el._stationBlock(p), "");
  el._stationPush(); advance(500); el._stationPush();
  assert.equal(starts(el).length, 1);
});

test("thin only from a CURRENT test; an older builder's thin needs a retest; untested needs a test", () => {
  const el = panel();
  const p = el._dial.data.presets[1];                        // preset_2: thin, this builder
  el._stationStep(1); el._stationStep(1);
  assert.equal(el._stationCandidate().id, "preset_2");
  assert.equal(el._stationBlock(p), "Too thin to go live");
  assert.match(el._renderStationLcd(), /Too thin to go live/);
  // the SAME thin verdict from an older builder is no verdict at all
  for (const rev of [undefined, 1]) {
    if (rev === undefined) delete p.last_test.builder_revision;
    else p.last_test.builder_revision = rev;
    assert.equal(el._stationBlock(p), "Needs retest in Station Setup", `revision ${rev}`);
    assert.match(el._renderStationLcd(), /Needs retest in Station Setup/);
    assert.doesNotMatch(el._renderStationLcd(), /Too thin/);
  }
  // the backend's own judgement outranks a record that looks current here
  p.last_test.builder_revision = 2;
  el._dial.data.test_states = { preset_2: "stale" };
  assert.equal(el._stationBlock(p), "Needs retest in Station Setup");
  delete el._dial.data.test_states;
  delete p.last_test;
  assert.equal(el._stationBlock(p), "Test it in Station Setup first");
  assert.match(el._renderStationLcd(), /Test it in Station Setup first/);
  el._stationPush(); advance(500); el._stationPush();
  assert.equal(starts(el).length, 0, "none of the three can even be asked");
});

test("no speaker yet: the Dial says where to pick one and starts nothing", () => {
  const el = panel({ live: Object.assign({}, OFF, { last: null, dial_target: null }) });
  el._stationStep(1); el._stationPush(); advance(500); el._stationPush();
  assert.equal(starts(el).length, 0);
  assert.match(el._renderStationLcd(), /Pick a speaker on the Station tab first/);
});

test("the station on air is marked and is not re-started by pushing", () => {
  const el = panel({ live: ON_AIR });
  el._stationStep(1);
  assert.equal(el._stationCandidate().id, "preset_1", "the selector opens on the station on air");
  const html = el._renderStationLcd();
  assert.match(html, /★/);
  assert.match(html, /On air now/);
  el._stationPush(); advance(500); el._stationPush();
  assert.equal(starts(el).length, 0);
  el._stationStep(1); el._stationStep(1);            // -> preset_5: a switch
  el._stationPush();
  assert.match(el._renderStationLcd(), /PUSH AGAIN TO SWITCH/);
});

test("a preset retuned since its station started is a NEW station: the Dial may switch to it", async () => {
  // preset_1 went on air as "90s Rock"; Station Setup has since retuned it
  // to "Night Crossing" and retested it. Same id, different station.
  const el = panel({ live: ON_AIR });
  el._live.data.station.identity = "music|90s rock|0";
  const p = el._dial.data.presets[0];
  p.query = "Night Crossing";
  p.last_test = { query: "Night Crossing", tracks: 25, artists: 6, viable: true,
                  variant: 0, builder_revision: 2 };
  el._dial.data.identities = { preset_1: "music|night crossing|0", preset_5: "music|night crossing|0" };
  el._stationStep(1);
  assert.equal(el._stationCandidate().id, "preset_1");
  assert.equal(el._stationBlock(p), "", "not 'On air now' merely because the id is the same");
  assert.doesNotMatch(el._renderStationLcd(), /★|On air now/);
  el._stationPush(); advance(500); el._stationPush();
  assert.equal(starts(el).length, 1);
  assert.deepEqual(starts(el)[0][1], { target: LOFT_SPEAKER, preset_id: "preset_1", origin: "dial" });
});

test("On air now means the saved station IS the one on air: the backend's identity decides", () => {
  const el = panel({ live: ON_AIR });
  const st = el._live.data.station;
  const p = el._dial.data.presets[0];
  st.identity = "music|90s rock|0";
  el._dial.data.identities = { preset_1: "music|90s rock|0" };
  assert.equal(el._stationBlock(p), "On air now");
  // re-approved on another draw of the same term: a different station
  el._dial.data.identities = { preset_1: "music|90s rock|1" };
  assert.equal(el._stationBlock(p), "");
  // another preset can never be "on air" by sharing a term
  el._dial.data.identities = { preset_1: "music|90s rock|0", preset_5: "music|90s rock|0" };
  assert.equal(el._stationBlock(el._dial.data.presets[4]), "");
  // a backend without identities: the id AND the term, so a retune still frees it
  delete el._dial.data.identities; delete st.identity;
  assert.equal(el._stationBlock(p), "On air now");
  p.query = "Night Crossing";
  p.last_test = { query: "Night Crossing", tracks: 25, artists: 6, viable: true, builder_revision: 2 };
  assert.equal(el._stationBlock(p), "");
});

test("idle, the selector returns to the Mouth; an unanswered question just goes away", () => {
  const el = panel();
  el._stationStep(1);
  advance(3000);
  assert.equal(el._stationPrompt, true);
  assert.match(el._renderStationLcd(), /PUSH TO CHOOSE/);
  el._stationPush();
  advance(11000);
  assert.equal(el._stationMode, false);
  assert.equal(el._stationArmed, false);
  assert.equal(starts(el).length, 0);
});

test("a double-click is always OUTPUT, and it drops the station question", () => {
  const el = panel();
  el._hass = { states: { "select.out": { state: "Den", attributes: { options: ["Den", "Kitchen"] } } } };
  el._entityMap = { output: "select.out" };
  el._stationStep(1); el._stationPush();
  el._enterOutputMode();
  assert.equal(el._outputMode, true);
  assert.equal(el._stationMode, false);
  assert.equal(el._stationArmed, false);
  el._stationStep(1);
  assert.equal(el._stationMode, false, "turning in OUTPUT browses speakers, not stations");
  el._cancelOutputMode();
  assert.equal(starts(el).length, 0);
});

test("a question is about ONE station; if the saved list changes under it, the next push asks again", async () => {
  const el = panel({ answer: { ok: true, target: { name: "Loft speaker" }, opening_count: 5 } });
  el._stationStep(1);                                   // the Dial opens on Nineties
  assert.equal(el._stationCandidate().id, "preset_1");
  el._stationPush();                                     // asks about Nineties
  assert.equal(el._stationArmed, true);
  // Station Setup reorders the list while the question stands
  el._dial.data.presets = [PRESETS[4], PRESETS[0], PRESETS[1]];
  assert.equal(el._stationCandidate().id, "preset_5", "the pointer now stands on another station");
  advance(500);
  el._stationPush();
  await settle();
  assert.equal(starts(el).length, 0, "the push asks about Radio Heads; it does not start it unasked");
  assert.equal(el._stationArmedId, "preset_5");
  advance(500);
  el._stationPush();
  await settle();
  assert.equal(starts(el).length, 1);
  assert.equal(starts(el)[0][1].preset_id, "preset_5", "and only a second push starts what was asked about");
});

test("turning opens the Dial even with no stations saved, and it says how to reach the speakers", () => {
  const el = panel();
  el._dial.data.presets = [];
  el._stationStep(1);
  assert.equal(el._stationMode, true, "an empty Dial still opens");
  assert.equal(el._outputMode, false, "turning never opens the speaker list");
  const lcd = el._renderStationLcd();
  assert.match(lcd, /No stations saved/);
  assert.match(lcd, /Push twice for speakers/);
  advance(3000);
  assert.equal(el._stationPrompt, false, "an empty Dial is never prompted to push to choose");
  el._stationPush();
  assert.equal(el._stationArmed, false, "a push on an empty Dial asks nothing");
  advance(10999);
  assert.equal(el._stationMode, true, "the push restarted its 11 s, as on any Dial");
  advance(2);
  assert.equal(el._stationMode, false, "and it closes like any Dial");
});

/* THE KNOB'S CLICK PATH, run: _knobClick is what a real release that was
 * not a turn calls, with the clock the test's. A human double-click is two
 * releases ~150 ms apart. */
function withOutput(el) {
  el._hass = { states: { "select.out": { state: "Den", attributes: { options: ["Den", "Kitchen"] } } } };
  el._entityMap = { output: "select.out" };
  el.selects = [];
  el._select = (...a) => { el.selects.push(a); };
  return el;
}
const click = (el, gap = 0) => { if (gap) advance(gap); el._knobClick("right"); };

test("THE INVARIANT: a click that becomes a double-click never also confirms a station", async () => {
  for (const armedFor of [450, 1000, 5000]) {
    const el = withOutput(panel());
    el._stationStep(1);                             // the selector: preset_1
    click(el);                                      // asks
    assert.equal(el._stationArmed, true);
    advance(armedFor);                              // armed well past the 400 ms floor
    click(el);                                      // first half of a double-click...
    click(el, 150);                                 // ...and its second half
    assert.equal(el._outputMode, true, "the pair is OUTPUT");
    assert.equal(el._stationArmed, false, "and the station question is gone");
    advance(3000); await settle();
    assert.equal(starts(el).length, 0, `armed ${armedFor} ms: OUTPUT did not also start a station`);
    assert.deepEqual(el.selects, [], "and no speaker changed");
  }
});

test("armed, a slow deliberate second push starts exactly once", async () => {
  const el = withOutput(panel());
  el._stationStep(1);
  click(el);                                        // asks
  click(el, 800);                                   // a separate, single push
  assert.equal(starts(el).length, 0, "held for the double-click window");
  assert.match(el._renderStationLcd(), /PUSH AGAIN TO START/);
  advance(400); await settle();
  assert.equal(starts(el).length, 1);
  assert.deepEqual(starts(el)[0][1], { target: LOFT_SPEAKER, preset_id: "preset_1", origin: "dial" });
  assert.equal(el._outputMode, false);
  advance(2000); await settle();
  assert.equal(starts(el).length, 1, "exactly once");
});

test("idle, a double-click is OUTPUT and starts nothing", async () => {
  const el = withOutput(panel());
  click(el); click(el, 150);
  assert.equal(el._outputMode, true);
  assert.equal(el._stationMode, false);
  advance(2000); await settle();
  assert.equal(starts(el).length, 0);
  assert.deepEqual(el.selects, []);
});

test("click noise never starts twice, and never starts from a pair", async () => {
  // a burst of clicks 120 ms apart while armed: every pair is a double-click
  const a = withOutput(panel());
  a._stationStep(1); click(a); advance(1000);
  for (let i = 0; i < 8; i++) click(a, 120);
  advance(3000); await settle();
  assert.equal(starts(a).length, 0);
  assert.deepEqual(a.selects, [], "OUTPUT on the current speaker changes nothing");
  // a bouncing confirmation (two releases 10 ms apart) counts once
  const b = withOutput(panel());
  b._stationStep(1); click(b); advance(1000);
  click(b); click(b, 10);
  advance(1000); await settle();
  assert.equal(starts(b).length, 1);
  // slow pushes while that start is with the backend send nothing more
  for (let i = 0; i < 4; i++) click(b, 700);
  advance(2000); await settle();
  assert.equal(starts(b).length, 1);
  // a single push inside the 400 ms floor after asking is no confirmation
  const c = withOutput(panel());
  c._stationStep(1); click(c); click(c, 380);
  advance(2000); await settle();
  assert.equal(starts(c).length, 0);
  assert.equal(c._stationArmed, true, "the question still stands");
});

test("turning inside the held window takes the confirmation back", async () => {
  const el = withOutput(panel());
  el._stationStep(1); click(el); click(el, 1000);  // held
  advance(100); el._stationStep(1);                // turned away in time
  advance(2000); await settle();
  assert.equal(starts(el).length, 0);
  assert.equal(el._stationArmed, false);
});

test("the keyboard: arrows browse, Enter asks and confirms, Escape leaves", () => {
  const el = panel();
  el.connectedCallback();
  const key = (k) => { for (const fn of winListeners.keydown || []) fn({ key: k, preventDefault() {}, composedPath: () => [{ tagName: "BUTTON" }] }); };
  el._stationStep(1);
  key("ArrowRight");
  assert.equal(el._stationCandidate().id, "preset_2");
  key("ArrowLeft");
  key("Enter");
  assert.equal(el._stationArmed, true);
  advance(500);
  key("Enter");
  assert.equal(starts(el).length, 1);
  assert.equal(starts(el)[0][1].preset_id, "preset_1");
  const typing = { key: "Enter", preventDefault() { throw new Error("stole a key from a text box"); },
                   composedPath: () => [{ tagName: "INPUT" }] };
  for (const fn of winListeners.keydown || []) fn(typing);
  el.disconnectedCallback && el.disconnectedCallback();
});

test("only a single push can ask or start; turning code never does", () => {
  // The binding hands a release that was not a turn to _knobClick -- once,
  // and only after the drag check -- and never reaches a station itself.
  const bind = SRC.slice(SRC.indexOf("  _bindKnobControls() {"));
  assert.equal([...bind.matchAll(/this\._knobClick\(which\)/g)].length, 1);
  assert.doesNotMatch(bind, /_stationPush|_stationClick|_dialStart/);
  const up = bind.slice(bind.indexOf("const onUp = () => {"),
                        bind.indexOf('window.addEventListener("pointermove", onMove);'));
  assert.ok(up.indexOf("if (isDragging) {") < up.indexOf("this._knobClick(which)"),
            "a drag is a turn, never a click");
  const wheel = bind.slice(bind.indexOf('btn.addEventListener("wheel"'), bind.indexOf('btn.addEventListener("pointerdown"'));
  assert.match(wheel, /_stationStep/);
  assert.doesNotMatch(wheel, /_stationPush|_stationClick|_knobClick|_dialStart/);
  // In the click: a double-click never pushes, and a single click reaches
  // the station through ONE call, in the station-selector branch.
  const click = SRC.slice(SRC.indexOf("  _knobClick(which) {"), SRC.indexOf("  async _dialStart(p) {"));
  const dbl = click.slice(0, click.indexOf("this._lastKnobClick[which] = now;"));
  assert.doesNotMatch(dbl, /_stationPush|_stationClick|_dialStart/, "a double-click never pushes");
  assert.equal([...click.matchAll(/this\._stationClick\(\)/g)].length, 1, "one call site");
  assert.doesNotMatch(click, /_stationPush\(|_dialStart/);
  const single = click.slice(click.indexOf('} else if (which === "right" && this._stationMode) {'));
  assert.ok(single.indexOf("this._stationClick()") < single.indexOf("} else {"));
});

test("the Dial holds a preset id and no station logic", () => {
  const block = SRC.slice(SRC.indexOf("  /* --- The Dial: saved stations on the right knob"),
                          SRC.indexOf("  _setCadence(value) {"));
  const code = block.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
  const used = new Set([...code.matchAll(/_ws\("([^"]+)"/g)].map((m) => m[1]));
  assert.deepEqual([...used], ["parlorwave_radio/station_live_start"]);
  for (const banned of ["query:", "intent", "station_preview", "tracks", "uri", "resolve",
                        "default_request_output", "callService"]) {
    assert.ok(!code.includes(banned), `the Dial code mentions ${banned}`);
  }
});

// ======================================================================
// 2. THE REQUEST LINE V2: one conversation with the DJ, one dispatcher
// ======================================================================
/* Pinned by what each message SENDS. The backend's mix reader hears every
 * message first (except transport and steering words); a message the
 * reader does not take is routed by rlIntent to ONE existing action -- a
 * song next, a station QUESTION, an answer -- and words it does not
 * recognise are never a station. Owner, 2026-11-17: "Add a Christmas song
 * every 3rd song" opened the Start Station form; it must be acknowledged
 * by the DJ and start nothing else. */
const MIX = { label: "a Christmas song every third song", until: "6:00 PM",
              every: 3, theme: "christmas", queue_id: "house-queue" };
const HOUSE_Q = "house-queue";
const NOT_MIX = () => ({ handled: false, ok: false, reason: "not_a_mix_request", reply: "" });

function rlPanel({ live = OFF, mixAnswer = NOT_MIX, status = null, song = null, answer = null,
                   targets = null, program } = {}) {
  const el = panel({ live, answer });
  const base = el._ws;
  el._ws = (type, extra) => {
    if (type === "parlorwave_radio/mix") {
      el.calls.push([type, extra]);
      const a = mixAnswer(extra.text);
      return a instanceof Error ? Promise.reject(a) : Promise.resolve(a);
    }
    if (type === "parlorwave_radio/mix_status") {
      el.calls.push([type, extra]);
      // a V2 backend answers with a `program` key (null when nothing is asked)
      return Promise.resolve(program === undefined ? { mix: status, queue_id: HOUSE_Q }
                                                   : { mix: status, queue_id: HOUSE_Q, program });
    }
    if (type === "parlorwave_radio/request_song") {
      el.calls.push([type, extra]);
      return song instanceof Error ? Promise.reject(song) : Promise.resolve(song || {});
    }
    if (type === "parlorwave_radio/station_live_targets" && targets) {
      el.calls.push([type, extra]);
      return Promise.resolve(targets);
    }
    return base(type, extra);
  };
  el._chat = { msgs: [], seq: 0 };
  el._rlSpeakerName = () => "All Rooms group";
  return el;
}
const say = async (el, text) => { el._reqLine.text = text; await el._rlSend(); await settle(); };
const sent = (el, type) => el.calls.filter(([t]) => t === type);
const lastDj = (el) => [...el._chat.msgs].reverse().find((m) => m.who === "dj");
const NOTHING_STARTED = (el) => {
  assert.equal(starts(el).length, 0, "no station started");
  assert.equal(sent(el, "parlorwave_radio/station_live_targets").length, 0, "no speaker list fetched");
  assert.equal(el._reqLine.confirm, false, "no station question");
};

test("THE OWNER'S SENTENCE: the DJ acknowledges the mix, and no station form opens", async () => {
  const el = rlPanel({ mixAnswer: () => ({ handled: true, ok: true, mix: MIX,
    reply: "You got it: a Christmas song every third song, mixed into what's playing, until 6:00 PM. I found 34 to choose from." }) });
  await say(el, "Add a Christmas song every 3rd song");
  assert.deepEqual(sent(el, "parlorwave_radio/mix").map(([, x]) => x), [{ text: "Add a Christmas song every 3rd song" }]);
  NOTHING_STARTED(el);
  assert.equal(sent(el, "parlorwave_radio/request_song").length, 0);
  assert.deepEqual(el._chat.msgs.map((m) => [m.who, m.state]), [["you", "sent"], ["dj", "ok"]]);
  assert.match(lastDj(el).text, /^You got it: a Christmas song every third song/);
  assert.equal(el._reqLine.text, "", "the box is cleared");
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /Mixing in a Christmas song every third song · until 6:00 PM/);
  assert.match(html, /id="rl-mix-stop"/);
  assert.match(html, /<button id="rl-send" >Send<\/button>/);
  assert.doesNotMatch(html, /rl-confirm|rl-target|Go on air|Start station</, "no station form anywhere");
  assert.doesNotMatch(html, /id="rl-go"/, "the old Start station button is gone");
});

test("an empty Send sends nothing and says nothing", async () => {
  const el = rlPanel();
  await say(el, "   ");
  assert.equal(el.calls.length, 0);
  assert.equal(el._chat.msgs.length, 0);
});

test("a second Send while the DJ is answering is not a second message", async () => {
  let release;
  const el = rlPanel({ mixAnswer: () => new Promise((r) => { release = r; }) });
  el._ws = ((inner) => (type, extra) => {
    if (type === "parlorwave_radio/mix") { el.calls.push([type, extra]); return new Promise((r) => { release = r; }); }
    return inner(type, extra);
  })(el._ws);
  el._reqLine.text = "add a Christmas song every third song";
  const first = el._rlSend();
  el._reqLine.text = "add a Christmas song every third song";
  await el._rlSend();
  assert.equal(sent(el, "parlorwave_radio/mix").length, 1, "one press while answering is ignored");
  release({ handled: true, ok: true, mix: MIX, reply: "You got it." });
  await first; await settle();
  assert.equal(el._chat.msgs.filter((m) => m.who === "you").length, 1);
});

test("a song is requested through request_song, and the DJ says what was lined up", async () => {
  const el = rlPanel({ song: { action: "inserted_local_next", track: { title: "Jeremy", artist: "Pearl Jam" } } });
  await say(el, "play Jeremy by Pearl Jam");
  assert.equal(sent(el, "parlorwave_radio/mix").length, 1, "the mix reader hears it first");
  assert.deepEqual(sent(el, "parlorwave_radio/request_song").map(([, x]) => x), [{ title: "Jeremy", artist: "Pearl Jam" }]);
  NOTHING_STARTED(el);
  assert.equal(lastDj(el).state, "ok");
  assert.equal(lastDj(el).text, "Up next: “Jeremy” by Pearl Jam.");
});

test("a song request the backend refuses is said in words, and nothing else is tried", async () => {
  const el = rlPanel({ song: { action: "none", result: { status: "local_not_found" } } });
  await say(el, "queue up Alive");
  assert.deepEqual(sent(el, "parlorwave_radio/request_song")[0][1], { title: "Alive" });
  assert.equal(lastDj(el).state, "err");
  assert.match(lastDj(el).text, /“Alive” is not in your Music Assistant library\./);
  NOTHING_STARTED(el);
});

test("a station is a QUESTION under the DJ's line; only Go on air starts it, exactly once", async () => {
  const el = rlPanel();
  await say(el, "start a Cold Orchard station");
  assert.equal(sent(el, "parlorwave_radio/mix").length, 1);
  assert.equal(starts(el).length, 0, "asking sends nothing");
  assert.equal(el._reqLine.confirm, true);
  assert.equal(el._reqLine.asked, "Cold Orchard");
  assert.equal(String(el._reqLine.msg), String(lastDj(el).id), "the question belongs to the DJ's line");
  assert.match(lastDj(el).text, /I can start a “Cold Orchard” station\./);
  await settle();
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /Start a “Cold Orchard” station on Loft speaker\?/);
  assert.match(html, /value="media_player.loft_speaker"\s+selected/, "the backend's dial_target is offered first");
  assert.doesNotMatch(html, /value="00000000-west-wing"/, "the house output is never offered");
  el._reqStart();
  assert.equal(starts(el).length, 1);
  assert.deepEqual(starts(el)[0][1], { target: LOFT_SPEAKER, intent: {
    kind: "music", origin: "request_line", label: "Cold Orchard", query: "Cold Orchard" } });
  assert.match(el._renderRequestLine(el._liveData()), /Building station “Cold Orchard”…/);
  el._reqStart();
  assert.equal(starts(el).length, 1, "one press, one start");
});

test("on air, the question is a switch on the station's own speaker, and the result is said", async () => {
  const el = rlPanel({ live: ON_AIR, answer: { ok: true, opening_count: 25,
    target: { queue_id: LOFT_SPEAKER, name: "Loft speaker" },
    station: { strategy: "artist_radio", seed_artist: "Marlow Bay" } } });
  await say(el, "change the station to Marlow Bay");
  assert.equal(sent(el, "parlorwave_radio/station_live_targets").length, 0, "a switch never looks for another speaker");
  assert.match(el._renderRequestLine(el._liveData()), /Change the station on Loft speaker to “Marlow Bay”\?/);
  el._reqStart();
  assert.equal(starts(el)[0][1].target, LOFT_SPEAKER);
  await settle();
  assert.equal(el._reqLine.confirm, false);
  assert.equal(lastDj(el).state, "ok");
  assert.match(lastDj(el).text, /On air: Artist station · Marlow Bay on Loft speaker\. 25 songs/);
});

test("a station refusal is the backend's words, and the question closes", async () => {
  const el = rlPanel({ answer: { ok: false, reason: "station_too_thin",
                                 message: "Only 4 songs in the library fit this station." } });
  await say(el, "70s Country radio"); el._reqStart(); await settle();
  assert.equal(el._reqLine.confirm, false);
  assert.equal(lastDj(el).state, "err");
  assert.match(lastDj(el).text, /^The station did not start: Only 4 songs in the library fit this station\./);
});

test("the DJ's own house speaker is named, never offered, never taken over from here", async () => {
  const targets = { ok: true, targets: [
    { queue_id: HOUSE_Q, name: "All Rooms group", eligible: true, handover: true },
    { queue_id: LOFT_SPEAKER, name: "Loft speaker", eligible: true } ] };
  const el = rlPanel({ targets, live: Object.assign({}, OFF, {
    dial_target: { queue_id: HOUSE_Q, name: "All Rooms group" } }) });
  el._mixQueue = HOUSE_Q;
  await say(el, "start a 90s rock station");
  await settle();
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /All Rooms group is\s+playing your own music, so a station is not started there/);
  assert.doesNotMatch(html, /<option value="house-queue"/);
  assert.equal(el._reqTargetFor(el._liveData()), "", "no speaker is chosen for the listener");
  el._reqStart();
  assert.equal(starts(el).length, 0);
});

test("following a house speaker, no speaker is pre-selected; Go on air waits for the listener's own pick", async () => {
  const targets = { ok: true, targets: [
    { queue_id: HOUSE_Q, name: "All Rooms group", eligible: true, handover: true, dj_output: true },
    { queue_id: LOFT_SPEAKER, name: "Loft speaker", eligible: true } ] };
  for (const known of [true, false]) {          // the DJ's speaker read, or not yet
    const el = rlPanel({ targets });            // OFF: the last station was on Loft speaker
    el._mixQueue = known ? HOUSE_Q : null;
    el._reqTarget = LOFT_SPEAKER;               // picked for an EARLIER question
    await say(el, "start a 90s rock station");
    await settle();
    const html = el._renderRequestLine(el._liveData());
    assert.match(html, /<option value="" selected>Choose a speaker/, "a speaker was chosen for the listener");
    assert.doesNotMatch(html, /value="media_player.loft_speaker"\s+selected/);
    assert.match(html, /<button id="rl-confirm" disabled>/);
    assert.equal(el._reqTargetFor(el._liveData()), "");
    el._reqStart();
    assert.equal(starts(el).length, 0, "Go on air without a pick started a station");
    el._reqLine.picked = LOFT_SPEAKER;          // the listener picks it in THIS question
    assert.equal(el._reqTargetFor(el._liveData()), LOFT_SPEAKER);
    el._reqStart();
    assert.deepEqual(starts(el).map(([, x]) => x.target), [LOFT_SPEAKER]);
  }
});

test("not following a house speaker, the last station's speaker is still offered first, as before", async () => {
  const el = rlPanel();                         // TARGETS: no handover row
  el._mixQueue = LOFT_SPEAKER;
  await say(el, "start a 90s rock station");
  await settle();
  assert.match(el._renderRequestLine(el._liveData()), /value="media_player.loft_speaker"\s+selected/);
});

test("a bare term is ASKED about: Start a station opens the question, No thanks closes it", async () => {
  const el = rlPanel();
  await say(el, "Cold Orchard");
  NOTHING_STARTED(el);
  const offer = lastDj(el);
  assert.deepEqual(offer.offer, { kind: "station", term: "Cold Orchard" });
  assert.match(offer.text, /Do you want a “Cold Orchard” station\?/);
  assert.match(el._renderRequestLine(el._liveData()), /data-rl-offer="\d+" data-rl-yes="1"/);
  el._rlOffer(offer.id, false);
  assert.equal(offer.offer, undefined);
  NOTHING_STARTED(el);
  await say(el, "Marlow Bay");
  el._rlOffer(lastDj(el).id, true);
  assert.equal(el._reqLine.confirm, true);
  assert.equal(el._reqLine.asked, "Marlow Bay");
  assert.equal(starts(el).length, 0, "the offer only asks");
});

test("words it cannot use are answered honestly and change nothing", async () => {
  for (const words of ["tell me a joke", "how does this work?"]) {
    const el = rlPanel();
    await say(el, words);
    NOTHING_STARTED(el);
    assert.equal(sent(el, "parlorwave_radio/request_song").length, 0);
    assert.equal(lastDj(el).state, "unsupported");
    assert.match(lastDj(el).text, /^I can't do that yet, so nothing changed\./);
  }
});

test("steering and transport words never reach the mix reader, and claim nothing", async () => {
  for (const [words, said] of [["no more Pearl Jam", /can't steer the music by artist or genre yet/],
                                ["more Pearl Jam", /can't steer/], ["skip", /The controls above skip/],
                                ["turn it up", /The controls above/]]) {
    const el = rlPanel({ mixAnswer: () => ({ handled: true, ok: true, mix: null, reply: "Okay, no more Christmas songs." }) });
    el._mix = MIX;
    await say(el, words);
    assert.equal(sent(el, "parlorwave_radio/mix").length, 0, `${words} was sent to the mix reader`);
    assert.equal(el._mix, MIX, "the running mix is untouched");
    NOTHING_STARTED(el);
    assert.equal(lastDj(el).state, "unsupported");
    assert.match(lastDj(el).text, said);
  }
});

// --- Conversational Music Programming V2 -----------------------------------
const PROGRAM = { queue_id: HOUSE_Q, summary: "Pearl Jam every third song and a little Beatles",
                  prefs: [], requests: [{ id: "r1", title: "Jeremy", artist: "Pearl Jam",
                                          state: "waiting", waiting_for: "news" }] };

test("V2: on a backend that reads V2, steering words go to the one door and its answer is said", async () => {
  for (const words of ["no more Pearl Jam", "more Pearl Jam", "a little less country", "stop playing Pearl Jam"]) {
    const el = rlPanel({ program: null, mixAnswer: (t) => ({ handled: true, ok: true, mix: null,
      program: PROGRAM, reply: `DJ: ${t}` }) });
    await say(el, words);
    assert.deepEqual(sent(el, "parlorwave_radio/mix").map(([, x]) => x.text), [words]);
    assert.equal(lastDj(el).text, `DJ: ${words}`);
    assert.equal(lastDj(el).state, "ok");
    NOTHING_STARTED(el);
    assert.equal(sent(el, "parlorwave_radio/request_song").length, 0);
  }
});

test("V2: until the backend has said it reads V2, steering is answered here (Lab F2)", async () => {
  const el = rlPanel({ mixAnswer: () => ({ handled: true, ok: true, mix: null, reply: "Okay, no more Christmas songs." }) });
  el._mix = MIX;
  await say(el, "no more Pearl Jam");
  assert.equal(sent(el, "parlorwave_radio/mix").length, 0);
  assert.equal(sent(el, "parlorwave_radio/mix_status").length, 1, "it asked the backend first");
  assert.equal(el._mix, MIX);
  assert.match(lastDj(el).text, /can't steer the music by artist or genre yet/);
});

test("V2: the line shows the program and the songs lined up; a refusal still updates it", async () => {
  const el = rlPanel({ program: PROGRAM, status: { ...MIX, label: PROGRAM.summary },
    mixAnswer: () => ({ handled: true, ok: false, reason: "too_many", mix: null, program: null,
                        reply: "I'm already working three things in." }) });
  await el._fetchMix();
  assert.equal(el._mixV2, true);
  let html = el._renderRequestLine(el._liveData());
  assert.match(html, /Mixing in Pearl Jam every third song and a little Beatles · until 6:00 PM/);
  assert.match(html, /Lined up: “Jeremy”/);
  assert.match(html, /id="rl-mix-stop"/);
  await say(el, "mix in some jazz");
  assert.equal(lastDj(el).state, "err");
  html = el._renderRequestLine(el._liveData());
  assert.doesNotMatch(html, /Lined up|rl-mix-stop/, "the backend's program, not a stale one");
  NOTHING_STARTED(el);
});

test("V2: a song asked for in words goes to the door first; a pre-V2 answer still reaches request_song", async () => {
  const el = rlPanel({ program: null, mixAnswer: () => ({ handled: true, ok: true, mix: null,
    program: { ...PROGRAM, requests: [] }, reply: "“Jeremy” by Pearl Jam is up next." }) });
  await say(el, "play Jeremy by Pearl Jam next");
  assert.equal(sent(el, "parlorwave_radio/request_song").length, 0, "one request path");
  assert.equal(lastDj(el).text, "“Jeremy” by Pearl Jam is up next.");
  const old = rlPanel({ song: { action: "inserted_local_next", track: { title: "Jeremy", artist: "Pearl Jam" } } });
  await say(old, "play Jeremy by Pearl Jam");
  assert.equal(sent(old, "parlorwave_radio/request_song").length, 1);
});

test("a mix door that fails is 'nothing changed', never a station", async () => {
  const el = rlPanel({ mixAnswer: () => new Error("backend") });
  await say(el, "add a Christmas song every third song");
  NOTHING_STARTED(el);
  assert.equal(lastDj(el).state, "err");
  assert.match(lastDj(el).text, /couldn't reach the mix just now, so nothing changed/);
  await say(el, "back to normal");
  assert.match(lastDj(el).text, /couldn't reach the mix/);
  // a song is not about the mix: it is still requested
  const el2 = rlPanel({ mixAnswer: () => new Error("backend"),
                        song: { action: "inserted_local_next", track: { title: "Jeremy", artist: "Pearl Jam" } } });
  await say(el2, "play Jeremy by Pearl Jam");
  assert.equal(sent(el2, "parlorwave_radio/request_song").length, 1);
});

test("a follow-up needs no subject, and Back to normal is said in the conversation", async () => {
  const el = rlPanel({ mixAnswer: (t) => /normal/.test(t)
    ? { handled: true, ok: true, mix: null, reply: "Okay, no more Christmas songs." }
    : { handled: true, ok: true, mix: { ...MIX, every: 2, label: "a Christmas song every other song" },
        reply: "Okay, a Christmas song every other song from here on, until 6:00 PM." } });
  el._mix = MIX;
  await say(el, "make that every other song");
  assert.equal(el._mix.every, 2);
  // the button's own path (bindings): a "you" line, then the same dispatcher
  el._rlSay("you", "Back to normal", "sent"); await el._rlRun("back to normal"); await settle();
  assert.deepEqual(sent(el, "parlorwave_radio/mix").map(([, x]) => x.text), ["make that every other song", "back to normal"]);
  assert.equal(el._mix, null);
  assert.doesNotMatch(el._renderRequestLine(el._liveData()), /rl-mix-stop/);
  assert.equal(lastDj(el).text, "Okay, no more Christmas songs.");
});

test("a mix refusal keeps the DJ's words and asks no station question", async () => {
  const el = rlPanel({ mixAnswer: () => ({ handled: true, ok: false, reason: "theme_unknown",
    reply: "I can only mix in Christmas music so far." }) });
  await say(el, "add a polka song every third song");
  NOTHING_STARTED(el);
  assert.equal(lastDj(el).state, "err");
  assert.equal(lastDj(el).text, "I can only mix in Christmas music so far.");
});

test("what's playing is read from the screen's own state, never guessed", async () => {
  const el = rlPanel();
  el._track = () => ({ kind: "music", title: "Snow on Lantern Hill", artist: "The Paper Larks" });
  await say(el, "what's playing?");
  assert.equal(lastDj(el).text, "Now playing on All Rooms group: “Snow on Lantern Hill” by The Paper Larks.");
  el._track = () => ({ kind: "music", title: null });
  await say(el, "who is this");
  assert.equal(lastDj(el).text, "Nothing is playing on All Rooms group right now.");
  NOTHING_STARTED(el);
  assert.equal(sent(el, "parlorwave_radio/request_song").length, 0);
});

test("is a mix running reads mix_status; which speaker names the DJ's", async () => {
  const el = rlPanel({ status: MIX });
  await say(el, "is a mix running?");
  assert.equal(sent(el, "parlorwave_radio/mix_status").length, 1);
  assert.match(lastDj(el).text, /^Mixing in a Christmas song every third song until 6:00 PM\./);
  assert.equal(el._mixQueue, HOUSE_Q, "the backend's speaker is the one identity");
  await say(el, "which speaker");
  assert.match(lastDj(el).text, /^I'm on All Rooms group\./);
});

test("Clear empties the conversation on this screen and nothing else", async () => {
  const el = rlPanel({ mixAnswer: () => ({ handled: true, ok: true, mix: MIX, reply: "You got it." }) });
  await say(el, "add a Christmas song every third song");
  const before = el.calls.length;
  el._rlClear();
  assert.equal(el._chat.msgs.length, 0);
  assert.equal(el._mix, MIX, "the mix keeps running");
  assert.equal(el.calls.length, before, "clearing sends nothing");
  assert.match(el._renderRequestLine(el._liveData()), /Mixing in a Christmas song/);
});

test("a reload shows the conversation and re-sends nothing; an unanswered line says so", async () => {
  const store = new Map();
  globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null),
                              setItem: (k, v) => { store.set(k, String(v)); } };
  try {
    const el = rlPanel({ mixAnswer: () => new Promise(() => {}) });   // never answers
    el._reqLine.text = "add a Christmas song every third song";
    el._rlSend();                                                     // left pending
    await settle();
    const fresh = new PanelClass();
    const calls = [];
    fresh._ws = (t, x) => { calls.push([t, x]); return Promise.resolve({}); };
    assert.deepEqual(fresh._chat.msgs.map((m) => m.who), ["you", "dj"]);
    assert.equal(fresh._chat.msgs[0].text, "add a Christmas song every third song");
    assert.equal(fresh._chat.msgs[1].state, "info");
    assert.match(fresh._chat.msgs[1].text, /was not sent again/);
    assert.equal(calls.length, 0, "nothing is sent on load");
  } finally {
    delete globalThis.localStorage;
  }
});

test("what is typed survives a re-render, escaped", () => {
  const el = rlPanel();
  el._reqLine.text = "Progressive <Rock>";
  assert.match(el._renderRequestLine(el._liveData()), /value="Progressive &lt;Rock&gt;"/);
});

test("a Start Radio station blocks a station question, in the DJ's words", async () => {
  const el = rlPanel({ live: Object.assign({}, OFF, { legacy_station_active: true }) });
  await say(el, "start a 90s rock station");
  NOTHING_STARTED(el);
  assert.equal(lastDj(el).state, "err");
  assert.match(lastDj(el).text, /A Start Radio station is running/);
});

test("the Request Line is offered even when the on-air state is unknown; only a station waits", async () => {
  const el = rlPanel();
  el._live = { at: NOW, data: null, error: true };
  const card = el._renderRequestLineCard();
  assert.match(card, /id="rl-text"/);
  assert.match(card, /id="rl-send"/);
  await say(el, "start a 90s rock station");
  NOTHING_STARTED(el);
  assert.match(lastDj(el).text, /can't read the station state right now/);
});

test("the on-air card shows where a station came from, and carries no second Request Line", () => {
  const el = panel({ live: ON_AIR });
  el._esc = el._esc || ((s) => String(s));
  const html = el._renderOnAirStationCard();
  assert.match(html, /started from the Dial/);
  const rl = el._renderRequestLineCard();
  assert.match(rl, /aria-label="Request Line"/);
  assert.match(rl, /id="rl-text"/);
  assert.doesNotMatch(html, /id="rl-text"/);
});

test("a page running an older panel than Home Assistant serves says so, and only then", () => {
  const el = rlPanel();
  const panels = (v) => ({ "parlorwave-radio": { config: { _panel_custom: {
    name: "parlorwave-radio-panel", module_url: `/parlorwave_radio_panel/parlorwave-radio-panel.js?v=${v}` } } } });
  el._panelLoadedV = () => "fd6d60beb8fb";
  el._hass = { panels: panels("7a4e09fed362") };
  assert.equal(el._panelStale(), true);
  assert.match(el._renderRequestLine(el._liveData()), /ParlorWave was updated after\s+this page opened\..*id="rl-reload"/s);
  el._hass = { panels: panels("fd6d60beb8fb") };
  assert.equal(el._panelStale(), false, "the same version is not stale");
  el._hass = { panels: {} };
  assert.equal(el._panelStale(), false, "no panel listed is not stale");
  el._panelLoadedV = () => null;
  el._hass = { panels: panels("7a4e09fed362") };
  assert.equal(el._panelStale(), false, "a copy loaded without ?v= (under test) is never stale");
  assert.doesNotMatch(el._renderRequestLine(el._liveData()), /rl-reload/);
});

test("the mix line follows mix_status, and a failed read is no mix", async () => {
  const el = rlPanel({ status: MIX });
  await el._fetchMix();
  assert.equal(el._mix.label, MIX.label);
  el._ws = () => Promise.reject(new Error("backend"));
  await el._fetchMix();
  assert.equal(el._mix, null);
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message}\n`);
    process.exitCode = 1;
  }
}
Date.now = realNow;
process.stdout.write(`\n${passed}/${tests.length} panel Dial/Request Line tests passed\n`);
