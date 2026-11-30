/* Radio Experience V1 (2026-11-25), EXECUTED: where the radio is, what is
 * really playing, and starting music from silence.
 *
 * Three defects found in acceptance, each pinned by what the panel
 * shows and what it sends:
 *
 *   1. WHERE. The selector named one speaker as "Active DJ speaker" while
 *      the station, its DJ and its News played on another. Now
 *      the screen names the speaker the station plays on and, apart, the
 *      next station speaker; it warns when they differ; the transport,
 *      volume and title describe the station's speaker; a speaker choice
 *      says SAVED and "the station stays on X", never SWITCHED.
 *   2. WHAT. A title, artwork and a moving clock stayed on screen after the
 *      output changed or the queue was lost, and Play answered "The queue
 *      is empty." Now only what is really playing on the speaker shown is
 *      drawn, a press that cannot succeed is disabled with its reason, and
 *      Music Assistant's refusals are said in plain words.
 *   3. START. "play Marlow Bay" with nothing playing could not start music.
 *      Now "start / play some X" is a station question, and the next
 *      station speaker -- idle, interrupting nothing -- is offered by name.
 *
 * The fixtures are invented installations shaped like the house (a single
 * Cast speaker and a Cast group); no real identifier appears.
 *
 *   node ha/tests/test_panel_radio_experience.mjs   (or scripts/test_panel.sh)
 */

import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = join(HERE, "..", "custom_components", "parlorwave_radio",
                   "panel", "parlorwave-radio-panel.js");

class FakeEl {
  constructor() { this.innerHTML = ""; this.style = {}; }
  addEventListener() {}
  removeEventListener() {}
  getElementById() { return null; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
}
globalThis.HTMLElement = class {
  constructor() { this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } }; }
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
let NOW = 1_800_000_000_000;
const realNow = Date.now;
Date.now = () => NOW;
const settle = () => new Promise((r) => setImmediate(r));

const mod = await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");
const { rlIntent } = mod.PW_REQUEST_LINE;

let passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

// --- an invented installation shaped like the house ---------------------------
const SINGLE = "c0ffee00-single-speaker";       // a single Cast speaker
const GROUP = "f00dface-speaker-group";         // a Cast group
const SINGLE_E = "media_player.hall_speaker";
const GROUP_E = "media_player.lounge_group";
const NAMES = { [SINGLE]: "Hall speaker", [GROUP]: "Lounge group" };
const ENT = { [SINGLE]: SINGLE_E, [GROUP]: GROUP_E };
const FEATURES = 1 | 16 | 32 | 16384 | 4 | 8;    // pause, prev, next, play, volume, mute

function player(eid, name, state, media = {}) {
  return { entity_id: eid, state,
           attributes: Object.assign({ friendly_name: name, supported_features: FEATURES,
                                       volume_level: 0.4 }, media) };
}
const EVEN = { media_title: "Harbour Lights", media_artist: "Marlow Bay",
               media_album_name: "Tidewater", entity_picture: "/art/harbour.jpg",
               media_content_id: "fixture://harbour-lights" };

/* One world: where a station plays (null: none), the next station speaker,
 * each speaker's state, and the Booth card. `sensor: false` is an older
 * integration that publishes neither fact. */
function world({ station = SINGLE, next = GROUP, known = true, reason = "active_session",
                 single = "playing", group = "idle", singleMedia = EVEN, groupMedia = {},
                 card = { state: "playing", queue_id: SINGLE, queue_item_id: "qi1", kind: "music",
                          title: "Harbour Lights", artist: "Marlow Bay", duration: 200,
                          elapsed: 50, elapsed_at: NOW / 1000 },
                 sensor = true } = {}) {
  const st = {};
  st[SINGLE_E] = player(SINGLE_E, NAMES[SINGLE], single, single === "idle" && !singleMedia ? {} : singleMedia);
  st[GROUP_E] = player(GROUP_E, NAMES[GROUP], group, groupMedia);
  const differs = !!(station && next && station !== next);
  st["select.pw_next_station_speaker"] = {
    entity_id: "select.pw_next_station_speaker", state: next ? NAMES[next] : "unknown",
    attributes: Object.assign({ options: [NAMES[SINGLE], NAMES[GROUP]],
                                player_id: next, output_entity_id: next ? ENT[next] : null },
      sensor ? { station_player_id: station, station_speaker: station ? NAMES[station] : null,
                 station_entity_id: station ? ENT[station] : null, station_reason: reason,
                 station_known: known, differs } : {}) };
  if (sensor) {
    st["sensor.pw_station_playing_on"] = {
      entity_id: "sensor.pw_station_playing_on",
      state: !known ? "unknown" : station ? NAMES[station] : "none",
      attributes: { player_id: known ? station : null, output_entity_id: station ? ENT[station] : null,
                    reason, known, speaker_state: station ? (station === SINGLE ? single : group) : null,
                    next_station_speaker: next ? NAMES[next] : null, next_player_id: next, differs } };
  }
  st["sensor.pw_now_playing"] = { entity_id: "sensor.pw_now_playing",
                                   state: card ? card.state : "idle", attributes: card || {} };
  st["sensor.pw_dj_status"] = { entity_id: "sensor.pw_dj_status", state: "idle",
                                attributes: { outputs_enabled: [SINGLE, GROUP] } };
  st["switch.pw_dj"] = { entity_id: "switch.pw_dj", state: "on", attributes: {} };
  return st;
}

function mount(opts = {}) {
  const el = new PanelClass();
  el._render = () => {};
  el._mouthStart = () => {};
  el._mouthStop = () => {};
  el._entityMap = { output: "select.pw_next_station_speaker", now_playing: "sensor.pw_now_playing",
                    dj_status: "sensor.pw_dj_status", dj_enabled: "switch.pw_dj",
                    ...(opts.sensor === false ? {} : { station_speaker: "sensor.pw_station_playing_on" }) };
  el._hass = { states: world(opts), callService: async () => {}, callWS: async () => ({}),
               auth: { data: { access_token: "x" } } };
  el.calls = [];
  el._ws = (type, extra) => {
    el.calls.push([type, extra]);
    if (type === "parlorwave_radio/station_live_start") return Promise.resolve(opts.answer || { ok: false });
    if (type === "parlorwave_radio/station_live_targets") return Promise.resolve(opts.targets || { ok: true, targets: [] });
    return Promise.resolve({});
  };
  el._setNotice = (ok, text) => { el._notice = { ok, text }; };
  el._clearNotice = () => { el._notice = null; };
  el._chat = { msgs: [], seq: 0 };
  return el;
}
const lcd = (el) => el._lcdStatus(el._dj, { lamp: false }, true).right;

// =====================================================================
// 1. WHERE THE RADIO IS
// =====================================================================
test("THE SPLIT PICTURE: station on the single speaker, the group selected -- named apart, warned, controlled where it plays", () => {
  const el = mount();
  assert.equal(el._player.entity_id, SINGLE_E, "transport, volume and title follow the station's speaker");
  assert.deepEqual(lcd(el), { text: "Hall speaker", tone: "warn", pending: false });
  const line = el._radioLine();
  assert.equal(line.warn, true);
  assert.match(line.text, /^Station playing on Hall speaker\. Next station speaker: Lounge group\. The DJ and News stay on Hall speaker until this station ends; choosing a speaker does not move a playing station\.$/);
  assert.match(el._rightKnobLabel(), /^Station playing on Hall speaker\. Next station speaker: Lounge group, different\. Enter opens/);
  assert.match(el._renderRadioLine(), /class="radio-line radio-line-warn"/);
  assert.doesNotMatch(el._renderConsole(el._dj, { lamp: false }, true), /Active DJ speaker/);
});

test("the same speaker: no warning, one plain line", () => {
  const el = mount({ next: SINGLE });
  assert.deepEqual(lcd(el), { text: "Hall speaker", tone: "on", pending: false });
  assert.deepEqual(el._radioLine(), { warn: false, text: "Station playing on Hall speaker." });
});

test("no station: the chip says NEXT, dimmed, and the line says where the next one starts", () => {
  const el = mount({ station: null, single: "idle", singleMedia: {}, card: { state: "idle", queue_id: GROUP } });
  assert.equal(el._player.entity_id, GROUP_E, "with no station the screen is about the next station speaker");
  assert.deepEqual(lcd(el), { text: "NEXT: Lounge group", tone: "dim", pending: false });
  assert.deepEqual(el._radioLine(), { warn: false, text: "No station playing. The next station starts on Lounge group." });
  assert.match(el._rightKnobLabel(), /^No station playing\. Next station speaker: Lounge group\./);
});

test("a paused station still owns the DJ and News, and the screen says for how long", () => {
  const el = mount({ single: "paused", card: { state: "paused", queue_id: SINGLE, queue_item_id: "qi1",
                                               kind: "music", duration: 200, elapsed: 50, elapsed_at: NOW / 1000 } });
  assert.equal(lcd(el).text, "Hall speaker · PAUSED");
  assert.match(el._radioLine().text, /^Station on Hall speaker \(paused\)\. It keeps the DJ and News until it ends: by default 30 minutes after a pause/);
  assert.match(el._rightKnobLabel(), /^Station on Hall speaker, paused\. Next station speaker: Lounge group, different\./);
});

test("the Station tab's house line: a watched, silent speaker is not 'followed' (P4)", () => {
  const el = mount({ station: null, single: "idle", singleMedia: {}, card: { state: "idle", queue_id: GROUP } });
  el._hass.states["sensor.pw_dj_status"].attributes.observer = { running: true, queue_id: GROUP,
                                                                 target_reason: "selected_output" };
  const html = el._stationTruthRows();
  assert.match(html, /Watching for playback<\/span> <span class="st-detail">on Lounge group · nothing is playing there yet/);
  assert.doesNotMatch(html, /Following Music Assistant/);
  const on = mount();
  on._hass.states["sensor.pw_dj_status"].attributes.observer = { running: true, queue_id: SINGLE,
                                                                 target_reason: "active_session" };
  assert.match(on._stationTruthRows(), /Following Music Assistant<\/span> <span class="st-detail">on Hall speaker · Marlow Bay — Harbour Lights/);
});

test("the observer not answering: NOT FOLLOWING, never a guess", () => {
  const el = mount({ known: false });
  assert.equal(lcd(el).text, "NOT FOLLOWING");
  assert.match(el._radioLine().text, /cannot say which speaker the station is on/);
  assert.match(el._rightKnobLabel(), /^Next station speaker: Lounge group\. Enter opens/);
});

test("two listening sessions are said, not resolved", () => {
  const el = mount({ reason: "ambiguous_sessions" });
  assert.equal(lcd(el).text, "TWO SESSIONS");
  assert.equal(el._radioLine().warn, true);
});

test("an observer copy without its reason claims nothing (it cannot tell watching from playing)", () => {
  const el = mount({ sensor: false });
  el._hass.states["sensor.pw_dj_status"].attributes.observer = { running: true, queue_id: SINGLE };
  assert.equal(el._radioWhere().source, "none");
  el._hass.states["sensor.pw_dj_status"].attributes.observer = { running: true, queue_id: SINGLE,
                                                                 target_reason: "active_session" };
  assert.equal(el._radioWhere().source, "observer");
  assert.equal(el._radioWhere().station.id, SINGLE);
});

test("an older integration that publishes neither fact draws what it always drew", () => {
  const el = mount({ sensor: false });
  assert.equal(el._radioWhere().source, "none");
  assert.deepEqual(lcd(el), { text: "Lounge group", tone: "on", pending: false });
  assert.equal(el._radioLine(), null);
  assert.equal(el._renderRadioLine(), "");
  assert.equal(el._player.entity_id, GROUP_E, "and the screen follows the selection, as before");
});

test("choosing a speaker SAVES the next station speaker; the station stays, and the list says so", async () => {
  const el = mount();
  el._select = async () => true;
  el._outputMode = true;
  el._outputIndex = el._outputOptions().indexOf("Lounge group");
  el._hass.states["select.pw_next_station_speaker"].state = "Hall speaker";   // next was the station's
  el._outputIndex = el._outputOptions().indexOf("Lounge group");
  await el._confirmOutput();
  assert.equal(el._outputResult.text, "SAVED");
  assert.equal(el._outputResult.stays, "Hall speaker");
  assert.equal(el._outputSay(), "Saved: next station speaker Lounge group. The station stays on Hall speaker.");
  const lcdHtml = el._renderOutputLcd();
  assert.match(lcdHtml, /SAVED ✓/);
  assert.match(lcdHtml, /station stays on Hall speaker/);
  assert.doesNotMatch(lcdHtml, /SWITCH/);
});

test("the speaker list marks where the station is ON AIR and the saved NEXT, and promises no move", () => {
  const el = mount();
  el._outputMode = true;
  el._outputIndex = el._outputOptions().indexOf("Hall speaker");
  const rows = el._outputRows();
  assert.deepEqual(rows.map((r) => [r.name, r.now, r.air]),
                   [["Lounge group", true, false], ["Hall speaker", false, true]]);
  const html = el._renderOutputLcd();
  assert.match(html, /NEXT STATION/);
  assert.match(html, />ON AIR</);
  assert.match(html, /moving it: not yet/);
});

// =====================================================================
// 2. WHAT IS REALLY PLAYING
// =====================================================================
test("a stopped speaker's leftover title, artwork and clock are not 'playing'", () => {
  const el = mount({ station: null, next: SINGLE, single: "idle", singleMedia: EVEN,
                     card: { state: "idle", queue_id: SINGLE } });
  const pb = el._playback();
  assert.equal(pb.state, "idle");
  assert.equal(pb.empty, true);
  const tr = el._track();
  assert.equal(tr.title, null);
  assert.equal(tr.art, null);
  assert.equal(el._progress(), null);
  assert.match(el._renderOnAir(), /<h2 class="track-title">Nothing playing<\/h2>/);
});

test("a card about ANOTHER queue is never shown under this speaker's name (the output-change case)", () => {
  // no station; the next station speaker (the group) is idle with nothing;
  // the card still describes the single speaker's queue
  const el = mount({ station: null, group: "idle", groupMedia: {},
                     card: { state: "playing", queue_id: SINGLE, queue_item_id: "qi1", kind: "music",
                             title: "Harbour Lights", artist: "Marlow Bay", duration: 200,
                             elapsed: 50, elapsed_at: NOW / 1000 } });
  assert.equal(el._player.entity_id, GROUP_E);
  assert.equal(el._playback().cardHere, false);
  assert.equal(el._track().title, null);
  assert.equal(el._progress(), null, "no moving clock for another queue's song");
});

test("paused: the song stays on screen and its clock stands still", () => {
  const el = mount({ single: "paused", card: { state: "paused", queue_id: SINGLE, queue_item_id: "qi1",
    kind: "music", title: "Harbour Lights", duration: 200, elapsed: 50, elapsed_at: NOW / 1000 } });
  assert.equal(el._track().title, "Harbour Lights");
  const a = el._progress().pos;
  NOW += 30_000;
  assert.equal(el._progress().pos, a);
});

test("between two songs a speaker may read idle for a moment: the same queue's card keeps it playing", () => {
  const el = mount({ single: "idle", singleMedia: {} });
  assert.equal(el._playback().state, "playing");
  assert.equal(el._track().title, "Harbour Lights");
});

test("Play on an empty queue is disabled and says why; skips on a stopped speaker too", () => {
  const el = mount({ station: null, next: SINGLE, single: "idle", singleMedia: {},
                     card: { state: "idle", queue_id: SINGLE } });
  const t = el._transportState();
  assert.match(t.blocked["tr-play"], /^Nothing is queued on Hall speaker\. Start a station, or ask the Request Line for music\.$/);
  const html = el._renderTransport(false);
  assert.match(html, /id="tr-play" disabled/);
  assert.match(html, /id="tr-next" disabled/);
  assert.match(html, /title="Nothing is queued on Hall speaker/);
  assert.match(html, /<div class="hint transport-why" role="status">Nothing is queued on Hall speaker\./,
               "the reason is on screen, not only in a tooltip");
});

test("a stopped speaker with songs still queued: Play stays enabled (it resumes); skips are disabled", () => {
  const el = mount({ station: null, next: SINGLE, single: "idle", singleMedia: {},
                     card: { state: "idle", queue_id: SINGLE, queue_item_id: "qi9" } });
  const html = el._renderTransport(false);
  assert.doesNotMatch(html, /id="tr-play" disabled/);
  assert.match(html, /id="tr-next" disabled/);
  assert.doesNotMatch(html, /transport-why/);
});

test("Music Assistant's own refusals are said in plain words", () => {
  const el = mount();
  assert.match(el._humanRefusal({ message: "The queue is empty." }).text,
               /^There is nothing in this speaker's queue to play\./);
  assert.match(el._humanRefusal({ message: "Invalid or unsupported command." }).text,
               /not playing anything right now/);
});

// =====================================================================
// 3. STARTING MUSIC FROM SILENCE (the Request Line)
// =====================================================================
test("'start some 90s rock' and 'play some Marlow Bay' ask about a station, not a song", () => {
  assert.deepEqual(rlIntent("start some 90s rock"), { kind: "station", term: "90s rock" });
  assert.deepEqual(rlIntent("play some Marlow Bay"), { kind: "station", term: "Marlow Bay" });
  assert.deepEqual(rlIntent("put on some jazz, please"), { kind: "station", term: "jazz" });
  assert.equal(rlIntent("play some christmas songs").kind, "theme_hint");
  assert.equal(rlIntent("play some music").kind, "song_unclear");
  assert.equal(rlIntent("play Marlow Bay").kind, "song", "a bare play is still the song / artist flow");
});

const OFF = { ok: true, active: false, state: "off", last: null, dial_target: null };
const READY = (start = "ready", extra = {}) => ({ ok: true, targets: [
  Object.assign({ queue_id: SINGLE, name: "Hall speaker", eligible: true, handover: true,
                  house_output: true, dj_output: true, start }, extra),
  { queue_id: GROUP, name: "Lounge group", eligible: false, reason: "target_is_group",
    message: "That output is a speaker group." } ] });

function rl(opts = {}, targets = READY()) {
  const el = mount(Object.assign({ station: null, next: SINGLE, single: "idle", singleMedia: {},
                                   card: { state: "idle", queue_id: SINGLE }, targets }, opts));
  el._live = { at: NOW, data: OFF };
  el._liveTargets = { at: NOW, data: targets };
  el._reqLine = { text: "", confirm: true, asked: "Marlow Bay", result: null, msg: 1 };
  el._chat = { msgs: [{ id: 1, who: "dj", state: "info", text: "I can start a “Marlow Bay” station." }], seq: 1 };
  return el;
}

test("nothing playing: the idle next station speaker is offered BY NAME, and the second press starts it there", async () => {
  const el = rl({ answer: { ok: true, started_playback: true, opening_count: 25,
                            target: { queue_id: SINGLE, name: "Hall speaker" },
                            station: { strategy: "artist_radio", seed_artist: "Marlow Bay" } } });
  assert.equal(el._reqTargetFor(el._liveData()), SINGLE);
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /Speaker: Hall speaker,\s+the next station speaker\./);
  assert.match(html, /Start a “Marlow Bay” station on Hall speaker\? Nothing is\s+playing there, so it starts right away, with the DJ and News\./);
  assert.match(html, /<button id="rl-confirm" >Go on air<\/button>/);
  await el._reqStart(); await settle();
  const starts = el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start");
  assert.equal(starts.length, 1);
  assert.deepEqual(starts[0][1], { target: SINGLE, intent: { kind: "music", origin: "request_line",
                                                             label: "Marlow Bay", query: "Marlow Bay" } });
  assert.match(el._chat.msgs.at(-1).text, /^On air: .* on Hall speaker\. It is playing now; 25 songs are lined up\.$/);
});

test("the house speaker playing something of its own is never taken over from here", () => {
  for (const start of ["handover", "takeover", "after_current", "unavailable"]) {
    const el = rl({}, READY(start));
    assert.equal(el._reqTargetFor(el._liveData()), "", start);
    assert.doesNotMatch(el._renderRequestLine(el._liveData()), /starts there right away/, start);
  }
});

test("the radio PLAYING on another speaker: refused in words (moving it is the handoff, not a start)", () => {
  const el = rl({ station: GROUP, next: SINGLE, group: "playing" });
  assert.equal(el._reqTargetFor(el._liveData()), "");
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /The radio is playing on Lounge group\. Moving a playing station is not available yet/);
  assert.doesNotMatch(html, /id="rl-confirm"/);
});

test("the radio left PAUSED on another speaker does not block; the question says it ends (Owner 11-25)", () => {
  const el = rl({ station: GROUP, next: SINGLE, group: "paused" });
  assert.equal(el._reqTargetFor(el._liveData()), SINGLE);
  assert.match(el._renderRequestLine(el._liveData()),
               /The paused station on Lounge group ends when this one starts; the DJ and News move with it\./);
});

test("not knowing where the station is: no offer", () => {
  const el = rl({ known: false });
  assert.equal(el._reqTargetFor(el._liveData()), "");
});

// =====================================================================
// 4. ONE START WORKFLOW (Owner 11-25, decision 5): Station tab, Dial and
//    Request Line share the destination, the verdict and the questions
// =====================================================================
const PRESET = { id: "p1", label: "Nineties", kind: "music", query: "90s Rock", enabled: true,
                 last_test: { query: "90s Rock", tracks: 25, artists: 11, viable: true, builder_revision: 2 } };

function unified(opts = {}, targets = READY()) {
  const el = rl(opts, targets);
  el._dial = { at: NOW, data: { presets: [PRESET], builder_revision: 2 } };
  el._reqLine = { text: "", confirm: false, result: null };
  return el;
}

test("every entry point aims at the SAME speaker: the Next station speaker, never the last station's", () => {
  const el = unified({}, READY());
  el._live = { at: NOW, data: Object.assign({}, OFF, {
    dial_target: { queue_id: GROUP, name: "Lounge group", source: "last_station" } }) };
  assert.deepEqual(el._startDestination(), { id: SINGLE, name: "Hall speaker", source: "next" });
  assert.equal(el._dialDestination().id, SINGLE, "the Dial");
  el._liveOpenForm("p1");
  assert.equal(el._liveForm.target, SINGLE, "the Station sheet opens on it");
  el._liveForm = null;
  el._reqLine = { text: "", confirm: true, asked: "Marlow Bay", result: null, msg: 1 };
  assert.equal(el._reqTargetFor(el._liveData()), SINGLE, "the Request Line");
});

test("on the air every entry point aims at the station's own speaker (a start is a switch)", () => {
  const el = unified();
  el._live = { at: NOW, data: { ok: true, active: true, state: "on_air",
    station: { preset_id: "p9", target: { queue_id: GROUP, name: "Lounge group" } } } };
  assert.equal(el._startDestination().id, GROUP);
  assert.equal(el._startStep(GROUP).kind, "switch");
});

test("the SAME verdict everywhere: one refusal, said by the Dial and the Request Line alike", () => {
  const refused = { ok: true, targets: [{ queue_id: SINGLE, name: "Hall speaker", eligible: false,
    reason: "target_unavailable", message: "That speaker is unavailable right now.", dj_output: true }] };
  const el = unified({}, refused);
  assert.equal(el._stationBlock(PRESET), "Hall speaker is unavailable", "the Dial's LCD");
  el._reqLine = { text: "", confirm: true, asked: "Marlow Bay", result: null, msg: 1 };
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /That speaker is unavailable right now\./, "the Request Line's words");
  assert.match(html, /id="rl-sheet"[^>]*>Choose another speaker on the Station sheet/);
  assert.doesNotMatch(html, /id="rl-confirm"/);
});

test("a start that needs the handover question goes to the Station sheet, from the Dial, sending nothing", async () => {
  const el = unified({}, READY("handover"));
  el._view = "onair";
  await el._dialStart(PRESET);
  assert.equal(el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start").length, 0);
  assert.equal(el._view, "station");
  assert.deepEqual([el._liveForm.preset_id, el._liveForm.target], ["p1", SINGLE]);
  assert.match(el._notice.text, /needs one question first: it is on the Station tab/);
});

test("...and from the Request Line, carrying its words; the sheet sends them as the same intent", async () => {
  const el = unified({ answer: { ok: false, reason: "handover_required", message: "Confirm the handover first.",
                                 handover: { token: "t1", songs: [], music_ahead: 3 } } }, READY("handover"));
  el._reqLine = { text: "", confirm: true, asked: "Marlow Bay", result: null, msg: 1 };
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /Hall speaker is playing music of its own\. Starting the\s+station there asks one more question first/);
  assert.match(html, /id="rl-sheet"[^>]*>Continue on the Station sheet/);
  el._rlToSheet();
  assert.deepEqual(el._liveForm.intent, { label: "Marlow Bay", query: "Marlow Bay" });
  assert.equal(el._liveForm.target, SINGLE);
  assert.equal(el._reqLine.confirm, false, "one question at a time");
  assert.deepEqual(el._liveStartBody(el._liveForm), { target: SINGLE, intent: {
    kind: "music", origin: "request_line", label: "Marlow Bay", query: "Marlow Bay" } });
  await el._liveAskHandover(); await settle();
  assert.deepEqual(el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start").map(([, b]) => b),
                   [{ target: SINGLE, intent: { kind: "music", origin: "request_line", label: "Marlow Bay", query: "Marlow Bay" } }]);
  assert.equal(el._liveForm.handover.token, "t1", "the sheet now shows the handover picture");
});

test("the Dial refuses beside a playing radio, in the same words' short form", () => {
  const el = unified({ station: GROUP, next: SINGLE, group: "playing" });
  assert.equal(el._stationBlock(PRESET), "Radio is on Lounge group");
});

test("not knowing where the radio is starts nothing from any entry point", () => {
  const el = unified({ known: false });
  assert.equal(el._startStep(SINGLE).kind, "refuse");
  assert.equal(el._stationBlock(PRESET), "Radio location unknown");
});

test("Station tab › Advanced 'Play it' asks the same question, and never calls the old replacing service", () => {
  const el = unified();
  let services = 0;
  el._svc = () => { services++; return Promise.resolve(); };
  const input = { value: "Marlow Bay" };
  el.shadowRoot = { getElementById: (id) => (id === "request-input" ? input : null) };
  el._live = { at: NOW, data: OFF };
  el._request();
  assert.equal(services, 0, "parlorwave_radio.request is not called");
  assert.equal(el._reqLine.confirm, true);
  assert.equal(el._reqLine.asked, "Marlow Bay");
  assert.equal(input.value, "");
  assert.equal(el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start").length, 0, "nothing started");
});

test("one song from silence is SAID to be unsupported, never turned into a station", () => {
  const el = unified();
  const said = el._songSay({ action: "none", reason: "nothing_playing" }, "Black");
  assert.match(said.text, /^Nothing is playing, and one song cannot start the radio yet/);
  assert.match(said.text, /“play some 90s rock”/);
  assert.equal(el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start").length, 0);
});

test("the Request Line's header says where the radio is", () => {
  assert.equal(mount()._rlWhereLine("x"), "Station playing on Hall speaker");
  assert.equal(mount({ station: null })._rlWhereLine("x"), "No station playing · next starts on Lounge group");
  assert.equal(mount({ sensor: false })._rlWhereLine("Lounge group"), "The DJ is on Lounge group");
});

// =====================================================================
// 5. LAB 11-25 CORRECTIONS: the Station sheet says the one-radio rule
//    before it asks (F1); a Next station speaker Music Assistant is not
//    listing is named, never its id, and the Request Line says why (F3)
// =====================================================================
const sheet = (el, target = SINGLE) => {
  el._liveForm = { preset_id: "p1", target, confirm: false };
  return el._renderAirForm(el._liveData());
};
const optionOf = (html, id) => (html.match(new RegExp(`<option value="${id}"[\\s\\S]*?</option>`)) || [""])[0];

test("F1: beside the radio PLAYING elsewhere, the sheet offers no 'idle, ready to start' and says why before asking", () => {
  const el = unified({ station: GROUP, next: SINGLE, group: "playing" });
  const html = sheet(el);
  const opt = optionOf(html, SINGLE);
  assert.match(opt, /disabled/, "not offered");
  assert.match(opt, /Hall speaker — Radio is on Lounge group/);
  assert.doesNotMatch(opt, /idle, ready to start/);
  assert.match(html, /class="notice warn air-why" role="status">The radio is playing on Lounge group\. Moving a playing station is not available yet: stop it there first, then start the station on Hall speaker\./);
  assert.match(html, /<button id="air-go" disabled/, "Start station is not pressable");
  el._liveForm.confirm = true;                        // even a stale confirm
  assert.doesNotMatch(el._renderAirForm(el._liveData()), /Start playing|Go on air/);
  assert.equal(el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start").length, 0);
});

test("F1: the sheet that opens on the Next station speaker and clears it says why", async () => {
  const el = unified({ station: GROUP, next: SINGLE, group: "playing" });
  el._liveTargets = null;
  el._liveOpenForm("p1");
  await settle();
  assert.equal(el._liveForm.target, "", "nothing stays chosen");
  const html = el._renderAirForm(el._liveData());
  assert.match(html, /air-why" role="status">The radio is playing on Lounge group\./);
});

test("F1/F6: the radio left PAUSED elsewhere is still offered, and the sheet's question says it ends", () => {
  const el = unified({ station: GROUP, next: SINGLE, group: "paused" });
  const html = sheet(el);
  assert.match(optionOf(html, SINGLE), /Hall speaker — idle, ready to start/);
  assert.doesNotMatch(optionOf(html, SINGLE), /disabled/);
  assert.doesNotMatch(html, /air-why/);
  el._liveForm.confirm = true;
  const ask = el._renderAirForm(el._liveData());
  assert.match(ask, /Start playing/);
  assert.match(ask, /The paused station on Lounge group ends when this one starts; the DJ and News move with it\./);
});

test("F1: nothing playing anywhere, the sheet is as before", () => {
  const html = sheet(unified());
  assert.match(optionOf(html, SINGLE), /Hall speaker — idle, ready to start/);
  assert.doesNotMatch(html, /air-why|The paused station/);
});

/* The Next station speaker (the single speaker) has left Music Assistant:
 * the targets list no longer has it, and the select names it as the
 * integration now does -- `named` false is one never seen by name. */
function gone(named = true) {
  const targets = { ok: true, targets: [{ queue_id: GROUP, name: "Lounge group", eligible: true,
                                          dj_output: true, start: "ready" }] };
  const el = unified({}, targets);
  const sel = el._hass.states["select.pw_next_station_speaker"];
  sel.state = named ? "Hall speaker (unavailable)" : "Unavailable speaker";
  Object.assign(sel.attributes, { next_speaker: named ? "Hall speaker" : null, next_available: false });
  return el;
}

test("F3: the missing Next station speaker is named, never by its id, on every line", () => {
  const el = gone();
  assert.deepEqual(el._radioLine(), { warn: true, text: "No station playing. Hall speaker, the next "
    + "station speaker, is not available in Music Assistant right now. Reconnect it, or choose another speaker." });
  assert.equal(el._rlWhereLine("x"), "No station playing · the next station speaker, Hall speaker, is unavailable");
  assert.deepEqual(el._startDestination(), { id: SINGLE, name: "Hall speaker", source: "next" });
  for (const text of [el._radioLine().text, el._rlWhereLine("x"), el._startDestination().name,
                      el._stationBlock(PRESET)]) {
    assert.doesNotMatch(text, new RegExp(SINGLE), text);
    assert.doesNotMatch(text, /\(unavailable\)/, text);
  }
  assert.equal(el._stationBlock(PRESET), "Speaker unavailable", "the Dial's LCD");
});

test("F3: a speaker never seen by name is 'the next station speaker'", () => {
  const el = gone(false);
  assert.equal(el._radioLine().text, "No station playing. The next station speaker is not available in "
    + "Music Assistant right now. Reconnect it, or choose another speaker.");
  assert.equal(el._rlWhereLine("x"), "No station playing · the next station speaker is unavailable");
  assert.equal(el._startDestination().name, "Unavailable speaker");
});

test("F3: the Request Line says WHY it cannot start there, and offers the sheet; nothing is sent", () => {
  const el = gone();
  el._reqLine = { text: "", confirm: true, asked: "Copper Lantern", result: null, msg: 1 };
  const html = el._renderRequestLine(el._liveData());
  assert.match(html, /notice err rl-refuse">Hall speaker, the next station speaker, is not available in Music Assistant right now\. Reconnect it, or choose another speaker\./);
  assert.match(html, /id="rl-sheet"[^>]*>Choose another speaker on the Station sheet/);
  assert.doesNotMatch(html, /id="rl-confirm"/);
  assert.doesNotMatch(html, new RegExp(SINGLE));
  el._rlToSheet();
  assert.equal(el._liveForm.target, "", "the sheet opens with no speaker chosen");
  assert.match(el._renderAirForm(el._liveData()), /air-why" role="status">Hall speaker, the next station speaker, is not available/);
  assert.equal(el.calls.filter(([t]) => t === "parlorwave_radio/station_live_start").length, 0);
});

test("F3: an older integration's select (no next_speaker): the line as before, the refusal by name", () => {
  const el = unified({}, { ok: true, targets: [] });
  assert.deepEqual(el._radioLine(), { warn: false, text: "No station playing. The next station starts on Hall speaker." });
  assert.equal(el._startStep(SINGLE).why, "Hall speaker, the next station speaker, is not available in "
    + "Music Assistant right now. Reconnect it, or choose another speaker.");
  assert.equal(el._startStep(GROUP).why, "Music Assistant is not listing that speaker right now. Choose another speaker.",
               "a speaker that is not the Next one is not named from it");
});

for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${e.message.split("\n").slice(0, 6).join("\n       ")}\n`);
    process.exitCode = 1;
  }
}
Date.now = realNow;
process.stdout.write(`\n${passed}/${tests.length} Radio Experience tests passed\n`);
