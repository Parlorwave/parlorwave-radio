/* LISTEN AGAIN FOR A DJ BREAK, EXECUTED.
 *
 * The Air Check card and the History rows offer "Listen again" for a break
 * whose original recording the backend still keeps, and only then. A press
 * fetches that recording through Home Assistant and plays it in this
 * browser on the one local preview player. This file runs the real render
 * and the real handler and pins:
 *
 *   - the control appears from the backend's word (last_break_audio on the
 *     card, audio_available on a row), never for a bulletin row, never
 *     while the break is still on air, and never for a row without it;
 *   - a press makes ONE authenticated fetch to the integration's own view,
 *     by the break's public id, and plays what comes back locally;
 *   - nothing is written: no service call, no websocket command;
 *   - a second replay stops the first (one local player);
 *   - a recording that expired between the render and the press says so
 *     on that row, stops offering the button, and re-reads the list.
 *
 *   node ha/tests/test_panel_break_listen.mjs      (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");

class FakeEl {
  constructor() { this.dataset = {}; }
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

/* The browser's local audio, counted. */
const sounds = [];
globalThis.Audio = class {
  constructor(url) { this.url = url; this.paused = false; this.listeners = {}; sounds.push(this); }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  async play() { this.played = true; }
  pause() { this.paused = true; }
};
const made = [], released = [];
globalThis.URL.createObjectURL = (blob) => { const u = `blob:local/${made.length}`; made.push([u, blob]); return u; };
globalThis.URL.revokeObjectURL = (u) => { released.push(u); };

const A = "aaaaaaaaaaaaaaaa", B = "bbbbbbbbbbbbbbbb", C = "cccccccccccccccc";

function panel({ attrs = {}, rows = [], admin = false } = {}) {
  const el = new PanelClass();
  el._view = "onair";
  el._entityMap = { dj_status: "sensor.dj" };
  el._voiceLib = {};
  el.writes = [];
  el.fetches = [];
  el.historyReads = 0;
  el._hass = {
    user: { is_admin: admin },
    auth: { data: { access_token: "browser-session" } },
    states: { "sensor.dj": { state: "waiting", attributes: attrs } },
    callService: (...a) => { el.writes.push(["service", ...a]); return Promise.resolve(); },
    callWS: (...a) => { el.writes.push(["ws", ...a]); return Promise.resolve({}); },
  };
  el._history = { at: Date.now(), data: { history: rows } };
  el._historyOpen = true;
  el.renders = 0;
  el._render = () => { el.renders++; };
  el._fetchHistory = () => { el.historyReads++; };
  el.answer = { status: 200, body: new Blob(["the original recording"], { type: "audio/mpeg" }) };
  globalThis.fetch = async (url, init) => {
    el.fetches.push([url, init]);
    const a = el.answer;
    return {
      ok: a.status >= 200 && a.status < 300, status: a.status,
      blob: async () => a.body,
      json: async () => a.json || {},
    };
  };
  return el;
}

const said = { on_air_break: false, last_break_id: A, last_spoken: "That was a song. Here is another." };
const row = (id, extra = {}) => ({ id, at: "2026-10-06T09:10:00", type: "dj_break", text: "aired words", ...extra });
const has = (html, id) => html.includes(`data-break-listen="${id}"`);

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

test("the card offers it when the backend says the recording is kept", () => {
  const el = panel({ attrs: { ...said, last_break_audio: true } });
  el._historyOpen = false;
  const html = el._renderLastBreak();
  assert.ok(has(html, A));
  assert.match(html, />Listen again<\/button>/);
});

test("the card offers nothing when it is not kept, or there is nothing said", () => {
  let el = panel({ attrs: { ...said, last_break_audio: false } });
  el._historyOpen = false;
  assert.ok(!el._renderLastBreak().includes("data-break-listen"));
  el = panel({ attrs: { ...said } });
  el._historyOpen = false;
  assert.ok(!el._renderLastBreak().includes("data-break-listen"));
  el = panel({ attrs: { on_air_break: false, last_break_id: A, last_break_audio: true } });
  el._historyOpen = false;
  assert.ok(!el._renderLastBreak().includes("data-break-listen"), "no words, no replay");
});

test("a break that is on air right now is not offered for replay", () => {
  const el = panel({ attrs: { on_air_break: true, on_air_break_id: B, on_air_spoken: "Speaking.",
                              last_break_id: A, last_break_audio: true, last_spoken: "Earlier." } });
  el._historyOpen = false;
  assert.ok(!el._renderLastBreak().includes("data-break-listen"));
});

test("history rows: only DJ rows the backend marks, never a bulletin", () => {
  const el = panel({ rows: [
    row(A, { audio_available: true }),
    row(B, { audio_available: false }),
    row(C),
    { id: "dddddddddddddddd", at: "2026-10-06T09:00:00", type: "news_bulletin",
      text: "Evening headlines", audio_available: true },
    row("eeeeeeeeeeeeeeee", { type: "announcement", audio_available: true }),
  ] });
  const html = el._renderHistory(null);
  assert.ok(has(html, A));
  assert.ok(!has(html, B) && !has(html, C));
  assert.ok(!has(html, "dddddddddddddddd"), "bulletins keep their own Listen again in the Newsroom");
  assert.ok(has(html, "eeeeeeeeeeeeeeee"), "an announcement break is a break");
  assert.equal((html.match(/data-break-listen=/g) || []).length, 2);
  assert.ok(!html.includes("no longer available"), "no column of apologies");
});

test("a press makes one authenticated fetch to our own view and plays locally", async () => {
  sounds.length = 0; made.length = 0;
  const el = panel({ rows: [row(A, { audio_available: true })] });
  await el._listenBreak(A);
  assert.equal(el.fetches.length, 1);
  const [url, init] = el.fetches[0];
  assert.equal(url, `/api/parlorwave_radio/break_audio?id=${A}`);
  assert.deepEqual(init.headers, { authorization: "Bearer browser-session" });
  assert.equal(sounds.length, 1);
  assert.ok(sounds[0].played);
  assert.equal(sounds[0].url, made[0][0], "the sound is the blob that came back");
  assert.equal(el._previewAudio, sounds[0], "on the one local preview player");
  assert.deepEqual(el.writes, [], "nothing written, nothing sent to the house");
  assert.equal(el._breakListen.busy, null);
  assert.ok(has(el._renderHistory(null), A), "still offered afterwards");
});

test("while it loads the button says so and cannot be pressed twice", async () => {
  const el = panel({ rows: [row(A, { audio_available: true })] });
  let release;
  globalThis.fetch = (url, init) => { el.fetches.push([url, init]); return new Promise((r) => { release = r; }); };
  const first = el._listenBreak(A);
  await new Promise((r) => setTimeout(r, 0));
  const html = el._renderHistory(null);
  assert.match(html, /data-break-listen="aaaaaaaaaaaaaaaa"\s+disabled>Loading…/);
  await el._listenBreak(A);
  assert.equal(el.fetches.length, 1, "the second press is ignored");
  release({ ok: true, status: 200, blob: async () => new Blob(["x"]) });
  await first;
});

test("a second replay stops the first: one local player", async () => {
  sounds.length = 0; released.length = 0;
  const el = panel({ rows: [row(A, { audio_available: true }), row(B, { audio_available: true })] });
  await el._listenBreak(A);
  await el._listenBreak(B);
  assert.equal(sounds.length, 2);
  assert.ok(sounds[0].paused, "the first was stopped");
  assert.ok(released.includes(sounds[0].url), "and its object URL released");
  assert.equal(el._previewAudio, sounds[1]);
});

test("expired between the render and the press: said on the row, not offered again", async () => {
  sounds.length = 0;
  const el = panel({ rows: [row(A, { audio_available: true })] });
  el.answer = { status: 410, json: { ok: false, code: "expired",
    message: "That recording is no longer available. Break recordings are kept for about a day." } };
  await el._listenBreak(A);
  assert.equal(sounds.length, 0, "nothing played");
  const html = el._renderHistory(null);
  assert.ok(!has(html, A));
  assert.match(html, /class="hist-gone" role="status">That recording is no longer available\./);
  assert.equal(el.historyReads, 1, "the list is read again");
  assert.deepEqual(el.writes, []);
});

test("the same on the card", async () => {
  const el = panel({ attrs: { ...said, last_break_audio: true } });
  el._historyOpen = false;
  el.answer = { status: 410, json: { message: "That recording is no longer available." } };
  await el._listenBreak(A);
  const html = el._renderLastBreak();
  assert.ok(!has(html, A));
  assert.ok(html.includes("That recording is no longer available."));
  assert.equal(el.historyReads, 0, "a closed list is not read");
});

test("a refusal with no words still says something plain", async () => {
  const el = panel({ rows: [row(A, { audio_available: true })] });
  el.answer = { status: 404, json: {} };
  await el._listenBreak(A);
  assert.ok(el._renderHistory(null).includes("That recording is no longer available."));
});

test("a sign-in that lapsed is refreshed once and tried again", async () => {
  const el = panel({ rows: [row(A, { audio_available: true })] });
  let refreshed = 0;
  el._hass.auth.refreshAccessToken = async () => { refreshed++; };
  const statuses = [401, 200];
  globalThis.fetch = async (url, init) => {
    el.fetches.push([url, init]);
    const s = statuses.shift();
    return { ok: s === 200, status: s, blob: async () => new Blob(["x"]), json: async () => ({}) };
  };
  await el._listenBreak(A);
  assert.equal(el.fetches.length, 2);
  assert.equal(refreshed, 1);
  assert.ok(!el._breakListen.gone[A]);
});

test("no id, no fetch", async () => {
  const el = panel();
  await el._listenBreak("");
  await el._listenBreak(null);
  assert.equal(el.fetches.length, 0);
});

test("while it plays here the same button stops it, locally", async () => {
  sounds.length = 0; released.length = 0;
  const el = panel({ rows: [row(A, { audio_available: true }), row(B, { audio_available: true })] });
  await el._listenBreak(A);
  let html = el._renderHistory(null);
  assert.match(html, /data-break-listen="aaaaaaaaaaaaaaaa"\s+aria-pressed="true"[^>]*>Stop<\/button>/);
  assert.ok(html.includes("Playing here only"));
  assert.match(html, /data-break-listen="bbbbbbbbbbbbbbbb"\s+>Listen again/, "the other row is unchanged");
  await el._listenBreak(A);                       // the press on Stop
  assert.equal(el.fetches.length, 1, "stopping asks the backend nothing");
  assert.ok(sounds[0].paused);
  assert.ok(released.includes(sounds[0].url));
  assert.equal(el._breakListen.playing, null);
  assert.equal(el._previewAudio, null);
  html = el._renderHistory(null);
  assert.match(html, /data-break-listen="aaaaaaaaaaaaaaaa"\s+>Listen again/);
  assert.deepEqual(el.writes, []);
});

test("it stops saying Stop when the recording ends by itself", async () => {
  sounds.length = 0;
  const el = panel({ rows: [row(A, { audio_available: true })] });
  await el._listenBreak(A);
  assert.equal(el._breakListen.playing, A);
  const before = el.renders;
  sounds[0].listeners.ended();
  assert.equal(el._breakListen.playing, null);
  assert.ok(el.renders > before, "and the row is drawn again");
  assert.match(el._renderHistory(null), />Listen again<\/button>/);
});

test("another break, or any other local preview, takes the Stop with it", async () => {
  sounds.length = 0;
  const el = panel({ rows: [row(A, { audio_available: true }), row(B, { audio_available: true })] });
  await el._listenBreak(A);
  await el._listenBreak(B);
  assert.equal(el._breakListen.playing, B);
  let html = el._renderHistory(null);
  assert.match(html, /data-break-listen="aaaaaaaaaaaaaaaa"\s+>Listen again/);
  assert.match(html, /data-break-listen="bbbbbbbbbbbbbbbb"\s+aria-pressed="true"/);
  await el._playPreview(new Audio("blob:local/voice"), "blob:local/voice");   // e.g. a voice preview
  assert.equal(el._breakListen.playing, null);
  assert.ok(!el._renderHistory(null).includes("aria-pressed"));
});

test("a recording that will not play is not left saying Stop", async () => {
  const el = panel({ rows: [row(A, { audio_available: true })] });
  const RealAudio = globalThis.Audio;
  globalThis.Audio = class extends RealAudio { async play() { throw new Error("The recording could not be played."); } };
  try { await el._listenBreak(A); } finally { globalThis.Audio = RealAudio; }
  assert.equal(el._breakListen.playing, null);
  assert.equal(el._previewAudio, null);
  assert.ok(el._renderHistory(null).includes("The recording could not be played."));
});

test("History says the day once a row is not from today", () => {
  const el = panel();
  const now = new Date(2026, 9, 6, 10, 0, 0);
  assert.equal(el._historyWhen("2026-10-06T09:10:00", now), "9:10 AM");
  assert.equal(el._historyWhen("2026-10-06T00:05:00", now), "12:05 AM");
  assert.equal(el._historyWhen("2026-10-05T21:42:00", now), "Yesterday 9:42 PM");
  assert.match(el._historyWhen("2026-10-03T21:42:00", now), /3.*9:42 PM$/);
  assert.equal(el._historyWhen("2026-10-07T00:01:00", now), "12:01 AM", "never a day for a later stamp");
  assert.equal(el._historyWhen("not a time", now), el._localTime("not a time"));
  const html = panel({ rows: [row(A, { at: "2001-01-01T21:42:00" })] })._renderHistory(null);
  assert.match(html, /1.*9:42 PM · /, "the row carries it");
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message}\n`);
    process.exitCode = 1;
  }
}
process.stdout.write(`\n${passed}/${tests.length} panel break Listen again tests passed\n`);
