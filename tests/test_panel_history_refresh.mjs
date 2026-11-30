/* AIR CHECK HISTORY FOLLOWS THE AIR CHECK, EXECUTED.
 *
 * The defect, on an invented evening: History was opened at about 19:35,
 * read once, and never again. The Air Check card above it moved on to the
 * 19:43 story and then 19:51, while the open list still ended at 19:33, so
 * the story was in neither. Every backend record had it. This file pins the
 * panel-only fix:
 *
 *   - an OPEN list is read again when the break the card features changes,
 *     and the break that just left the card is then in the list;
 *   - a collapsed list costs nothing: no reads, whatever airs;
 *   - no redundant reads: not on a routine update, not when a break merely
 *     finishes (same ref), not on a missing ref, never two at once, and a
 *     failed read is not retried on every update;
 *   - 25 rows (the backend's HISTORY_MAX), never 10;
 *   - a refresh replaces the list: no duplicate rows;
 *   - the reader keeps their place: on the same ROW when rows were added
 *     above, at the top (newest) when they were at the top;
 *   - nothing is written.
 *
 *   node ha/tests/test_panel_history_refresh.mjs      (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { backendContract } from "./backend_contract.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");

class FakeEl {
  constructor() { this.dataset = {}; this._byId = {}; }
  addEventListener() {}
  removeEventListener() {}
  getElementById(id) { return this._byId[id] || null; }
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
await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const settle = () => new Promise((r) => setTimeout(r, 0));

/* A laid-out .history list as a browser would give it: rows ROW_H tall,
 * stacked from the list's top at LIST_TOP, moved by scrollTop. */
const ROW_H = 50, LIST_TOP = 100;
class FakeList {
  constructor(keys) {
    this.scrollTop = 0;
    this.rows = keys.map((k, i) => ({
      dataset: { hkey: k },
      getBoundingClientRect: () => {
        const top = LIST_TOP + i * ROW_H - this.scrollTop;
        return { top, bottom: top + ROW_H };
      },
    }));
  }
  getBoundingClientRect() { return { top: LIST_TOP, bottom: LIST_TOP + 200 }; }
  querySelectorAll(sel) { return sel === ".hrow[data-hkey]" ? this.rows : []; }
}
const keysOf = (html) => [...html.matchAll(/data-hkey="([^"]*)"/g)].map((m) => m[1]);

const row = (id, at, type = "dj_break") => ({ id, at, type, text: `aired ${at}` });

/* The ref the Air Check card features, worked out here the way
 * _renderLastBreak does, so the harness does not lean on the code under test. */
function featured(el) {
  const a = el._hass.states["sensor.dj"].attributes;
  return (a.on_air_break ? a.on_air_break_id : a.last_break_id) || null;
}

/* The panel on On Air, its DJ status sensor driven by the test, every other
 * read stubbed out. `_render` does what the real one does to the History
 * list: save its place, replace the element with one drawn from
 * _renderHistory, restore. Only the history reads go through `_ws`. */
function onAir({ answers } = {}) {
  const el = new PanelClass();
  el._view = "onair";
  el._entityMap = { dj_status: "sensor.dj" };
  el._voiceLib = {};
  el.writes = [];
  el.reads = [];
  el.pending = [];
  el._hass = {
    states: { "sensor.dj": { state: "waiting", attributes: {} } },
    callService: (...a) => { el.writes.push(["service", ...a]); return Promise.resolve(); },
    callWS: (...a) => { el.writes.push(["ws", ...a]); return Promise.resolve({}); },
  };
  for (const m of ["_maybeRefreshWaveform", "_fetchReadiness", "_fetchDial", "_fetchLive",
                   "_syncPlaybackClock", "_checkPlayerTrack", "_syncPalette",
                   "_settleVolumeHold", "_fetchEntities", "_fetchVoiceLib"]) el[m] = () => {};
  el._ready = { at: Date.now(), key: undefined };
  el._readinessKey = () => undefined;
  el._dial = { at: Date.now() }; el._live = { at: Date.now() };
  el._ws = (type, extra) => {
    if (type !== "parlorwave_radio/history") throw new Error(`unexpected read ${type}`);
    el.reads.push(extra);
    // `answers`: queued replies; a function answers from what is on air now
    return new Promise((resolve, reject) => el.pending.push({ resolve, reject }));
  };
  el.answer = async (rows) => { el.pending.shift().resolve({ history: rows }); await settle(); };
  el.fail = async () => { el.pending.shift().reject(new Error("backend down")); await settle(); };
  let list = null;
  el.shadowRoot.querySelector = (sel) => (sel === ".history" ? list : null);
  el.list = () => list;
  el.renders = 0;
  el._render = () => {
    el.renders++;
    el._saveHistoryScroll();
    const html = el._historyOpen ? el._renderHistory(featured(el)) : "";
    list = html.includes('class="history"') ? new FakeList(keysOf(html)) : null;
    el._restoreHistoryScroll();
  };
  el.dj = (attrs) => {           // a Home Assistant update of the DJ status sensor
    el._hass = { ...el._hass, states: { "sensor.dj": { state: "waiting", attributes: attrs } } };
    el.hass = el._hass;
  };
  el.open = () => { el._historyOpen = true; el._fetchHistory(); el._render(); };
  return el;
}
const last = (id) => ({ on_air_break: false, last_break_id: id });
const live = (id, prev) => ({ on_air_break: true, on_air_break_id: id, last_break_id: prev });

// ---------------------------------------------------------------------------

test("an evening with a Featured Story: the story that aired while History was open is in it", async () => {
  const el = onAir();
  const NEWS = row("n1933", "2026-03-05T19:33:32", "news_bulletin");
  const INTRO = row("i1933", "2026-03-05T19:33:00", "news_intro");
  const STORY = row("s1943", "2026-03-05T19:43:01");
  const B1947 = row("b1947", "2026-03-05T19:47:01");
  el.dj(last("i1933"));                         // 19:35, the card shows the news intro
  el.open();
  assert.equal(el.reads.length, 1);
  await el.answer([NEWS, INTRO]);
  el.dj(last("i1933"));                         // routine updates: nothing to read
  el.dj(last("i1933"));
  assert.equal(el.reads.length, 1, "a routine update read History again");
  el.dj(live("s1943", "i1933"));                // 19:43, the Featured Story on air
  assert.equal(el.reads.length, 2, "a new break on air did not refresh the open list");
  await el.answer([STORY, NEWS, INTRO]);
  el.dj(last("s1943"));                         // it finishes: same break, no read
  assert.equal(el.reads.length, 2, "a break finishing is not a change");
  assert.ok(!keysOf(el._renderHistory(featured(el))).includes("s1943"),
            "the featured break is read twice (card and list)");
  el.dj(live("b1947", "s1943"));                // 19:47, the next break on air
  assert.equal(el.reads.length, 3);
  await el.answer([B1947, STORY, NEWS, INTRO]);
  const shown = keysOf(el._renderHistory(featured(el)));
  assert.deepEqual(shown, ["s1943", "n1933", "i1933"],
                   "the story is not in History once the card moved past it");
  assert.equal(el.pending.length, 0);
  assert.deepEqual(el.writes, [], "presenting History wrote something");
});

test("collapsed History reads nothing, whatever airs", () => {
  const el = onAir();
  for (const r of ["a", "b", "c", "d"]) { el.dj(live(r, "z")); el.dj(last(r)); }
  assert.equal(el.reads.length, 0);
  assert.equal(el._history, null);
});

test("History is read 25 rows at a time, the backend's maximum, never 10", () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  assert.deepEqual(el.reads, [{ limit: 25 }]);
  // the backend's own HISTORY_MAX: its source here, the exported contract in a public checkout
  const max = backendContract().now_playing.HISTORY_MAX;
  assert.equal(max, 25, "now_playing.HISTORY_MAX moved; the panel limit must follow it");
  const src = readFileSync(PANEL, "utf8");
  assert.ok(src.includes("const HISTORY_LIMIT = 25;"));
  assert.ok(!/parlorwave_radio\/history", \{ limit: 10 \}/.test(src), "a 10-row read is left");
});

test("a missing ref is not a change, and coming back to the same one is not either", async () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  await el.answer([row("a", "t1")]);
  el.dj({});                                     // the entity mid-reload: no ref at all
  el.dj({ on_air_break: true });                 // an older backend: on air, no id
  el.dj(last("a"));
  assert.equal(el.reads.length, 1);
});

test("never two reads at once; a change during a read gets exactly one more", async () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  el.dj(live("b", "a"));                         // changes while the first read is out
  el.dj(live("c", "b"));
  assert.equal(el.reads.length, 1, "a second read started while one was out");
  await el.answer([row("a", "t1")]);
  assert.equal(el.reads.length, 2, "the change during the read was lost");
  assert.equal(el._historyFor, "c");
  await el.answer([row("b", "t2"), row("a", "t1")]);
  el.dj(live("c", "b"));
  assert.equal(el.reads.length, 2);
  assert.equal(el.pending.length, 0);
});

test("a reopen while a read is out is answered by a fresh read, not a parallel one", async () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  el._historyOpen = false; el.open();           // close and reopen at once
  assert.equal(el.reads.length, 1);
  await el.answer([row("a", "t1")]);
  assert.equal(el.reads.length, 2);
  await el.answer([row("a", "t1")]);
  assert.equal(el.pending.length, 0);
});

test("a failed refresh keeps the rows shown and is not retried on every update", async () => {
  const el = onAir();
  const realNow = Date.now;
  let now = realNow();
  Date.now = () => now;
  try {
    el.dj(last("a"));
    el.open();
    await el.answer([row("a", "t1"), row("z", "t0")]);
    el.dj(live("b", "a"));
    assert.equal(el.reads.length, 2);
    await el.fail();
    assert.deepEqual(keysOf(el._renderHistory("b")), ["a", "z"],
                     "a failed refresh blanked the list");
    for (let i = 0; i < 5; i++) { now += 1000; el.dj(live("b", "a")); }
    assert.equal(el.reads.length, 2, "a failed read was retried on every update");
    now += 30000;
    el.dj(live("b", "a"));
    assert.equal(el.reads.length, 3, "a failed read was never retried");
    await el.answer([row("b", "t2"), row("a", "t1"), row("z", "t0")]);
    assert.equal(el._historyFor, "b");
  } finally { Date.now = realNow; }
});

test("off On Air nothing is read; back on On Air the list catches up", async () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  await el.answer([row("a", "t1")]);
  el._view = "settings";
  el.dj(live("b", "a"));
  el.dj(last("b"));
  assert.equal(el.reads.length, 1, "History was read while not on show");
  el._view = "onair";
  el.dj(last("b"));
  assert.equal(el.reads.length, 2);
  await el.answer([row("b", "t2"), row("a", "t1")]);
});

test("closed again, it stops following; reopened, it is read once", async () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  await el.answer([row("a", "t1")]);
  el._historyOpen = false; el._historyScrollTop = 0; el._render();
  el.dj(live("b", "a")); el.dj(live("c", "b"));
  assert.equal(el.reads.length, 1);
  el.open();
  assert.equal(el.reads.length, 2);
  await el.answer([row("c", "t3"), row("b", "t2"), row("a", "t1")]);
  el.dj(live("c", "b"));
  assert.equal(el.reads.length, 2);
});

test("a refresh replaces the list: one row per aired element", () => {
  const el = onAir();
  el._historyOpen = true;
  el._history = { at: Date.now(), data: { history: [
    row("b", "t2"), row("b", "t2"), row("a", "t1"),
    { type: "news_bulletin", at: "t0", text: "News" },
    { type: "news_bulletin", at: "t0", text: "News" },
    { type: "news_bulletin", at: "t-1", text: "News" },
  ] } };
  assert.deepEqual(keysOf(el._renderHistory(null)), ["b", "a", "news_bulletin|t0", "news_bulletin|t-1"]);
  assert.deepEqual(keysOf(el._renderHistory("b")), ["a", "news_bulletin|t0", "news_bulletin|t-1"],
                   "the featured break filter changed");
});

test("scrolled down, the reader stays on the same row when newer rows arrive", async () => {
  const el = onAir();
  el.dj(last("r0"));
  el.open();
  const rows = Array.from({ length: 12 }, (_, i) => row(`r${i}`, `t${100 - i}`));
  await el.answer(rows);
  // the card features r0, so the list is r1..r11; read from inside r4
  el.list().scrollTop = 3 * ROW_H + 20;
  el.dj(last("r0"));                             // a routine rebuild keeps the pixel place
  assert.equal(el.list().scrollTop, 3 * ROW_H + 20);
  const topRow = () => el.list().rows.find((r) => r.getBoundingClientRect().bottom > LIST_TOP);
  el.dj(live("n2", "r0"));                       // a newer break on air: r0 leaves the card
  // ...and returns to the list above the reader before any read answers
  assert.deepEqual(el.list().rows.slice(0, 2).map((r) => r.dataset.hkey), ["r0", "r1"]);
  assert.equal(topRow().dataset.hkey, "r4", "the featured break's return moved the reader");
  await el.answer([row("n2", "t102"), row("n1", "t101"), ...rows]);
  // list now: n1, r0, r1, ... (n2 featured): r4 moved down two rows
  const top = el.list().rows.find((r) => r.getBoundingClientRect().bottom > LIST_TOP);
  assert.equal(top.dataset.hkey, "r4", "the reader was moved to a different row");
  assert.equal(top.getBoundingClientRect().top - LIST_TOP, -20, "not the same place in that row");
  el.dj(live("n2", "r0"));                       // and it holds across later rebuilds
  assert.equal(el.list().scrollTop, 5 * ROW_H + 20);
});

test("at the top, the reader stays at the top and sees the newest", async () => {
  const el = onAir();
  el.dj(last("a"));
  el.open();
  await el.answer([row("a", "t1"), row("z", "t0")]);
  assert.equal(el.list().scrollTop, 0);
  el.dj(live("b", "a"));
  await el.answer([row("b", "t2"), row("a", "t1"), row("z", "t0")]);
  assert.equal(el.list().scrollTop, 0);
  assert.equal(el.list().rows[0].dataset.hkey, "a", "the newest history row is not first");
});

test("with nothing changed above, the row anchor IS the reader's pixel place", () => {
  const el = onAir();
  el._historyOpen = true;
  el._history = { at: Date.now(), data: { history: Array.from(
    { length: 8 }, (_, i) => row(`r${i}`, `t${i}`)) } };
  el._render();
  for (const y of [1, 37, 50, 99, 160]) {
    el.list().scrollTop = y;
    el._render();
    assert.equal(el.list().scrollTop, y, `a plain rebuild moved the reader from ${y}`);
  }
  assert.equal(el._historyAnchor, null, "an anchor outlived the render it was for");
});

test("a reader whose row has left the list keeps their own pixel place", () => {
  const el = onAir();
  el._historyOpen = true;
  el._history = { at: Date.now(), data: { history: [row("a", "t3"), row("b", "t2"), row("c", "t1"), row("d", "t0")] } };
  el._render();
  el.list().scrollTop = 60;                      // reading b
  el._history = { at: Date.now(), data: { history: [row("a", "t3"), row("c", "t1"), row("d", "t0")] } };
  el._render();
  assert.equal(el.list().scrollTop, 60);
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message}\n`);
    process.exitCode = 1;
  }
}
process.stdout.write(`\n${passed}/${tests.length} panel History refresh tests passed\n`);
