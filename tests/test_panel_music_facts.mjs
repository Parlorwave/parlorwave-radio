/* Music facts in the Booth, EXECUTED (Alpha 5, owner decision 2026-11-18).
 *
 * The integration's "Music facts" switch (settings.dj.nuggets, the qualified
 * Talk path) gets one row in the Booth's Break style card. Its real render
 * and its real toggle must:
 *
 *   * show the row, found by the registry key `music_facts` (never by a
 *     name), with the switch's state and a plain hint that says where the
 *     facts come from;
 *   * show no row at all for an integration without the switch (an older
 *     one), and leave the rest of the card as it was;
 *   * turn the switch on from off AND from unknown (an older service that
 *     does not report the setting), and off from on -- through the switch
 *     entity, never a settings write of the panel's own;
 *   * say nothing about a model, AI or a story.
 *
 *   node ha/tests/test_panel_music_facts.mjs      (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");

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

const FACTS = "switch.parlorwave_radio_music_facts";
const SPEECH = "switch.parlorwave_radio_speak_dj_breaks";
const CAL = "switch.parlorwave_radio_calendar";

function sw(entity_id, state, friendly_name) {
  return { entity_id, state, attributes: { friendly_name } };
}

/* A Booth as Home Assistant serves it. `facts` is the Music facts state, or
 * null for an integration that has no such switch. */
function booth(facts) {
  const calls = [];
  const states = {
    [SPEECH]: sw(SPEECH, "on", "ParlorWave Radio Speak DJ breaks"),
    [CAL]: sw(CAL, "on", "ParlorWave Radio Calendar"),
  };
  const map = { dj_speech: SPEECH, content_calendar: CAL };
  if (facts !== null) {
    states[FACTS] = sw(FACTS, facts, "ParlorWave Radio Music facts");
    map.music_facts = FACTS;
  }
  const el = new PanelClass();
  el._render = () => {};
  el._hass = { states, callWS: () => Promise.resolve({}),
               callService: (domain, service, data) => {
                 calls.push([domain, service, data]); return Promise.resolve(); } };
  el._view = "booth";
  el._entityMap = map;
  return { el, calls };
}

/* The one control row the Music facts switch renders, or "". */
function factsRow(html) {
  const at = html.indexOf(`data-toggle="${FACTS}"`);
  if (at < 0) return "";
  const start = html.lastIndexOf('<div class="control">', at);
  return html.slice(start, html.indexOf("</button>", at) + "</button>".length);
}

test("the row is in Break style, found by its registry key, named and explained", () => {
  const { el } = booth("off");
  assert.equal(el._musicFacts && el._musicFacts.entity_id, FACTS);
  const row = factsRow(el._renderBreakStyle());
  assert.ok(row, "no Music facts row in Break style");
  assert.match(row, /<div class="label">Music facts<\/div>/);
  assert.ok(row.includes("Music Assistant&#39;s own artist and album descriptions")
            || row.includes("Music Assistant's own artist and album descriptions"),
            "the hint does not say where the facts come from");
  assert.match(row, /aria-label="Music facts: Off"/);
  assert.match(row, />Off<\/button>/);
});

test("on shows On; the row follows the entity, not a cached value", () => {
  const { el } = booth("on");
  const row = factsRow(el._renderBreakStyle());
  assert.match(row, /class="pill on"/);
  assert.match(row, /aria-label="Music facts: On"/);
});

test("an integration without the switch renders no row, and the card as before", () => {
  const { el } = booth(null);
  const html = el._renderBreakStyle();
  assert.equal(el._musicFacts, null);
  assert.equal(factsRow(html), "");
  assert.ok(!html.includes("Music facts"));
  assert.ok(html.includes(`data-toggle="${SPEECH}"`), "the speech row went missing");
  assert.ok(html.includes(`data-toggle="${CAL}"`), "the calendar row went missing");
});

test("pressing it from off turns the switch on", async () => {
  const { el, calls } = booth("off");
  el._toggle(el._hass.states[FACTS]);
  await Promise.resolve();
  assert.deepEqual(calls, [["switch", "turn_on", { entity_id: FACTS }]]);
});

test("pressing it from unknown (an older service) turns it on, never off", async () => {
  const { el, calls } = booth("unknown");
  assert.match(factsRow(el._renderBreakStyle()), />Off<\/button>/);
  el._toggle(el._hass.states[FACTS]);
  await Promise.resolve();
  assert.deepEqual(calls, [["switch", "turn_on", { entity_id: FACTS }]]);
});

test("pressing it from on turns the switch off", async () => {
  const { el, calls } = booth("on");
  el._toggle(el._hass.states[FACTS]);
  await Promise.resolve();
  assert.deepEqual(calls, [["switch", "turn_off", { entity_id: FACTS }]]);
});

test("the words say nothing about a model, AI or stories", () => {
  const row = factsRow(booth("off").el._renderBreakStyle()).toLowerCase();
  for (const banned of ["model", " ai ", "ai-", "llm", "ollama", "stor", "generat"]) {
    assert.ok(!row.includes(banned), `the row says "${banned}"`);
  }
});

for (const [name, fn] of tests) {
  try { await fn(); passed += 1; }
  catch (e) { console.error(`FAIL ${name}\n  ${e && e.stack || e}`); process.exitCode = 1; }
}
console.log(`${passed}/${tests.length} Music facts checks passed`);
