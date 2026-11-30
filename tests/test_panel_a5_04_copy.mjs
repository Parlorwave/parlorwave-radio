/* TASK-A5-04 panel corrections (F-05-01 .. F-05-05), EXECUTED where a render
 * can be called on its own, read from the source where it is one literal.
 *
 *   node ha/tests/test_panel_a5_04_copy.mjs      (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");
const SRC = readFileSync(PANEL, "utf8");

class FakeEl {
  constructor() {
    this.dataset = {};
    this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } };
    this.classList = { add() {}, remove() {}, contains() { return false; } };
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
await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const panel = () => {
  const el = new PanelClass();
  el._hass = { states: {}, user: { is_admin: true }, callWS: () => Promise.resolve({}) };
  return el;
};

test("F-05-01: an empty queue's hint is two doors, to Station and to the Request Line box", () => {
  const el = panel();
  const t = { empty: true, name: "Hall speaker",
              blocked: { "tr-play": "Nothing is queued on Hall speaker. Start a station, or ask the Request Line for music." } };
  const html = el._transportWhy(t);
  assert.match(html, /Nothing is queued on Hall speaker\./);
  assert.match(html, /data-goto="station"[^>]*>Start a station<\/button>/);
  assert.match(html, /data-goto="station" data-goto-focus="rl-text"[\s\S]*?>Request Line<\/button>/);
  assert.match(SRC, /<input id="rl-text" data-focus="rl-text" /, "the door has no landing spot");
  // any other reason stays a plain, escaped sentence
  assert.equal(el._transportWhy({ empty: false, blocked: { "tr-play": "Den <is> off." } }), "Den &lt;is&gt; off.");
});

test("F-05-01: only an empty Request Line box with no kept draft lets a render through", () => {
  const el = panel();
  el._reqLine = { text: "" };
  assert.equal(el._emptyRequestBox({ id: "rl-text", value: "" }), true);
  assert.equal(el._emptyRequestBox({ id: "rl-text", value: "play" }), false);
  el._reqLine = { text: "play" };
  assert.equal(el._emptyRequestBox({ id: "rl-text", value: "" }), false);
  el._reqLine = { text: "" };
  assert.equal(el._emptyRequestBox({ id: "svc-wr-url", value: "" }), false);
  assert.equal(el._emptyRequestBox(null), false);
});

test("F-05-02: End station says it is not Pause, and where silence is", () => {
  const el = panel();
  const html = el._renderEndStationAsk({ handover: {} }, "Den", false);
  assert.match(html, /what is already\s+queued keeps playing\. To silence the\s+room, press Pause on On Air\./);
  const auto = el._renderEndStationAsk({ handover: { restore_autoplay: true } }, "Den", false);
  assert.match(auto, /Autoplay comes back on for Den\. To silence the\s+room, press Pause on On Air\./);
});

test("F-05-03: a cut-off or unproven bulletin is never called Skipped", () => {
  const el = panel();
  el._histClock = () => "WHEN";
  const row = (r) => el._renderHistRow({ token: "t", source_name: "News", ...r });
  assert.match(row({ result: "interrupted", aired_at: "x" }), /Interrupted · started WHEN/);
  assert.match(row({ result: "unverified", aired_at: "x" }), /Unverified · started WHEN/);
  assert.match(row({ result: "skipped", scheduled_for: "x" }), /Skipped · due WHEN/);
  assert.match(row({ result: "failed", scheduled_for: "x" }), /Did not run · due WHEN/);
  assert.match(row({ result: "aired", aired_at: "x" }), /Aired WHEN/);
  for (const r of ["interrupted", "unverified"]) assert.ok(!row({ result: r, aired_at: "x" }).includes("Skipped"), r);
});

test("F-05-03: the Personality and Music facts copy say what a writing model changes", () => {
  const mic = SRC.slice(SRC.indexOf("  _renderMicCard() {"), SRC.indexOf("  _personaShown("));
  assert.match(mic, /Shapes the breaks a writing model writes/);
  assert.match(mic, /without one, the built-in writer hosts the same\s+way whichever personality is on/);
  assert.match(mic, /this\._go\("settings"\)/);
  const style = SRC.slice(SRC.indexOf("  _renderBreakStyle() {"), SRC.indexOf("  _renderBreakStyle() {") + 1600);
  assert.match(style, /The built-in writer reads them, so they sound much the same whichever personality is on/);
});

test("F-05-03 / F-02-02: an empty Dial says how to listen without one", () => {
  assert.match(SRC, /No Dial Stations yet\. You don't need one to\s+listen: start music in Music Assistant on any speaker ParlorWave may DJ on\s+\(speaker groups included\) and the DJ hosts it\./);
  assert.match(SRC, /A Dial Station is ParlorWave\s+choosing the music, on one individual speaker/);
});

test("F-05-05: the speaker list says groups are followed and stations need one speaker", () => {
  assert.match(SRC, /It follows what plays on any of these \(speaker groups included\) when\s+you start music in Music Assistant, and talks between the songs\. A ParlorWave\s+station plays on one individual speaker, not a group\./);
});

test("F-05-04: at 390px the Request Line's confirmation stays inside the log", () => {
  const at = SRC.indexOf("/* --- 390px: one hand, no horizontal scroll");
  const media = SRC.slice(at, SRC.indexOf("}\n", SRC.indexOf(".rl-log .air-confirm .row", at)) + 2);
  assert.match(media, /@media \(max-width: 560px\)/);
  assert.match(media, /\.rl-log \.air-confirm \{ box-sizing:border-box; max-width:100%; padding:10px; \}/);
  assert.match(media, /\.rl-log \.air-confirm \.row \{ flex-wrap:wrap; \}/);
});

for (const [name, fn] of tests) {
  try { await fn(); passed += 1; }
  catch (e) { console.error(`FAIL ${name}\n  ${e && e.stack || e}`); process.exitCode = 1; }
}
console.log(`${passed}/${tests.length} A5-04 panel checks passed`);
