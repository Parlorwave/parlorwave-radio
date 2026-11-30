/* ENDLESS MIX ON AIR, EXECUTED.
 *
 * On a Music Assistant dynamic queue (an Endless Mix) the service makes and
 * sends nothing and its DJ status says `queue_incompatible`. This file pins
 * what On Air does with that:
 *
 *   - one line, in the Owner's words, with the way back (album, playlist or
 *     ParlorWave station), and only while the status says so;
 *   - it goes when the status does (hosting resumed), and no other status
 *     ever draws it;
 *   - the music is still "Playing" (the state line is not turned into an
 *     alarm) and no "Next break" is promised;
 *   - the Announcements card names a waiting or expired occurrence's reason;
 *   - presenting it writes nothing.
 *
 *   node ha/tests/test_panel_queue_compat.mjs      (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");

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
    this._byId = {};
  }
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

const SONG = { kind: "music", title: "Slow Ferry", artist: "Marlow Kites",
               state: "playing", elapsed: 30, elapsed_at: Date.now() / 1000, duration: 240 };

function station(status, attrs = {}) {
  const el = new PanelClass();
  el._render = () => {};
  el.writes = [];
  el._entityMap = { dj_enabled: "switch.dj", dj_status: "sensor.dj",
                    now_playing: "sensor.now", output: "select.out" };
  el._hass = {
    states: {
      "switch.dj": { state: "on", attributes: {} },
      "sensor.dj": { state: status, attributes: { enabled: true, ...attrs } },
      "sensor.now": { state: "playing", attributes: SONG },
      "select.out": { state: "Den", attributes: { output_entity_id: "media_player.den" } },
      "media_player.den": {
        entity_id: "media_player.den", state: "playing",
        attributes: { friendly_name: "Den", supported_features: 16433,
                      media_title: "Slow Ferry", media_artist: "Marlow Kites" },
      },
    },
    callService: (...a) => { el.writes.push(["service", ...a]); return Promise.resolve(); },
    callWS: (...a) => { el.writes.push(["ws", ...a]); return Promise.resolve({}); },
  };
  return el;
}

const OWNER = "DJ &amp; News unavailable for this mix.";

test("on a mix, one line says why in the Owner's words, with the way back", () => {
  const html = station("queue_incompatible")._renderCompatNotice();
  assert.ok(html.includes(OWNER), html);
  const text = html.replace(/\s+/g, " ");
  assert.ok(text.includes("Music Assistant doesn't support ParlorWave announcements in this playback mode."));
  assert.ok(text.includes("Your music will continue uninterrupted."));
  assert.ok(text.includes("Start an album, a playlist or a ParlorWave station"));
  assert.equal((html.match(/compat-note/g) || []).length, 1, "one line, not a flood");
});

test("it is drawn on On Air, once, and the music is still Playing", () => {
  const el = station("queue_incompatible");
  const html = el._renderOnAir();
  assert.equal((html.match(/DJ &amp; News unavailable for this mix/g) || []).length, 1);
  assert.equal(el._broadcastState().label, "Playing");
  assert.ok(!html.includes("Next break"), "no break is promised");
});

test("no other status draws it: hosting resumed means it is gone", () => {
  for (const s of ["waiting", "warming", "preparing", "ready", "up_next", "on_air",
                   "speech_off", "idle", "off", "unavailable"]) {
    const el = station(s);
    assert.equal(el._renderCompatNotice(), "", s);
    assert.ok(!el._renderOnAir().includes("unavailable for this mix"), s);
  }
});

test("announcements name the reason they wait or expired", () => {
  const el = station("queue_incompatible");
  assert.equal(el._announceStatus({ state: "scheduled", waiting_reason: "queue_incompatible" }),
               "Waiting — this mix can't carry announcements");
  assert.equal(el._announceStatus({ state: "expired", expire_reason: "queue_incompatible" }),
               "Expired unaired — the mix couldn't carry it");
  assert.equal(el._announceStatus({ state: "scheduled" }), "Scheduled");
  assert.equal(el._announceStatus({ state: "expired", expire_reason: "late_window_passed" }),
               "Expired unaired");
});

test("presenting it writes nothing", () => {
  const el = station("queue_incompatible");
  el._renderOnAir();
  el._renderCompatNotice();
  assert.deepEqual(el.writes, []);
});

for (const [name, fn] of tests) {
  try { fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message}\n`);
    process.exitCode = 1;
  }
}
process.stdout.write(`\n${passed}/${tests.length} panel queue-compat tests passed\n`);
