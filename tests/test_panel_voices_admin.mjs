/* The Booth's Voices for somebody who is not a Home Assistant
 * administrator, EXECUTED (TASK-A5-01B, A5-01-F4).
 *
 * Every voice change behind these controls is an administrator's: the
 * websocket commands (voice_scope, voice_announcement_default, voice_shifts,
 * voice_collection_rename/archive/assign/delete), the voice_* services
 * (rename, note, tuning, upload, delete) and the recording upload view all
 * refuse anybody else. The real renders must then offer a non-administrator
 * none of them -- while every listener still previews any voice, plays a
 * saved recording and chooses the DJ's voice -- and must render exactly as
 * before for an administrator.
 *
 *   node ha/tests/test_panel_voices_admin.mjs      (or scripts/test_panel.sh)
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

const CONSENT = { text: "I have permission to create and use this voice in Parlorwave.",
                  version: "voice-permission-v1" };

/* An installation with every kind of voice and an engine that takes new
 * ones, so an administrator is offered every control there is. */
function library() {
  return {
    ok: true,
    home_assistant: [{ voice_id: "ha_piper_amy", name: "Amy", available: true, scope: "both" }],
    kokoro: [{ voice_id: "kokoro_bm_george", name: "George", builtin_name: "George",
               available: true, scope: "dj", speed: 1, pause: 1, note: "steady" }],
    customs: [
      { voice_id: "custom_1", name: "Evening Reader", has_sample: true, scope: "announcement",
        note: "calm reader",
        authorization: { status: "granted", granted_at: "2026-09-29T18:00:00Z", source: "recording" } },
      { voice_id: "custom_2", name: "Studio Ray", has_sample: true, scope: "dj",
        authorization: { status: "granted", granted_at: "2026-10-01T18:00:00Z", source: "recording" } },
    ],
    selected: { voice_id: "custom_2" },
    announcement_default: { voice_id: "custom_1" },
    cloning: { configured: true, available: true, reason: "", consent: CONSENT,
               processing: "Custom voices are processed by your configured voice engine." },
    preview: { max_chars: 200, default_text: "This is how I sound." },
  };
}

const SHIFTS = {
  shifts: { enabled: true, clock_known: true, override: false, pending: false,
            current_shift: "morning", next_shift: "afternoon",
            starts: { morning: "06:00", afternoon: "12:00", night: "18:00" },
            assignments: { morning: { voice_id: "custom_2", name: "Studio Ray" } } },
  lineup: [{ voice_id: "custom_2", name: "Studio Ray" }],
};

function booth(user) {
  const el = new PanelClass();
  el._hass = { states: {}, user, callWS: () => Promise.resolve({}),
               callService: () => Promise.resolve() };
  el._view = "booth";
  el._voicesOpen = true;
  el._voiceLib = library();
  el._vc = { open: true, error: null, busy: null, archived: true,
             data: { problems: [], max_entries: 20,
                     slots: [{ slot: "custom_1", label: "Custom 1", name: "Evening Reader" },
                             { slot: "custom_2", label: "Custom 2", name: "Studio Ray" }],
                     entries: [
                       { id: "e1", name: "Mom take 2", archived: false, permission: true,
                         in_slots: [{ slot: "custom_1", label: "Custom 1", name: "Evening Reader" }] },
                       { id: "e2", name: "Spare", archived: false, permission: true, in_slots: [] },
                       { id: "e3", name: "Old take", archived: true, permission: true, in_slots: [] }] } };
  return el;
}

const LISTENER = { id: "u2", name: "Kid", is_admin: false };
const ADMIN = { id: "u1", name: "Owner", is_admin: true };

/* Every control that changes a voice, by the attribute its wiring finds. */
const MUTATIONS = ["data-vrename-edit", "data-vnote-edit", "data-vnote-clear", "data-vtune=",
                   "data-vscope=", "data-vreplace", "data-vdelete=", 'id="voice-create"',
                   "data-vc-rename-edit", "data-vc-assign", "data-vc-archive", "data-vc-restore",
                   "data-vc-del=", 'id="vc-import-open"'];

test("a non-administrator is offered no control that changes a voice", () => {
  const html = booth(LISTENER)._renderVoiceLibrary();
  for (const hook of MUTATIONS) assert.ok(!html.includes(hook), `offered ${hook}`);
  assert.ok(!html.includes("<details class=\"vscope\""), "the Used for chooser is offered");
});

test("a non-administrator still previews, plays and chooses the DJ's voice", () => {
  const html = booth(LISTENER)._renderVoiceLibrary();
  for (const id of ["ha_piper_amy", "kokoro_bm_george", "custom_1", "custom_2"]) {
    assert.match(html, new RegExp(`data-preview="${id}"\\s*\\n?\\s*(?!disabled)`), `${id} has no Preview`);
  }
  assert.ok(!/data-preview="[^"]+"\s+disabled/.test(html), "a Preview is disabled");
  assert.ok(html.includes('id="voice-preview-text"'), "the preview line is gone");
  for (const id of ["ha_piper_amy", "kokoro_bm_george", "custom_2"]) {
    assert.match(html, new RegExp(`data-vpick="${id}" [^>]*aria-label`), `${id} cannot be chosen`);
  }
  assert.ok(!/data-vpick="[^"]+"[^>]*disabled/.test(html), "choosing a voice is disabled");
  for (const id of ["e1", "e2", "e3"]) assert.ok(html.includes(`data-vc-play="${id}"`), `${id} cannot be played`);
  assert.ok(html.includes('id="vc-toggle"'), "Saved recordings cannot be shown or hidden");
});

test("what a voice is for, its note and its name are said, not offered", () => {
  const html = booth(LISTENER)._renderVoiceLibrary();
  assert.ok(html.includes('<div class="vdesc">Used for: <b>Announcements</b></div>'), html);
  assert.ok(html.includes("<span>calm reader</span>"), "the note is no longer shown");
  assert.ok(html.includes("Evening Reader"));
});

test("the announcement default is shown and cannot be changed", () => {
  const html = booth(LISTENER)._renderVoiceLibrary();
  assert.match(html, /<select id="announce-voice" aria-label="Read announcements in"\s+disabled>/);
});

test("Add voice keeps its place, disabled, and the library says who can change voices", () => {
  const html = booth(LISTENER)._renderVoiceLibrary();
  assert.match(html, /<button class="ghost" disabled aria-disabled="true"\s+title="Only a Home Assistant administrator can add a voice">＋ Add voice<\/button>/);
  assert.ok(html.includes("Only a Home Assistant administrator can change voices."));
});

test("the DJ shifts are shown and cannot be changed", () => {
  const html = booth(LISTENER)._renderShifts(SHIFTS);
  assert.match(html, /data-shifts-toggle\s+aria-label="Automatic DJ shifts: On" disabled>/);
  const selects = html.match(/<select data-shift="[a-z]+"[^>]*>/g) || [];
  assert.equal(selects.length, 3);
  for (const s of selects) assert.ok(s.includes("disabled"), s);
  assert.ok(html.includes("Only a Home Assistant administrator can change the DJ shifts."));
});

test("an administrator is offered everything, exactly as before", () => {
  const el = booth(ADMIN);
  const html = el._renderVoiceLibrary();
  for (const hook of MUTATIONS) assert.ok(html.includes(hook), `not offered ${hook}`);
  assert.ok(html.includes('<details class="vscope"'));
  assert.match(html, /<select id="announce-voice" aria-label="Read announcements in"\s+>/);
  assert.ok(!html.includes("Only a Home Assistant administrator"));
  const shifts = el._renderShifts(SHIFTS);
  assert.match(shifts, /data-shifts-toggle\s+aria-label="Automatic DJ shifts: On" >/);
  assert.ok(!(shifts.match(/<select data-shift="[a-z]+"[^>]*>/g) || []).some((s) => s.includes("disabled")));
});

for (const [name, fn] of tests) {
  try { await fn(); passed += 1; }
  catch (e) { console.error(`FAIL ${name}\n  ${e && e.stack || e}`); process.exitCode = 1; }
}
console.log(`${passed}/${tests.length} non-administrator Voices checks passed`);
