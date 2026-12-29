/* Seasons and holidays in the Booth, EXECUTED (Alpha 6 Seasonal Awareness V1).
 *
 * One row in Break style for the integration's `content_seasonal` switch
 * (settings.dj.content.seasonal, on by default): found by its registry key,
 * absent for an integration without the switch, rendered once, hinting what
 * it does in a few plain words. The harness is test_panel_music_facts.mjs's.
 *
 *   node ha/tests/test_panel_seasonal.mjs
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

const SZ = "switch.parlorwave_radio_seasons_and_holidays_in_breaks";
const CAL = "switch.parlorwave_radio_calendar";
const sw = (entity_id, state, friendly_name) => ({ entity_id, state, attributes: { friendly_name } });

function booth(withSwitch) {
  const states = { [CAL]: sw(CAL, "on", "ParlorWave Radio Calendar in breaks") };
  const map = { content_calendar: CAL };
  if (withSwitch) {
    states[SZ] = sw(SZ, "on", "ParlorWave Radio Seasons and holidays in breaks");
    map.content_seasonal = SZ;
  }
  const el = new PanelClass();
  el._render = () => {};
  el._hass = { states, callWS: () => Promise.resolve({}), callService: () => Promise.resolve() };
  el._view = "booth";
  el._entityMap = map;
  return el;
}

test("one row, by registry key, with a short plain hint", () => {
  const html = booth(true)._renderBreakStyle();
  assert.equal(html.split(`data-toggle="${SZ}"`).length - 1, 1);
  assert.ok(html.includes("Seasons and holidays in breaks"));
  assert.ok(html.includes("The DJ may mention holidays and the time of year"));
});

test("an older integration without the switch shows no row and the card is unchanged", () => {
  const html = booth(false)._renderBreakStyle();
  assert.ok(!html.includes("holidays"));
  assert.ok(html.includes(`data-toggle="${CAL}"`));
});

for (const [name, fn] of tests) { await fn(); passed += 1; console.log("ok -", name); }
console.log(`${passed}/${tests.length} panel seasonal tests passed`);
