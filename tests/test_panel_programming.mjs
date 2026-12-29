/* WHAT'S PLANNED (the programming agenda card on Station), EXECUTED.
 *
 * The REAL _render and the REAL bindings run under node against the same
 * markup-parsing fake shadow root the Station tests use. The card draws one
 * answer, `parlorwave_radio/programming`, and this file pins what a person
 * then sees and what goes over the wire:
 *
 *   - each list (On now, Coming up, Resting, Recently) draws its rows, and
 *     problems are shown plainly;
 *   - the owner's read-back sentence, when a row starts, and when it ends
 *     by itself ("Until cancelled" when it never does);
 *   - a date whenever a time is not today, on the STATION's clock, whatever
 *     zone the browser is in;
 *   - the note when two things meet at one boundary; where a row applies;
 *   - the honest states: no house clock, a part that could not be read, an
 *     empty agenda, and no card at all from an older service;
 *   - ONE read when Station opens, none on a plain re-render, one more when
 *     the answer has aged, and never a write or a service call by itself;
 *   - every string from the answer is escaped;
 *   - the controls: a button for each action the agenda offers on a row
 *     (Rest tonight, Resume / End rest, Cancel) and Back to normal, an
 *     administrator's only for an administrator, exactly what each sends
 *     (`parlorwave_radio/programming_act`), one call at a time, the
 *     confirmation round trip, the card's own "Cancel this?", and the
 *     answer -- or the refusal, or a failure -- said in the card;
 *   - slice 3: the speaker's own name, when a finished entry actually aired,
 *     a Request Line announcement says so, the Request Line's waiting
 *     question with its answers (pressable only for one asked here, sent as
 *     the Request Line would send it), and notices that stay dismissed.
 *
 * Every name, title and time here is invented.
 *
 *   node ha/tests/test_panel_programming.mjs      (or scripts/test_panel.sh)
 *   PANEL_JS=<a copy of the panel> node ha/tests/test_panel_programming.mjs */
import assert from "node:assert/strict";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = process.env.PANEL_JS
  ? resolve(process.env.PANEL_JS)
  : join(HERE, "..", "custom_components", "parlorwave_radio", "panel", "parlorwave-radio-panel.js");

// --- a generic element, built from markup ------------------------------------
const camel = (s) => s.replace(/-([a-z0-9])/g, (_, c) => c.toUpperCase());
const unesc = (s) => String(s).replace(/&quot;/g, '"').replace(/&#39;/g, "'")
  .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const VOID = new Set(["input", "img", "br", "hr", "meta", "link", "source", "col", "wbr", "area"]);
// Focus is modelled only where a test asks for it (tracking()): focus() makes
// an element the root's activeElement, blur() and a rebuild drop it, as in a
// browser -- and a focused list or text box then holds renders back.
const TRACK = { on: false };

class ClassList {
  constructor(init = "") { this._s = new Set(String(init).split(/\s+/).filter(Boolean)); }
  add(...c) { c.forEach((x) => this._s.add(x)); }
  remove(...c) { c.forEach((x) => this._s.delete(x)); }
  contains(c) { return this._s.has(c); }
  toggle(c, f) {
    const on = f === undefined ? !this._s.has(c) : !!f;
    if (on) this._s.add(c); else this._s.delete(c);
    return on;
  }
}

class El {
  constructor(tag, attrs, root, at, end) {
    this.tagName = tag.toUpperCase();
    this.attrs = attrs;
    this.id = attrs.id || "";
    this.classList = new ClassList(attrs.class || "");
    this.dataset = {};
    for (const [k, v] of Object.entries(attrs)) if (k.startsWith("data-")) this.dataset[camel(k.slice(5))] = v;
    this.type = attrs.type || "";
    this.value = attrs.value != null ? attrs.value : "";
    this.checked = "checked" in attrs;
    this.disabled = "disabled" in attrs;
    this.hidden = "hidden" in attrs;
    this.open = "open" in attrs;
    this._root = root; this._at = at; this._end = end;
    this._ls = [];
    this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } };
  }
  addEventListener(type, fn) { this._ls.push({ type, fn }); }
  removeEventListener(type, fn) { this._ls = this._ls.filter((l) => !(l.type === type && l.fn === fn)); }
  getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; }
  setAttribute(n, v) { this.attrs[n] = String(v); }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  closest() { return null; }
  blur() { if (TRACK.on && this._root.activeElement === this) this._root.activeElement = null; }
  focus() { if (TRACK.on) this._root.activeElement = this; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0 }; }
  /* The element's own markup, start tag to its matching end tag. */
  get outerHTML() {
    const body = this._root._body;
    const tag = this.tagName.toLowerCase();
    if (VOID.has(tag) || body[this._end - 2] === "/") return body.slice(this._at, this._end);
    const re = new RegExp(`<(/?)${tag}(?=[\\s>/])`, "gi");
    re.lastIndex = this._end;
    let depth = 1, m;
    while ((m = re.exec(body))) {
      if (m[1]) {
        depth -= 1;
        if (!depth) return body.slice(this._at, body.indexOf(">", m.index) + 1);
      } else if (body[body.indexOf(">", m.index) - 1] !== "/") {
        depth += 1;
      }
    }
    return body.slice(this._at);
  }
  get textContent() { return text(this.outerHTML); }
  /* An in-place addition, as a browser makes it: the markup goes in at this
   * element's end and the tree is NOT rebuilt -- the root's generation and
   * its focused element are kept (re-found by id after the re-parse). */
  insertAdjacentHTML(pos, html) {
    assert.equal(pos, "beforeend", "only beforeend is modelled");
    const r = this._root;
    const outer = this.outerHTML;
    assert.equal(r._html.split(outer).length, 2, "the element's markup is not unique on the page");
    const close = outer.lastIndexOf("</");
    const grown = outer.slice(0, close) + html + outer.slice(close);
    const aid = r.activeElement && r.activeElement.id;
    r._html = r._html.replace(outer, () => grown);
    r._body = r._body.replace(outer, () => grown);
    r._els = parse(r);
    if (aid) r.activeElement = r.getElementById(aid);
  }
}

const TAG = /<([a-zA-Z][\w-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*\/?>/g;
const ATTR = /([^\s=>\/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;

function parse(root) {
  const els = [];
  const body = root._body;
  for (const m of body.matchAll(TAG)) {
    const attrs = {};
    for (const a of m[2].matchAll(ATTR)) attrs[a[1]] = unesc(a[2] ?? a[3] ?? a[4] ?? "");
    els.push(new El(m[1], attrs, root, m.index, m.index + m[0].length));
  }
  // a <select>'s value is its selected option's -- the LAST one marked
  // selected, as a browser picks it -- else its first option's
  for (const sel of els.filter((e) => e.tagName === "SELECT")) {
    const end = body.indexOf("</select>", sel._at);
    const opts = els.filter((e) => e.tagName === "OPTION" && e._at > sel._at && e._at < end);
    const pick = opts.filter((o) => "selected" in o.attrs).pop() || opts[0];
    sel.value = pick ? pick.value : "";
    sel.options = opts;
  }
  return els;
}

function matches(el, sel) {
  return sel.split(",").map((s) => s.trim()).some((s) => {
    let m;
    if ((m = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(s))) return m[1] in el.attrs && (m[2] == null || el.attrs[m[1]] === m[2]);
    if ((m = /^#([\w-]+)$/.exec(s))) return el.id === m[1];
    if ((m = /^\.([\w-]+)$/.exec(s))) return el.classList.contains(m[1]);
    if ((m = /^([a-z]+)$/.exec(s))) return el.tagName === m[1].toUpperCase();
    return false;
  });
}

class Root {
  constructor() { this.gen = 0; this._html = ""; this._body = ""; this._els = []; this._ls = []; this.activeElement = null; }
  addEventListener(type, fn) { this._ls.push({ type, fn }); }
  removeEventListener() {}
  get innerHTML() { return this._html; }
  set innerHTML(v) {
    this._html = String(v);
    this.gen += 1;
    this._body = this._html.replace(/<style>[\s\S]*?<\/style>/g, "");   // CSS is not markup
    this._els = parse(this);
    if (TRACK.on) this.activeElement = null;      // a rebuilt tree has lost focus
  }
  getElementById(id) { return this._els.find((e) => e.id === id) || null; }
  querySelectorAll(sel) { return this._els.filter((e) => matches(e, sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

function text(html) {
  return unesc(String(html).replace(/<[^>]*>/g, " ")).replace(/\s+/g, " ").trim();
}

function fire(el, type, init = {}) {
  assert.ok(el, `no element to ${type}`);
  const ev = { type, target: el, currentTarget: el, key: "", defaultPrevented: false,
               preventDefault() { this.defaultPrevented = true; }, stopPropagation() {},
               composedPath() { return [el]; }, ...init };
  for (const l of el._ls.filter((x) => x.type === type)) l.fn.call(el, ev);
  return ev;
}
const describe = (e) => (e ? `<${e.tagName.toLowerCase()}${e.id ? ` id="${e.id}"` : ""}${
  Object.entries(e.dataset).map(([k, v]) => ` data-${k}="${v}"`).join("")}>` : "nothing");
/* A person's press: a disabled control cannot be pressed (as in a browser). */
function press(e) {
  assert.ok(e, "nothing to press");
  assert.ok(!e.disabled, `pressed a disabled control: ${describe(e)}`);
  fire(e, "click");
}
function type(e, value) {
  assert.ok(e, "no field to type into");
  assert.ok(!e.disabled, `typed into a disabled field: ${describe(e)}`);
  e.value = value;
  fire(e, "input");
}
/* A person can pick only an option that is offered, and not a disabled one. */
function choose(sel, value) {
  assert.ok(sel, "no list to choose from");
  const opt = sel.options.find((o) => o.value === value);
  assert.ok(opt, `no option ${value}`);
  assert.ok(!("disabled" in opt.attrs), `chose a disabled option ${value}`);
  sel.value = value;
  fire(sel, "change");
}

// --- the page ------------------------------------------------------------------
globalThis.HTMLElement = class {
  constructor() { this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } }; }
  attachShadow() { this.shadowRoot = new Root(); return this.shadowRoot; }
};
let PanelClass = null;
globalThis.customElements = { get: () => undefined, define: (_n, c) => { PanelClass = c; } };
globalThis.window = { addEventListener() {}, removeEventListener() {}, matchMedia: undefined };
globalThis.document = { visibilityState: "visible", hidden: false, addEventListener() {}, removeEventListener() {} };
globalThis.requestAnimationFrame = () => 0;
globalThis.cancelAnimationFrame = () => {};
const realNow = Date.now;
const NOW = Date.parse("2037-05-08T19:00:00Z");
Date.now = () => NOW;
// The notices' timers are recorded and never run: no 30 s wait at exit.
const timers = [];
let tid = 1;
globalThis.setTimeout = (fn, ms) => { const id = tid++; timers.push({ id, at: NOW + (ms || 0), fn }); return id; };
globalThis.clearTimeout = (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); };
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
const settle = () => new Promise((r) => setImmediate(r));
const unhandled = [];
process.on("unhandledRejection", (e) => { unhandled.push(e); });

await import(pathToFileURL(PANEL).href);
assert.ok(PanelClass, "the panel did not define its element");


// --- the page under test -------------------------------------------------------
let clock = NOW;
Date.now = () => clock;
const clone = (x) => structuredClone(x);
const DEN = "media_player.den";
const KITCHEN = "media_player.kitchen";
const TYPE = "parlorwave_radio/programming";
const ACT = "parlorwave_radio/programming_act";

/* An agenda entry in programming_agenda's own shape (its module docstring). */
const entry = (id, kind, fields = {}) => Object.assign({
  id, kind, source: id.split(":")[0], title: "", said: null, subject: null, state: "coming_up",
  detail: null, starts_at: null, ends_at: null, expires_at: null, recurrence: null, scope: null,
  seasonal: false, changed_by: [], note: null }, fields);
const agenda = (groups = {}, sources = {}) => {
  const g = Object.assign({ on_now: [], coming_up: [], resting: [], recent: [], problems: [] }, groups);
  return Object.assign({ ok: true, now: "2037-05-08T14:00:00-05:00",
    sources: Object.assign({ announcements: "on", calendar: "on", mix: "on" }, sources),
    counts: Object.fromEntries(Object.entries(g).map(([k, v]) => [k, v.length])) }, g);
};

// One Friday afternoon at an invented station, 2:00 PM on its own clock.
const STANDING = entry("calendar:pol_1", "standing", { title: "Copper Lantern", state: "on_now",
  said: "More Copper Lantern on weekday afternoons from 1 PM to 5 PM.", detail: "projected",
  starts_at: "2037-05-08T13:00:00-05:00", ends_at: "2037-05-08T17:00:00-05:00", expires_at: null,
  recurrence: { weekdays: [0, 1, 2, 3, 4], time_start: "13:00", time_end: "17:00",
                date_start: "2037-04-30", date_end: null },
  scope: "all_stations", changed_by: ["admin_service", "request_line"] });
const MIX = entry(`mix:${DEN}/p1`, "temporary", { title: "more harbour folk", state: "on_now",
  detail: "share", ends_at: "2037-05-08T16:30:00-05:00", expires_at: "2037-05-08T16:30:00-05:00",
  scope: { queue_id: DEN }, changed_by: ["request_line"] });
const REQUEST = entry(`mix:${DEN}/r1`, "request", { title: "Paper Boats - Copper Lantern",
  state: "on_now", detail: "waiting", scope: { queue_id: DEN }, changed_by: ["request_line"] });
const ANNOUNCE = entry("announcements:a1", "announcement", { title: "Soup is on the stove",
  starts_at: "2037-05-08T18:00:00-05:00", ends_at: "2037-05-08T18:40:00-05:00",
  expires_at: "2037-05-08T18:40:00-05:00", detail: "scheduled",
  note: "A scheduled song is due at the same time and follows it.",
  changed_by: ["home_assistant_calendar"] });
const SONG = entry("calendar:one_1", "scheduled_song", { title: "Paper Boats",
  said: "Paper Boats by Copper Lantern at 6 PM today.", detail: "pending",
  starts_at: "2037-05-08T18:00:00-05:00", ends_at: "2037-05-08T18:02:30-05:00",
  expires_at: "2037-05-08T18:02:30-05:00",
  note: "An announcement is due at the same time and goes first.",
  scope: { queue_id: KITCHEN }, changed_by: ["request_line"] });
const SEASON = entry("calendar:pol_2", "standing", { title: "Lantern Festival songs", seasonal: true,
  said: "Lantern Festival songs every evening from 7 PM to 9 PM until May 19.", detail: "scheduled",
  starts_at: "2037-05-09T19:00:00-05:00", ends_at: "2037-05-09T21:00:00-05:00",
  expires_at: "2037-05-19T21:00:00-05:00", changed_by: ["admin_service", "request_line"] });
const RESTED = entry("calendar:pol_3", "standing", { title: "Sea shanties", state: "resting",
  said: "Sea shanties on Friday afternoons from noon to 6 PM.", detail: "suspended",
  starts_at: "2037-05-08T12:00:00-05:00", ends_at: "2037-05-08T18:00:00-05:00",
  resting_until: "2037-05-08T16:00:00-05:00" });
const REST = entry("calendar:sus_1", "rest", { title: "A rest", state: "resting", detail: "rest",
  starts_at: "2037-05-08T13:30:00-05:00", ends_at: "2037-05-08T16:00:00-05:00",
  expires_at: "2037-05-08T16:00:00-05:00", rests: "calendar:pol_3" });
const PLAYED = entry("calendar:one_2", "scheduled_song", { title: "Tin Whistle Morning", state: "done",
  said: "Tin Whistle Morning at 9 AM today.", detail: "aired",
  starts_at: "2037-05-08T09:00:00-05:00", expires_at: "2037-05-08T09:02:30-05:00" });
const MISSED = entry("calendar:one_3", "scheduled_song", { title: "Night Ferry", state: "missed",
  detail: "expired (station_off)", starts_at: "2037-05-07T23:00:00-05:00",
  expires_at: "2037-05-07T23:02:30-05:00" });
const BROKEN = entry("announcements:a9", "announcement", { title: "", state: "problem",
  detail: "invalid (all_day_unsupported)" });
const DAY = agenda({ on_now: [STANDING, MIX, REQUEST], coming_up: [ANNOUNCE, SONG, SEASON],
                     resting: [RESTED, REST], recent: [PLAYED, MISSED], problems: [BROKEN] });

const NEVER = Symbol("never answers");
function hassFor(calls, answers) {
  const states = {
    "switch.dj": { entity_id: "switch.dj", state: "on", attributes: {} },
    "sensor.dj": { entity_id: "sensor.dj", state: "waiting", attributes: {
      enabled: true, station_name: "QPRW FM", observer: { running: true, queue_id: DEN },
      outputs_enabled: [DEN], catalog: { usable: false, known: true, track_count: 0 } } },
    "sensor.station": { entity_id: "sensor.station", state: "none", attributes: {} },
    "select.out": { entity_id: "select.out", state: "Den", attributes: {
      options: ["Den", "Kitchen"], player_id: DEN, output_entity_id: DEN } },
    [DEN]: { entity_id: DEN, state: "playing", attributes: { friendly_name: "Den",
      supported_features: 16445, media_title: "Northern Line", media_artist: "The Lanterns",
      volume_level: 0.5 } },
  };
  return {
    states,
    auth: { data: { access_token: "x" } },
    callService: (d, s, data) => { calls.push({ svc: `${d}.${s}`, data }); return Promise.resolve(); },
    callWS: (msg) => {
      calls.push({ ws: msg.type, msg });
      let a = answers[msg.type];
      if (typeof a === "function") a = a(msg);
      if (a === NEVER) return new Promise(() => {});
      if (a && typeof a.then === "function") return a;       // a test holds the answer
      if (a instanceof Error) return Promise.reject(a);
      return Promise.resolve(a === undefined ? { ok: true } : clone(a));
    },
  };
}
const READY = { state: "ready", known: true, complete: 4, total: 4, headline: "Ready.", detail: "",
  checklist: [], blockers: [], warnings: [], optional: [] };
const ANN = { ok: true, enabled: true, smart_rewriting: false, smart_available: false,
  late_air_minutes: 40, calendars: [], calendars_failed: [], store_problem: false,
  config_problem: false, upcoming: [], recent: [] };
/* Everything else Station reads is already in memory and fresh, so the only
 * read left to make is the one under test. */
function mount({ answer = DAY, view = "station", seed = {}, act, user, more = {} } = {}) {
  clock = NOW;
  const el = new PanelClass();
  el.calls = [];
  el._entityMap = { dj_enabled: "switch.dj", dj_status: "sensor.dj", output: "select.out",
                    station: "sensor.station" };
  el._voiceLib = {};
  Object.assign(el, {
    _dial: { at: NOW, data: { ok: true, presets: [], max_presets: 12, test_states: {}, identities: {} } },
    _live: { at: NOW, data: { ok: true, active: false, state: "off", rules: {} } },
    _announcements: { at: NOW, data: clone(ANN) },
    _stationSettings: { identity: { name: "QPRW FM" } }, _stationSettingsAt: NOW,
    _ready: { at: NOW, data: { readiness: clone(READY) } },
  }, seed);
  el._view = view;
  const hass = hassFor(el.calls, Object.assign({ [TYPE]: answer, [ACT]: act,
                                   "parlorwave_radio/readiness": { readiness: READY } }, more));
  if (user) hass.user = user;
  el.hass = hass;
  return el;
}
const opened = async (opts) => { const el = mount(opts); await settle(); return el; };
const rerender = (el) => { el.hass = el._hass; };      // an ordinary hass update
const root = (el) => el.shadowRoot;
const page = (el) => root(el).innerHTML.split("</style>").slice(1).join("</style>");
const q = (el, sel) => root(el).querySelector(sel);
const qa = (el, sel) => root(el).querySelectorAll(sel);
const card = (el) => { const e = q(el, ".ag-card"); return e ? e.outerHTML : ""; };
const reads = (el) => el.calls.filter((c) => c.ws === TYPE);
/* The rows of one list, as text, by the list's accessible name. */
const rows = (el, label) => {
  const list = qa(el, ".ag-list").find((l) => l.attrs["aria-label"] === label);
  if (!list) return null;
  const end = list._at + list.outerHTML.length;
  return qa(el, ".ag-row").filter((r) => r._at > list._at && r._at < end).map((r) => r.textContent);
};
const row = (el, label, title) => {
  const found = (rows(el, label) || []).filter((r) => r.includes(title));
  assert.equal(found.length, 1, `${label}: expected one row for ${title}, found ${found.length}`);
  return found[0];
};

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

// ===========================================================================
// 1. THE LISTS
// ===========================================================================
test("the card sits on Station after Programming and before Advanced, in both modes", async () => {
  for (const catalog of [false, true]) {
    const el = mount();
    if (catalog) {
      el._hass.states["sensor.dj"].attributes.catalog = { usable: true, known: true, track_count: 900 };
    }
    await settle();
    const h = page(el);
    const at = ['aria-label="Request Line"', '<section class="card prog-card" aria-label="Programming">',
                '<section class="card ag-card" aria-label="What\'s planned">',
                '<details class="st-adv"'].map((s) => h.indexOf(s));
    assert.ok(at.every((i) => i >= 0), `a region is missing (catalog ${catalog}): ${at}`);
    assert.deepEqual(at, [...at].sort((a, b) => a - b), "regions out of order");
    assert.equal(qa(el, ".ag-card").length, 1, "the card is drawn once");
  }
});

test("each list draws its rows from the agenda, in the agenda's order", async () => {
  const el = await opened();
  const titles = (label) => rows(el, label).map((r) =>
    ["Copper Lantern", "more harbour folk", "Paper Boats - Copper Lantern", "Soup is on the stove",
     "Paper Boats", "Lantern Festival songs", "Sea shanties", "A rest", "Tin Whistle Morning",
     "Night Ferry"].filter((t) => r.startsWith(t)).sort((a, b) => b.length - a.length)[0]);
  assert.deepEqual(titles("On now"), ["Copper Lantern", "more harbour folk", "Paper Boats - Copper Lantern"]);
  assert.deepEqual(titles("Coming up"), ["Soup is on the stove", "Paper Boats", "Lantern Festival songs"]);
  assert.deepEqual(titles("Resting"), ["Sea shanties", "A rest"]);
  assert.deepEqual(titles("Recently"), ["Tin Whistle Morning", "Night Ferry"]);
  assert.deepEqual([...card(el).matchAll(/class="qhead">([^<]*)</g)].map((m) => m[1]),
                   ["On now", "Coming up", "Resting", "Recently", "Needs attention"]);
});

test("every kind is named in plain words, and a seasonal entry says it is seasonal", async () => {
  const el = await opened();
  assert.match(row(el, "On now", "Copper Lantern on weekday"), /Standing programming/);
  assert.match(row(el, "On now", "more harbour folk"), /Temporary mix/);
  assert.match(row(el, "On now", "Paper Boats - Copper Lantern"), /Lined-up request/);
  assert.match(row(el, "Coming up", "Soup is on the stove"), /Announcement/);
  assert.match(row(el, "Coming up", "Paper Boats by"), /Scheduled song/);
  assert.match(row(el, "Coming up", "Lantern Festival songs"), /Seasonal programming/);
  assert.doesNotMatch(row(el, "Coming up", "Lantern Festival songs"), /Standing programming/);
  // a rest nobody named is titled "A rest": its kind is not said a second time
  assert.equal(row(el, "Resting", "A rest"), "A rest Rests Sea shanties · Programming returns 4:00 PM");
  assert.equal(qa(el, ".ag-row").length, 11);
  assert.equal(qa(el, ".ag-icon").length, 11, "every row has its icon");
});

test("programming for one later day says so, not seasonal (Owner 12-07)", async () => {
  const oneDay = entry("calendar:pol_9", "standing", { title: "Harbour jazz", seasonal: true, one_day: true,
    said: "More Harbour jazz: Saturday, May 9, from 6 AM to noon, on the station, just that day.",
    detail: "scheduled", starts_at: "2037-05-09T06:00:00-05:00", ends_at: "2037-05-09T12:00:00-05:00",
    expires_at: "2037-05-09T12:00:00-05:00", changed_by: ["admin_service", "request_line"] });
  const el = await opened({ answer: agenda({ coming_up: [oneDay, SEASON] }) });
  assert.match(row(el, "Coming up", "Harbour jazz"), /Programming for one day/);
  assert.doesNotMatch(row(el, "Coming up", "Harbour jazz"), /Seasonal programming/);
  assert.match(row(el, "Coming up", "Lantern Festival songs"), /Seasonal programming/);
});

test("the read-back sentence is shown, and when each row starts and ends by itself", async () => {
  const el = await opened();
  const standing = row(el, "On now", "Copper Lantern on weekday");
  assert.match(standing, /More Copper Lantern on weekday afternoons from 1 PM to 5 PM\./);
  assert.match(standing, /On until 5:00 PM · Stays until cancelled/);
  assert.match(row(el, "On now", "more harbour folk"), /Ends by itself 4:30 PM/);
  const song = row(el, "Coming up", "Paper Boats by");
  assert.match(song, /Paper Boats by Copper Lantern at 6 PM today\./);
  assert.match(song, /Plays 6:00 PM · Not after 6:02 PM/);
  assert.match(row(el, "Coming up", "Soup is on the stove"), /Airs 6:00 PM · Not after 6:40 PM/);
  // a song somebody lined up has no clock: nothing is invented for it
  assert.doesNotMatch(row(el, "On now", "Paper Boats - Copper Lantern"), /cancelled|by itself|\d:\d\d/);
  assert.equal(qa(el, ".ag-said").length, 5);
});

test("an entry that never ends by itself reads Until cancelled; one that does never says so", async () => {
  const el = await opened();
  const until = (rows(el, "On now").concat(rows(el, "Coming up"), rows(el, "Resting"), rows(el, "Recently")))
    .filter((r) => /until cancelled/i.test(r));
  assert.equal(until.length, 2, "the standing entry on now and the rested one");
  assert.ok(until.every((r) => /Copper Lantern on weekday|Sea shanties/.test(r)));
  assert.doesNotMatch(row(el, "Coming up", "Lantern Festival songs"), /until cancelled/i);
  // a temporary mix nobody gave an end to says the same, on its own
  const open = await opened({ answer: agenda({ on_now: [Object.assign(clone(MIX), { ends_at: null, expires_at: null })] }) });
  assert.match(row(open, "On now", "more harbour folk"), /Temporary mix Until cancelled$/);
});

test("a time that is not today carries its date; a time today does not", async () => {
  const el = await opened();
  const season = row(el, "Coming up", "Lantern Festival songs");
  assert.match(season, /Starts Sat May 9, 7:00 PM · Until Sat May 9, 9:00 PM · Ends by itself Tue May 19, 9:00 PM/);
  assert.match(row(el, "Recently", "Night Ferry"), /Was due Thu May 7, 11:00 PM/);
  assert.match(row(el, "Recently", "Tin Whistle Morning"), /Was due 9:00 AM/);
  assert.doesNotMatch(row(el, "Coming up", "Paper Boats by"), /May/);
  // another year says the year
  const far = await opened({ answer: agenda({ coming_up: [entry("calendar:one_7", "scheduled_song", {
    title: "First Light", starts_at: "2027-01-01T00:05:00-06:00", expires_at: "2027-01-01T00:07:30-06:00" })] }) });
  assert.match(row(far, "Coming up", "First Light"), /Plays Fri Jan 1 2027, 12:05 AM/);
});

test("times are the station's wall clock, whatever zone the browser is in", async () => {
  const before = process.env.TZ;
  for (const tz of ["Pacific/Auckland", "America/Anchorage", "UTC"]) {
    process.env.TZ = tz;
    const el = await opened();
    assert.match(row(el, "Coming up", "Paper Boats by"), /Plays 6:00 PM · Not after 6:02 PM/, tz);
    assert.match(row(el, "Recently", "Night Ferry"), /Was due Thu May 7, 11:00 PM/, tz);
  }
  if (before === undefined) delete process.env.TZ; else process.env.TZ = before;
});

test("two things at one boundary: each row carries its note", async () => {
  const el = await opened();
  assert.match(row(el, "Coming up", "Soup is on the stove"), /A scheduled song is due at the same time and follows it\./);
  assert.match(row(el, "Coming up", "Paper Boats by"), /An announcement is due at the same time and goes first\./);
  assert.equal(qa(el, ".ag-note").length, 2);
});

test("where a row applies: every station, a named speaker, or one speaker only", async () => {
  const el = await opened();
  assert.match(row(el, "On now", "Copper Lantern on weekday"), /Every station/);
  // the Kitchen is not named by any read in memory: not guessed, not shown as an id
  assert.match(row(el, "Coming up", "Paper Boats by"), /One speaker only/);
  assert.ok(!card(el).includes("media_player."), "a raw speaker id is on the card");
  // a listener's own mix is always one speaker's: nothing is said unless it can be named
  assert.doesNotMatch(row(el, "On now", "more harbour folk"), /speaker|station/i);
  const named = await opened({ seed: { _liveTargets: { at: NOW, data: { ok: true, targets: [
    { queue_id: KITCHEN, name: "Kitchen" }, { queue_id: DEN, name: "Den" }] } } } });
  assert.match(row(named, "Coming up", "Paper Boats by"), /On Kitchen/);
  assert.match(row(named, "On now", "more harbour folk"), /On Den/);
  // "wherever the radio plays" is the ordinary case and is not said
  assert.doesNotMatch(row(el, "Coming up", "Soup is on the stove"), /speaker|station/i);
});

test("resting: what a rest rests and when programming returns", async () => {
  const el = await opened();
  assert.match(row(el, "Resting", "A rest"), /Rests Sea shanties · Programming returns 4:00 PM/);
  assert.match(row(el, "Resting", "Sea shanties on Friday"), /Resting until 4:00 PM · Stays until cancelled/);
  const all = await opened({ answer: agenda({ resting: [entry("calendar:sus_2", "rest", {
    title: "Back to normal", state: "resting", detail: "back_to_normal",
    starts_at: "2037-05-08T13:00:00-05:00", ends_at: "2037-05-09T08:00:00-05:00",
    expires_at: "2037-05-09T08:00:00-05:00", rests: null })] }) });
  const r = row(all, "Resting", "Back to normal");
  assert.match(r, /Programming returns Sat May 9, 8:00 AM/);
  assert.doesNotMatch(r, /Rests /);
  assert.match(r, /^Back to normal Rest /, "a named rest keeps its kind");
  // a date and a time each hold together when a phone wraps the line
  assert.ok(card(all).includes("Sat\u00a0May\u00a09, 8:00\u00a0AM"), "the date or the time can break in two");
});

test("recently: what happened in plain words, a miss with its reason, never a raw state word", async () => {
  const el = await opened();
  assert.match(row(el, "Recently", "Tin Whistle Morning"), /Played · Was due 9:00 AM/);
  assert.match(row(el, "Recently", "Night Ferry"), /Did not play: the radio was off · Was due/);
  const more = await opened({ answer: agenda({ recent: [
    entry("calendar:one_4", "scheduled_song", { title: "Kettle Song", state: "missed",
      detail: "expired (some_new_reason)", starts_at: "2037-05-08T10:00:00-05:00" }),
    entry("announcements:a2", "announcement", { title: "Doors open at noon", state: "missed",
      detail: "expired (late_window_passed)", starts_at: "2037-05-08T12:00:00-05:00" }),
    entry("announcements:a3", "announcement", { title: "Tea is poured", state: "done", detail: "spent",
      starts_at: "2037-05-08T11:00:00-05:00" }),
    entry("calendar:one_5", "scheduled_song", { title: "Gull Road", state: "cancelled", detail: "pending",
      starts_at: "2037-05-08T13:00:00-05:00" }),
    entry("calendar:pol_9", "standing", { title: "Brass bands", state: "done", detail: "ended",
      expires_at: "2037-05-08T12:00:00-05:00" })] }) });
  assert.match(row(more, "Recently", "Kettle Song"), /Did not play · Was due 10:00 AM/);
  assert.match(row(more, "Recently", "Doors open at noon"), /Did not air · Was due 12:00 PM/);
  assert.match(row(more, "Recently", "Tea is poured"), /Aired · Was due 11:00 AM/);
  assert.match(row(more, "Recently", "Gull Road"), /Cancelled · Was due 1:00 PM/);
  assert.match(row(more, "Recently", "Brass bands"), /Ended · 12:00 PM/);
  for (const raw of ["some_new_reason", "late_window_passed", "expired", "spent", "pending", "station_off",
                     "projected", "suspended", "coming_up", "on_now", "all_stations", "undefined", "null"]) {
    assert.ok(!card(more).includes(raw) && !card(el).includes(raw), `the raw word ${raw} is on the card`);
  }
});

test("a standing entry that is held back on now says why, in a person's words", async () => {
  const held = (detail) => agenda({ on_now: [Object.assign(clone(STANDING), { detail })] });
  const say = async (detail) => row(await opened({ answer: held(detail) }), "On now", "Copper Lantern on weekday");
  assert.match(await say("shadowed_by"), /Waiting behind other programming right now/);
  assert.match(await say("capacity_deferred"), /Waiting for room in the line-up/);
  assert.match(await say("station_off"), /The radio is off/);
  assert.match(await say("pool_exhausted"), /Nothing left to play for it right now/);
  const unknown = await say("some_future_word");
  assert.doesNotMatch(unknown, /some_future_word|Waiting/);
  // an announcement already in line says so
  const el = await opened({ answer: agenda({ on_now: [Object.assign(clone(ANNOUNCE),
    { state: "on_now", detail: "committed:queued", starts_at: "2037-05-08T13:58:00-05:00",
      expires_at: "2037-05-08T14:38:00-05:00", note: null })] }) });
  assert.match(row(el, "On now", "Soup is on the stove"), /Due 1:58 PM · In line to air · Not after 2:38 PM/);
});

test("problems are shown plainly, under their own heading", async () => {
  const el = await opened();
  const trouble = rows(el, "Needs attention");
  assert.equal(trouble.length, 1);
  assert.match(trouble[0], /Announcement/);
  assert.match(trouble[0], /Needs a start time/);
  const other = await opened({ answer: agenda({ problems: [entry("calendar:?", "standing", {
    state: "problem", detail: "unreadable entry" })] }) });
  assert.match(rows(other, "Needs attention")[0], /Standing programming This entry could not be read\./);
  assert.ok(!card(other).includes("Nothing is planned"), "a problem is not an empty agenda");
});

// ===========================================================================
// 2. THE HONEST STATES
// ===========================================================================
test("no house clock: the card says it is waiting for one, and lists nothing", async () => {
  const el = await opened({ answer: { ok: false, reason: "no_station_clock",
                                      message: "Waiting for the house clock." } });
  assert.equal(q(el, ".ag-card").textContent, "What's planned Waiting for the house clock.");
  assert.equal(qa(el, ".ag-list").length, 0);
});

test("a part that could not be read is named, and never drawn as an empty list", async () => {
  const el = await opened({ answer: agenda({ on_now: [MIX] }, { calendar: "unreadable" }) });
  assert.match(card(el), /Scheduled songs, standing programming and rests could not be read/);
  assert.equal(rows(el, "On now").length, 1, "what could be read is still shown");
  for (const [source, words] of [["announcements", /Announcements could not be read/],
                                 ["calendar", /Scheduled songs, standing programming and rests could not be read/],
                                 ["mix", /Temporary mixes and lined-up requests could not be read/]]) {
    const blank = await opened({ answer: agenda({}, { [source]: "unreadable" }) });
    assert.match(card(blank), words, source);
    assert.ok(!card(blank).includes("Nothing is planned"), `${source} unreadable read as nothing planned`);
    assert.equal(qa(blank, ".ag-warn").length, 1);
  }
});

test("a part that is switched off is not reported as missing", async () => {
  const el = await opened({ answer: agenda({ on_now: [MIX] }, { calendar: "off", announcements: "off" }) });
  assert.equal(qa(el, ".ag-warn").length, 0);
  assert.doesNotMatch(q(el, ".ag-card").textContent, /standing|could not|\boff\b|Announcements/i);
  const empty = await opened({ answer: agenda({}, { calendar: "off" }) });
  assert.equal(q(empty, ".ag-card").textContent, "What's planned Nothing is planned right now.");
});

test("an empty agenda is one calm sentence, not four empty headings", async () => {
  const el = await opened({ answer: agenda() });
  assert.equal(q(el, ".ag-card").textContent, "What's planned Nothing is planned right now.");
  assert.equal(qa(el, ".ag-list").length, 0);
  assert.ok(!card(el).includes("qhead"));
  // and a list with nothing in it has no heading among the ones that have
  const some = await opened({ answer: agenda({ coming_up: [SONG] }) });
  assert.deepEqual([...card(some).matchAll(/class="qhead">([^<]*)</g)].map((m) => m[1]), ["Coming up"]);
});

test("an older service (the command errors): no card at all, and the rest of Station is there", async () => {
  const err = Object.assign(new Error("Not Found"), { code: "backend_error" });
  const el = await opened({ answer: err });
  assert.equal(qa(el, ".ag-card").length, 0);
  assert.ok(!page(el).includes("What's planned"));
  assert.equal(qa(el, ".prog-card").length, 1);
  assert.equal(qa(el, ".rl-card").length, 1);
  assert.deepEqual(unhandled, [], "the refusal escaped as an unhandled rejection");
});

test("no card before the first answer, nor for an answer that is not an agenda", async () => {
  const waiting = mount({ answer: NEVER });
  await settle();
  assert.equal(qa(waiting, ".ag-card").length, 0, "a card was drawn before anything was read");
  for (const odd of [{ ok: true }, { ok: false, reason: "something_else" }, null, { ok: true, on_now: [] }]) {
    const el = await opened({ answer: odd });
    assert.equal(qa(el, ".ag-card").length, 0, JSON.stringify(odd));
  }
});

// ===========================================================================
// 3. THE WIRE: one read, no writes
// ===========================================================================
test("opening Station reads the agenda exactly once, with no arguments, and nothing else", async () => {
  const el = await opened();
  assert.deepEqual(el.calls, [{ ws: TYPE, msg: { type: TYPE } }]);
  // arriving from another screen through the nav is the same single read
  const nav = await opened({ view: "onair" });
  assert.equal(reads(nav).length, 0, "the agenda was read on a screen that does not show it");
  press(qa(nav, "[data-view]").find((b) => b.dataset.view === "station"));
  await settle();
  assert.equal(reads(nav).length, 1);
  assert.equal(qa(nav, ".ag-card").length, 1);
});

test("a plain re-render fetches nothing; the answer is read again only once it has aged", async () => {
  const el = await opened();
  const shown = page(el);
  for (let i = 0; i < 5; i++) rerender(el);
  await settle();
  assert.equal(reads(el).length, 1, "a render read the agenda again");
  // the kept tree: the same answer makes the same markup, so nothing is rebuilt
  assert.equal(page(el), shown, "the same answer drew different markup");
  el._render(); el._render();
  assert.equal(reads(el).length, 1);
  clock = NOW + 29000; rerender(el); await settle();
  assert.equal(reads(el).length, 1, "read again before it had aged");
  clock = NOW + 31000; rerender(el); await settle();
  assert.equal(reads(el).length, 2, "an aged answer was not read again");
  rerender(el); await settle();
  assert.equal(reads(el).length, 2);
  // ...and the same answer, read again later, still draws the same card
  assert.equal(card(el), shown.slice(shown.indexOf('<section class="card ag-card"')).slice(0, card(el).length));
});

test("a read that never answers is not asked twice, and a failed one waits its turn", async () => {
  const el = mount({ answer: NEVER });
  for (let i = 0; i < 4; i++) rerender(el);
  clock = NOW + 120000; rerender(el);
  assert.equal(reads(el).length, 1, "a second read was started while one was out");
  const bad = await opened({ answer: new Error("backend down") });
  for (let i = 0; i < 4; i++) rerender(bad);
  await settle();
  assert.equal(reads(bad).length, 1, "a failed read was retried on every update");
});

test("nothing offered, nothing drawn; and reading never writes or calls a service", async () => {
  // an agenda that offers no action and has nothing standing on: no control at all
  const plain = await opened({ answer: agenda({ on_now: [MIX, REQUEST], coming_up: [ANNOUNCE, SONG, SEASON],
    resting: [RESTED, REST], recent: [PLAYED, MISSED], problems: [BROKEN] }) });
  for (const control of ["<button", "<input", "<select", "<a ", "data-goto", " id=", "onclick", "href"]) {
    assert.ok(!card(plain).includes(control), `the card carries ${control}`);
  }
  // with standing programming on, the one control is Back to normal -- never a link or a field
  const el = await opened();
  const c = card(el);
  for (const control of ["<input", "<select", "<a ", "data-goto", "onclick", "href"]) {
    assert.ok(!c.includes(control), `the card carries ${control}`);
  }
  assert.deepEqual([...c.matchAll(/<button[^>]*>([^<]*)</g)].map((m) => m[1]), ["Back to normal"]);
  for (let i = 0; i < 3; i++) rerender(el);
  clock = NOW + 31000; rerender(el); await settle();
  assert.deepEqual(el.calls.filter((x) => x.svc), [], "a service was called");
  // an aged screen re-reads its other documents too; every one is a read
  const READS = [TYPE, "parlorwave_radio/readiness", "parlorwave_radio/station_settings",
                 "parlorwave_radio/announcements", "parlorwave_radio/station_dial",
                 "parlorwave_radio/station_live", "parlorwave_radio/mix_status"];
  assert.deepEqual(el.calls.map((x) => x.ws).filter((t) => !READS.includes(t)), [], "something else was sent");
  assert.ok(reads(el).every((x) => Object.keys(x.msg).length === 1), "the read carried arguments");
});

test("viewing is for everyone: a non-administrator sees the same card", async () => {
  const el = mount();
  el._hass.user = { is_admin: false, name: "A listener" };
  await settle(); rerender(el);
  assert.equal(qa(el, ".ag-row").length, 11);
});

// ===========================================================================
// 4. ESCAPING
// ===========================================================================
test("every string from the answer is escaped", async () => {
  const EVIL = '<img src=x onerror="alert(1)">';
  const evil = (over = {}) => entry("calendar:<b>", "scheduled_song", Object.assign({
    title: `T ${EVIL}`, said: `S ${EVIL}`, note: `N ${EVIL}`, detail: `expired (${EVIL})`,
    starts_at: `2037-05-08T18:00:00-05:00${EVIL}`, expires_at: EVIL, scope: { queue_id: EVIL },
    rests: EVIL }, over));
  const el = await opened({ answer: Object.assign(agenda({
    on_now: [evil({ kind: "standing", detail: EVIL }), evil({ kind: "temporary" }), evil({ kind: EVIL })],
    coming_up: [evil(), evil({ kind: "announcement" }), evil({ kind: "rest" })],
    resting: [evil({ kind: "rest", state: "resting" }), evil({ kind: "standing", resting_until: EVIL })],
    recent: [evil({ state: "missed" }), evil({ state: "done" }), evil({ state: EVIL })],
    problems: [evil({ kind: "announcement", detail: `invalid (${EVIL})` }), evil({ state: "problem" })],
  }, { calendar: EVIL }), { now: EVIL }),
    seed: { _liveTargets: { at: NOW, data: { ok: true, targets: [{ queue_id: EVIL, name: `Room ${EVIL}` }] } } } });
  const c = card(el);
  assert.equal(qa(el, ".ag-row").length, 13);
  assert.ok(!/<img/i.test(c), "an image element from the answer is in the markup");
  assert.ok(!c.includes("onerror=\"alert"), "an attribute from the answer is in the markup");
  assert.ok(c.includes("T &lt;img src=x onerror=&quot;alert(1)&quot;&gt;"), "the title is not shown as text");
  assert.ok(c.includes("S &lt;img") && c.includes("N &lt;img") && c.includes("On Room &lt;img"));
  // a word that happens to name an object's own plumbing is not looked up into the page
  const odd = await opened({ answer: agenda({
    on_now: [entry("calendar:p", "standing", { title: "Brass bands", state: "on_now", detail: "constructor" }),
             entry("calendar:q", "toString", { title: "Reed organ", state: "on_now" })],
    recent: [entry("calendar:r", "scheduled_song", { title: "Gull Road", state: "missed",
                                                     detail: "expired (constructor)" })],
    problems: [entry("announcements:s", "announcement", { state: "problem", detail: "invalid (constructor)" })] }) });
  assert.ok(!/function|native code|\[object/.test(card(odd)), "a built-in leaked onto the card");
  assert.match(row(odd, "Recently", "Gull Road"), /Did not play$/);
  assert.match(row(odd, "On now", "Reed organ"), /Programming$/);
  assert.match(rows(odd, "Needs attention")[0], /Can't air/);
  // the only elements in the card are the panel's own
  const tags = new Set([...c.matchAll(/<([a-zA-Z][\w-]*)/g)].map((m) => m[1].toLowerCase()));
  for (const t of tags) {
    assert.ok(["section", "h2", "div", "span", "svg", "path", "circle", "rect", "button"].includes(t), `<${t}> in the card`);
  }
  // ...and so are a row's name on its buttons, its id, and the service's own sentence
  const acted = await opened({ act: { ok: false, reason: "refused", stored: false, message: `M ${EVIL}` },
    answer: agenda({ on_now: [evil({ kind: "temporary", actions: [{ action: "rest", admin: false, confirm: false }] })] }) });
  assert.ok(card(acted).includes('aria-label="Rest tonight: T &lt;img src=x onerror=&quot;alert(1)&quot;&gt;"'));
  assert.ok(card(acted).includes('data-ag-id="calendar:&lt;b&gt;"'));
  press(q(acted, "[data-ag-act]"));
  await settle();
  assert.equal(sent(acted)[0].entry_id, "calendar:<b>", "the id was not sent as it came");
  assert.ok(card(acted).includes("M &lt;img src=x") && !/<img/i.test(card(acted)), "the sentence is not shown as text");
});

// ===========================================================================
// 5. THE CONTROLS: Rest tonight, Resume, Cancel, Back to normal
// ===========================================================================
const offer = (action, admin = false, confirm = false) => ({ action, admin, confirm });
const withActions = (e, actions, more = {}) => Object.assign(clone(e), { actions }, more);
// The same invented afternoon, as a service that offers actions sends it.
const STANDING_A = withActions(STANDING, [offer("rest"), offer("cancel", true, true)], { mode: "prefer" });
const MIX_A = withActions(MIX, [offer("cancel")]);
const REQUEST_A = withActions(REQUEST, [offer("cancel")]);
const SONG_A = withActions(SONG, [offer("cancel")]);
const SEASON_A = withActions(SEASON, [offer("cancel", true, true)], { mode: "cadence" });
const RESTED_A = withActions(RESTED, [offer("resume"), offer("cancel", true, true)], { mode: "avoid" });
const REST_A = withActions(REST, [offer("resume")]);
const DAY_A = agenda({ on_now: [STANDING_A, MIX_A, REQUEST_A], coming_up: [ANNOUNCE, SONG_A, SEASON_A],
                       resting: [RESTED_A, REST_A], recent: [PLAYED, MISSED], problems: [BROKEN] });
const ADMIN = { is_admin: true, name: "An owner" };
const LISTENER = { is_admin: false, name: "A listener" };
const sent = (el) => el.calls.filter((c) => c.ws === ACT).map((c) => c.msg);
const buttons = (el) => { const c = q(el, ".ag-card"); if (!c) return [];
  const end = c._at + c.outerHTML.length;
  return qa(el, "button").filter((b) => b._at > c._at && b._at < end); };
const named = (el, name) => buttons(el).filter((b) => (b.attrs["aria-label"] || b.textContent) === name);
const btn = (el, name) => { const f = named(el, name);
  assert.equal(f.length, 1, `expected one button named "${name}", found ${f.length}`); return f[0]; };
const names = (el) => buttons(el).map((b) => b.attrs["aria-label"] || b.textContent);
const msg = (el) => q(el, ".ag-msg");
const STORED = { ok: true, reason: null, stored: true, message: "Done. Copper Lantern rests until tonight." };

test("a button is drawn for each action the agenda offers on a row, and none where it offers none", async () => {
  const el = await opened({ answer: DAY_A, user: ADMIN });
  assert.deepEqual(names(el), [
    "Rest tonight: Copper Lantern", "Cancel: Copper Lantern", "Cancel: more harbour folk",
    "Cancel: Paper Boats - Copper Lantern", "Cancel: Paper Boats", "Cancel: Lantern Festival songs",
    "Resume: Sea shanties", "Cancel: Sea shanties", "End rest: A rest", "Back to normal"]);
  assert.deepEqual(buttons(el).map((b) => b.textContent), ["Rest tonight", "Cancel", "Cancel", "Cancel",
    "Cancel", "Cancel", "Resume", "Cancel", "End rest", "Back to normal"]);
  // the buttons sit inside their own row, after its text
  assert.match(row(el, "On now", "Copper Lantern on weekday"), /Every station Rest tonight Cancel$/);
  assert.match(row(el, "Resting", "A rest"), /Programming returns 4:00 PM End rest$/);
  // rows the agenda offers nothing on: no button (an older service offers nothing anywhere)
  for (const title of ["Soup is on the stove", "Tin Whistle Morning", "Night Ferry"]) {
    assert.ok(!names(el).some((n) => n.includes(title)), `a button on ${title}`);
  }
  const old = await opened({ user: ADMIN });
  assert.equal(qa(old, "[data-ag-act]").length, 0, "buttons without actions in the answer");
  assert.equal(qa(old, ".ag-acts").length, 0);
});

test("only the known actions are drawn, each once; an announcement's are Cancel and Edit only", async () => {
  const el = await opened({ user: ADMIN, answer: agenda({ coming_up: [
    withActions(ANNOUNCE, [offer("cancel"), offer("rest")]),
    withActions(SONG, [offer("cancel"), offer("cancel"), offer("delete"), offer("back_to_normal"), null,
                       "cancel", { action: 7 }, offer("edit")]),
    withActions(SEASON, "cancel"),
    Object.assign(withActions(SONG, [offer("cancel")]), { id: "", title: "Gull Road" })] }) });
  assert.deepEqual(names(el), ["Cancel: Soup is on the stove", "Cancel: Paper Boats"]);
});

test("an administrator's action is drawn for an administrator only; nobody else sees a trace of it", async () => {
  const admin = await opened({ answer: DAY_A, user: ADMIN });
  assert.equal(named(admin, "Cancel: Copper Lantern").length, 1);
  assert.equal(named(admin, "Cancel: Lantern Festival songs").length, 1);
  for (const user of [LISTENER, undefined, { name: "Somebody" }]) {
    const el = await opened({ answer: DAY_A, user });
    assert.deepEqual(names(el), ["Rest tonight: Copper Lantern", "Cancel: more harbour folk",
      "Cancel: Paper Boats - Copper Lantern", "Cancel: Paper Boats", "Resume: Sea shanties",
      "End rest: A rest", "Back to normal"], JSON.stringify(user || null));
    assert.ok(buttons(el).every((b) => !b.disabled), "an action is drawn disabled");
    assert.doesNotMatch(q(el, ".ag-card").textContent, /administrator/i);
    assert.equal(qa(el, ".ag-row").length, 11, "a row is missing");
  }
});

test("every control is a real button whose name says what it does to which row", async () => {
  const el = await opened({ answer: DAY_A, user: ADMIN });
  const c = card(el);
  assert.ok(!/<a |role="button"|onclick/.test(c), "something other than a button is pressable");
  for (const b of qa(el, "[data-ag-act]")) {
    assert.equal(b.tagName, "BUTTON");
    assert.match(b.attrs["aria-label"], /^(Rest tonight|Resume|End rest|Cancel): \S/);
    assert.ok(b.attrs["aria-label"].startsWith(`${b.textContent}: `), "the name does not start with what is shown");
  }
  assert.equal(q(el, "#ag-normal").tagName, "BUTTON");
  assert.equal(q(el, "#ag-normal").textContent, "Back to normal");
  // a row with no title is named by its kind
  const bare = await opened({ answer: agenda({ on_now: [withActions(MIX, [offer("cancel")], { title: "" })] }) });
  assert.deepEqual(names(bare), ["Cancel: Temporary mix"]);
  // narrow screens: the buttons wrap under the row's text
  const css = root(el).innerHTML.split("</style>")[0];
  assert.match(css, /\.ag-acts \{ display:flex; flex-wrap:wrap;/);
  assert.match(css, /\.ag-acts button, \.ag-ask button, \.ag-foot button \{ max-width:100%; white-space:normal; \}/);
  assert.ok(!css.includes("\u0060"), "a backtick in the stylesheet");
});

test("each action sends exactly one message, with the entry's own id", async () => {
  const el = await opened({ answer: DAY_A, user: ADMIN, act: STORED });
  press(btn(el, "Rest tonight: Copper Lantern")); await settle();
  press(btn(el, "Resume: Sea shanties")); await settle();
  press(btn(el, "End rest: A rest")); await settle();
  press(btn(el, "Back to normal")); await settle();
  assert.deepEqual(sent(el), [
    { type: ACT, entry_id: "calendar:pol_1", action: "rest" },
    { type: ACT, entry_id: "calendar:pol_3", action: "resume" },
    { type: ACT, entry_id: "calendar:sus_1", action: "resume" },
    { type: ACT, entry_id: "*", action: "back_to_normal" }]);
  assert.deepEqual(el.calls.filter((x) => x.svc), [], "a service was called");
});

test("an answer is said in the card, politely, and the agenda is read again", async () => {
  let acted = false;
  const after = agenda({ resting: [Object.assign(clone(STANDING_A), { state: "resting",
    resting_until: "2037-05-08T23:59:00-05:00", actions: [offer("resume")] })] });
  const el = await opened({ user: LISTENER, answer: () => (acted ? after : DAY_A),
    act: () => { acted = true; return STORED; } });
  assert.equal(msg(el), null, "a message before anything was pressed");
  press(btn(el, "Rest tonight: Copper Lantern"));
  await settle();
  const m = msg(el);
  assert.ok(m, "the answer was not said");
  assert.equal(m.textContent.replace(/\s*\u00d7$/, ""), "Done. Copper Lantern rests until tonight.");
  assert.equal(m.attrs.role, "status");
  assert.equal(m.attrs["aria-live"], "polite");
  assert.ok(m.classList.contains("ok") && !m.classList.contains("warn") && !m.classList.contains("err"));
  assert.equal(reads(el).length, 2, "the agenda was not read again");
  assert.deepEqual(names(el), ["Dismiss this message", "Resume: Copper Lantern"]);
  assert.match(row(el, "Resting", "Copper Lantern on weekday"), /Resting until 11:59 PM/);
  assert.equal(el._notice, null, "the panel's banner was used as well");
  // it can be dismissed, and nothing is sent or read for that
  press(q(el, "#ag-said-close"));
  assert.equal(msg(el), null);
  assert.equal(sent(el).length, 1);
  assert.equal(reads(el).length, 2);
});

test("while a call is out the buttons cannot be pressed, and a second press sends nothing", async () => {
  let answer;
  const held = new Promise((r) => { answer = r; });
  const el = await opened({ answer: DAY_A, user: ADMIN, act: () => held });
  const rest = btn(el, "Rest tonight: Copper Lantern");
  press(rest);
  fire(rest, "click"); fire(rest, "click");               // a double press on the button as it was
  assert.equal(sent(el).length, 1, "a double press sent twice");
  // the row's own buttons are disabled -- and, one call at a time, so is every other control
  assert.ok(btn(el, "Rest tonight: Copper Lantern").disabled);
  assert.ok(btn(el, "Cancel: Copper Lantern").disabled);
  assert.ok(buttons(el).every((b) => b.disabled), `still pressable: ${names(el).filter((_, i) => !buttons(el)[i].disabled)}`);
  // even a press that got past the disabled state sends nothing
  for (const b of buttons(el)) fire(b, "click");
  for (let i = 0; i < 3; i++) rerender(el);
  await settle();
  assert.equal(sent(el).length, 1, "something was sent while a call was out");
  assert.equal(q(el, ".ag-ask"), null, "a question was opened while a call was out");
  answer(clone(STORED));
  await settle();
  assert.ok(buttons(el).every((b) => !b.disabled), "the buttons stayed disabled after the answer");
  press(btn(el, "Rest tonight: Copper Lantern"));
  assert.equal(sent(el).length, 2, "the next press, after the answer, was not sent");
});

const PROPOSAL = { ok: true, reason: null, stored: false, proposal: true,
  message: "Cancel Copper Lantern on weekday afternoons for good. Nothing changes until it is confirmed." };
const propose = (m) => (m.confirm ? { ok: true, reason: null, stored: true, message: "Copper Lantern is cancelled." }
  : PROPOSAL);

test("an action that needs confirming: the read-back with Confirm and Keep it, and Confirm sends confirm", async () => {
  const el = await opened({ answer: DAY_A, user: ADMIN, act: propose });
  press(btn(el, "Cancel: Copper Lantern"));
  await settle();
  assert.deepEqual(sent(el), [{ type: ACT, entry_id: "calendar:pol_1", action: "cancel" }]);
  const ask = q(el, ".ag-ask");
  assert.ok(ask, "the proposal was not shown");
  assert.equal(ask.textContent, `${PROPOSAL.message} Confirm Keep it`);
  assert.equal(ask.attrs.role, "group");
  assert.equal(ask.attrs["aria-label"], "Confirm: Copper Lantern");
  // it is drawn in its own row, in place of that row's buttons
  assert.match(row(el, "On now", "Copper Lantern on weekday"), /Nothing changes until it is confirmed\. Confirm Keep it$/);
  assert.equal(named(el, "Rest tonight: Copper Lantern").length, 0);
  assert.equal(msg(el), null, "a proposal was said as if it were done");
  assert.equal(reads(el).length, 1, "the agenda was read again for a proposal");
  for (let i = 0; i < 3; i++) rerender(el);
  await settle();
  assert.equal(sent(el).length, 1, "the proposal confirmed itself");
  press(btn(el, "Confirm: Copper Lantern"));
  await settle();
  assert.deepEqual(sent(el), [{ type: ACT, entry_id: "calendar:pol_1", action: "cancel" },
                              { type: ACT, entry_id: "calendar:pol_1", action: "cancel", confirm: true }]);
  assert.equal(q(el, ".ag-ask"), null);
  assert.equal(msg(el).textContent.replace(/\s*\u00d7$/, ""), "Copper Lantern is cancelled.");
  assert.equal(reads(el).length, 2);
});

test("Keep it drops the proposal and sends nothing", async () => {
  const el = await opened({ answer: DAY_A, user: ADMIN, act: propose });
  press(btn(el, "Cancel: Copper Lantern"));
  await settle();
  press(btn(el, "Keep it: Copper Lantern"));
  await settle();
  assert.equal(sent(el).length, 1, "Keep it sent something");
  assert.equal(q(el, ".ag-ask"), null);
  assert.equal(msg(el), null);
  assert.equal(reads(el).length, 1);
  assert.equal(named(el, "Cancel: Copper Lantern").length, 1, "the row's buttons did not come back");
  assert.equal(named(el, "Rest tonight: Copper Lantern").length, 1);
});

test("one question at a time: a second proposal replaces the first, and belongs to its own row", async () => {
  const el = await opened({ answer: DAY_A, user: ADMIN,
    act: (m) => Object.assign(clone(PROPOSAL), { message: `About ${m.entry_id}. Nothing changes until it is confirmed.` }) });
  press(btn(el, "Cancel: Copper Lantern"));
  await settle();
  press(btn(el, "Cancel: Lantern Festival songs"));
  await settle();
  assert.equal(qa(el, ".ag-ask").length, 1);
  assert.match(row(el, "Coming up", "Lantern Festival songs"), /About calendar:pol_2\. .* Confirm Keep it$/);
  assert.doesNotMatch(row(el, "On now", "Copper Lantern on weekday"), /Confirm|Keep it/);
  assert.equal(named(el, "Cancel: Copper Lantern").length, 1, "the first row did not get its buttons back");
  // the card's own question gives way the same
  press(btn(el, "Cancel: more harbour folk"));
  assert.equal(qa(el, ".ag-ask").length, 1);
  assert.equal(q(el, ".ag-ask").attrs["aria-label"], "Cancel: more harbour folk");
  press(btn(el, "Cancel it: more harbour folk"));
  await settle();
  assert.deepEqual(sent(el).map((m) => [m.entry_id, m.confirm === true]),
    [["calendar:pol_1", false], ["calendar:pol_2", false], [`mix:${DEN}/p1`, false]]);
  // a question whose row has gone from the agenda goes with it
  const gone = await opened({ answer: DAY_A, user: ADMIN, act: PROPOSAL });
  press(btn(gone, "Cancel: Copper Lantern"));
  await settle();
  gone._hass.callWS = hassFor(gone.calls, { [TYPE]: agenda({ on_now: [MIX_A] }) }).callWS;
  clock = NOW + 31000; rerender(gone); await settle();
  assert.equal(q(gone, ".ag-ask"), null, "a question outlived its row");
  assert.equal(sent(gone).length, 1);
});

test("a plain cancel is asked about once in the card itself, and only Cancel it sends", async () => {
  assert.equal(typeof globalThis.confirm, "undefined", "a browser confirm() would have thrown here");
  for (const [name, id] of [["more harbour folk", `mix:${DEN}/p1`], ["Paper Boats", "calendar:one_1"],
                            ["Paper Boats - Copper Lantern", `mix:${DEN}/r1`]]) {
    const el = await opened({ answer: DAY_A, user: LISTENER,
      act: { ok: true, reason: null, stored: true, message: "Cancelled." } });
    press(btn(el, `Cancel: ${name}`));
    await settle();
    assert.equal(sent(el).length, 0, "the first press sent the cancel");
    const ask = q(el, ".ag-ask");
    assert.equal(ask.textContent, "Cancel this? Cancel it Keep it");
    assert.equal(ask.attrs["aria-label"], `Cancel: ${name}`);
    press(btn(el, `Keep it: ${name}`));
    await settle();
    assert.equal(sent(el).length, 0, "Keep it sent something");
    assert.equal(q(el, ".ag-ask"), null);
    press(btn(el, `Cancel: ${name}`));
    press(btn(el, `Cancel it: ${name}`));
    await settle();
    assert.deepEqual(sent(el), [{ type: ACT, entry_id: id, action: "cancel" }], name);
    assert.equal(msg(el).textContent.replace(/\s*\u00d7$/, ""), "Cancelled.");
    assert.equal(reads(el).length, 2);
  }
});

test("a refusal is the service's own sentence, as a warning; the agenda is read again and nothing breaks", async () => {
  const refusal = { ok: false, reason: "not_allowed", stored: false,
    message: "Only an administrator can end that rest. Nothing changed." };
  const el = await opened({ answer: DAY_A, user: LISTENER, act: refusal });
  press(btn(el, "End rest: A rest"));
  await settle();
  const m = msg(el);
  assert.equal(m.textContent.replace(/\s*\u00d7$/, ""), refusal.message);
  assert.ok(m.classList.contains("notice") && m.classList.contains("warn") && !m.classList.contains("err"));
  assert.equal(m.attrs["aria-live"], "polite");
  assert.ok(!card(el).includes("not_allowed"), "the raw reason is on the card");
  assert.equal(reads(el).length, 2, "the agenda was not read again after a refusal");
  assert.equal(qa(el, ".ag-row").length, 11, "the card lost its rows");
  assert.ok(buttons(el).every((b) => !b.disabled));
  assert.equal(el._notice, null);
  assert.deepEqual(unhandled, []);
  // the next answer takes its place
  el._hass.callWS = hassFor(el.calls, { [TYPE]: DAY_A, [ACT]: STORED }).callWS;
  press(btn(el, "Rest tonight: Copper Lantern"));
  await settle();
  assert.equal(qa(el, ".ag-msg").length, 1);
  assert.equal(msg(el).textContent.replace(/\s*\u00d7$/, ""), STORED.message);
  // a refusal with no sentence still says something plain
  const mute = await opened({ answer: DAY_A, act: { ok: false, reason: "x", stored: false, message: "" } });
  press(btn(mute, "Rest tonight: Copper Lantern"));
  await settle();
  assert.equal(msg(mute).textContent.replace(/\s*\u00d7$/, ""), "That was not changed.");
});

test("a call that fails says one plain sentence and gives the buttons back", async () => {
  for (const failure of [new Error("Connection lost"), Object.assign(new Error("Unauthorized"), { code: "unauthorized" })]) {
    const el = await opened({ answer: DAY_A, user: ADMIN, act: failure });
    press(btn(el, "Rest tonight: Copper Lantern"));
    await settle();
    assert.equal(msg(el).textContent.replace(/\s*\u00d7$/, ""), "That didn't go through. Nothing changed.");
    assert.equal(msg(el).attrs.role, "status");
    assert.ok(!card(el).includes("Connection lost") && !card(el).includes("Unauthorized"));
    assert.equal(qa(el, ".ag-row").length, 11, "the card lost its rows");
    assert.ok(buttons(el).every((b) => !b.disabled), "the buttons stayed disabled");
    assert.equal(sent(el).length, 1, "the call was retried by itself");
    assert.equal(el._notice, null);
    press(btn(el, "Rest tonight: Copper Lantern"));
    await settle();
    assert.equal(sent(el).length, 2, "the buttons could not be used again");
  }
  assert.deepEqual(unhandled, [], "the failure escaped as an unhandled rejection");
});

test("Back to normal is offered only while standing programming is on, and says what it does", async () => {
  const el = await opened();                       // the plain day: no actions offered, one standing entry on
  assert.equal(qa(el, "#ag-normal").length, 1);
  assert.match(q(el, ".ag-foot").textContent, /^Back to normal Rests standing programming until tonight\.$/);
  assert.ok(!("title" in q(el, "#ag-normal").attrs), "a tooltip");
  for (const [why, a] of [
    ["standing only coming up or resting", agenda({ coming_up: [SEASON_A], resting: [RESTED_A, REST_A] })],
    ["a temporary mix and a request", agenda({ on_now: [MIX_A, REQUEST_A] })],
    ["a rest on now", agenda({ on_now: [Object.assign(clone(REST_A), { state: "on_now" })] })],
    ["standing among the problems", agenda({ problems: [Object.assign(clone(STANDING_A), { state: "problem" })] })],
    ["nothing", agenda()]]) {
    const none = await opened({ answer: a, user: ADMIN });
    assert.equal(qa(none, "#ag-normal").length, 0, why);
    assert.ok(!card(none).includes("Back to normal"), why);
  }
  // for everyone, administrator or not
  assert.equal(qa(await opened({ answer: DAY_A, user: LISTENER }), "#ag-normal").length, 1);
  // if the service wants it confirmed, it is: the same round trip, with "*"
  const asked = await opened({ answer: DAY_A, user: LISTENER, act: (m) => (m.confirm ? STORED
    : { ok: true, stored: false, proposal: true,
        message: "Everything standing rests until tonight. Nothing changes until it is confirmed." }) });
  press(btn(asked, "Back to normal"));
  await settle();
  assert.match(q(asked, ".ag-foot").textContent, /^Everything standing rests until tonight\. .* Confirm Keep it$/);
  press(btn(asked, "Confirm: standing programming"));
  await settle();
  assert.deepEqual(sent(asked), [{ type: ACT, entry_id: "*", action: "back_to_normal" },
                                 { type: ACT, entry_id: "*", action: "back_to_normal", confirm: true }]);
  assert.equal(qa(asked, "#ag-normal").length, 1);
});

test("a read already out when an action is answered is followed by one more", async () => {
  let release;
  let n = 0;
  const el = await opened({ answer: () => { n += 1; return n === 2 ? new Promise((r) => { release = r; }) : DAY_A; },
                            user: LISTENER, act: STORED });
  clock = NOW + 31000; rerender(el);                 // the aged read goes out and does not answer yet
  assert.equal(reads(el).length, 2);
  press(btn(el, "Rest tonight: Copper Lantern"));
  await settle();
  assert.equal(reads(el).length, 2, "a second read was started beside the one that is out");
  release(clone(DAY_A));                             // ...it lands, from before the change
  await settle();
  assert.equal(reads(el).length, 3, "the read after the answer was dropped");
  await settle();
  assert.equal(reads(el).length, 3);
});


// ===========================================================================
// 6. SLICE 3: names, aired times, waiting questions, notices
// ===========================================================================
const MIXCMD = "parlorwave_radio/mix";
const said = (el) => el.calls.filter((c) => c.ws === MIXCMD).map((c) => c.msg);
const ASKED = { door: "panel", kind: "standing_edit",
  question: "I'd change the standing Copper Lantern to weekday afternoons from 2 PM to 5 PM. Nothing changes yet. Shall I make that change?",
  choices: [{ label: "Yes", say: "yes" }, { label: "No", say: "no" }],
  expires_at: "2037-05-08T14:05:00-05:00" };
const withPending = (pending, base = DAY) => Object.assign(clone(base), { pending });

test("a scoped row says the speaker's own name from the agenda, never its id", async () => {
  const song = Object.assign(clone(SONG), { scope: { queue_id: KITCHEN, name: "Sunroom" } });
  const el = await opened({ answer: agenda({ coming_up: [song] }) });
  assert.match(row(el, "Coming up", "Paper Boats by"), /On Sunroom/);
  assert.ok(!card(el).includes("media_player."), "a raw speaker id is on the card");
  const blank = Object.assign(clone(SONG), { scope: { queue_id: KITCHEN, name: "  " } });
  assert.match(row(await opened({ answer: agenda({ coming_up: [blank] }) }), "Coming up", "Paper Boats by"),
               /One speaker only/);
});

test("a finished entry says when it actually aired, beside when it was due", async () => {
  const played = Object.assign(clone(PLAYED), { aired_at: "2037-05-08T09:01:40-05:00" });
  const tea = entry("announcements:a3", "announcement", { title: "Tea is poured", state: "done",
    detail: "spent", starts_at: "2037-05-08T11:00:00-05:00", aired_at: "2037-05-08T11:02:00-05:00" });
  const el = await opened({ answer: agenda({ recent: [played, tea] }) });
  assert.match(row(el, "Recently", "Tin Whistle Morning"), /Played 9:01 AM · Was due 9:00 AM/);
  assert.match(row(el, "Recently", "Tea is poured"), /Aired 11:02 AM · Was due 11:00 AM/);
});

test("an announcement asked for on the Request Line says so, and offers no button", async () => {
  const typed = entry("announcements:rl1", "announcement", { title: "Shoes off at the door", state: "on_now",
    via: "request_line", detail: "scheduled", starts_at: "2037-05-08T13:58:00-05:00",
    ends_at: "2037-05-08T14:13:00-05:00", expires_at: "2037-05-08T14:13:00-05:00",
    scope: { queue_id: DEN, name: "Den" } });
  const el = await opened({ answer: agenda({ on_now: [typed] }), user: ADMIN });
  assert.match(row(el, "On now", "Shoes off"), /Due 1:58 PM · Not after 2:13 PM · Asked for on the Request Line · On Den/);
  assert.deepEqual(names(el), []);
});

test("a question asked here is shown with its answers and how long it waits", async () => {
  const el = await opened({ answer: withPending([ASKED]) });
  const h = card(el);
  assert.ok(h.indexOf("Waiting for an answer") < h.indexOf(">On now<"), "the question is not above the lists");
  const list = rows(el, "Waiting for an answer");
  assert.equal(list.length, 1);
  assert.match(list[0], /^I'd change the standing Copper Lantern .* Shall I make that change\? Waits until 2:05 PM Yes No$/);
  assert.deepEqual(names(el).filter((n) => n.startsWith("Yes") || n.startsWith("No")),
                   [`Yes: ${ASKED.question}`, `No: ${ASKED.question}`]);
  assert.deepEqual(said(el), [], "drawing the question said something");
});

test("an answer is said to the Request Line exactly as typing it would be, once; the reply is said in the card", async () => {
  const el = await opened({ answer: withPending([ASKED]),
    more: { [MIXCMD]: { handled: true, ok: true, reply: "Changed. It's now weekday afternoons from 2 PM to 5 PM." } } });
  const before = reads(el).length;
  press(btn(el, `Yes: ${ASKED.question}`));
  assert.ok(buttons(el).every((b) => b.disabled), "the buttons stayed pressable while the call was out");
  await settle();
  assert.deepEqual(said(el), [{ type: MIXCMD, text: "yes" }]);
  assert.equal(sent(el).length, 0, "an answer went to the action command");
  assert.match(msg(el).textContent, /Changed\. It's now weekday afternoons/);
  assert.ok(msg(el).attrs.class.includes("ok"));
  assert.equal(reads(el).length, before + 1, "the agenda was not read again");
});

test("an answer to a question that has closed, or a failed call, says so plainly", async () => {
  const closed = await opened({ answer: withPending([ASKED]), more: { [MIXCMD]: { handled: false } } });
  press(btn(closed, `No: ${ASKED.question}`));
  await settle();
  assert.equal(msg(closed).textContent.trim().replace(/\s*×$/, ""), "That question had already closed, so nothing changed.");
  const failed = await opened({ answer: withPending([ASKED]), more: { [MIXCMD]: new Error("down") } });
  press(btn(failed, `Yes: ${ASKED.question}`));
  await settle();
  assert.match(msg(failed).textContent, /That didn't go through\. Nothing changed\./);
  assert.ok(buttons(failed).every((b) => !b.disabled), "the buttons were not given back");
});

test("a question asked by voice is shown, and answered where it was asked", async () => {
  const voice = Object.assign(clone(ASKED), { door: "assist_user" });
  const el = await opened({ answer: withPending([voice]) });
  assert.match(rows(el, "Waiting for an answer")[0], /Waits until 2:05 PM · Asked by voice: answer it there\.$/);
  assert.equal(qa(el, "[data-ag-say]").length, 0);
  const none = await opened({ answer: withPending([Object.assign(clone(ASKED), { question: "" })]) });
  assert.equal(rows(none, "Waiting for an answer"), null, "an empty question was drawn");
});

test("a question alone is not 'nothing planned', and its strings are escaped", async () => {
  const EV = '<img src=x onerror="alert(1)">';
  const el = await opened({ answer: withPending([Object.assign(clone(ASKED), { question: `Q ${EV}`,
    choices: [{ label: `L ${EV}`, say: "yes" }] })], agenda()) });
  assert.ok(!card(el).includes("Nothing is planned"));
  assert.ok(!/<img/i.test(card(el)) && card(el).includes("Q &lt;img src=x"));
});

const NOTICES = [
  { id: "calendar:one_3|missed|2037-05-07T23:00:00-05:00", entry: "calendar:one_3", kind: "missed",
    text: "Night Ferry didn't play at 11:00 PM: the radio was off." },
  { id: "calendar:pol_1|deferred|2037-05-08T13:00:00-05:00", entry: "calendar:pol_1", kind: "deferred",
    text: "The standing Copper Lantern is waiting for room in the line-up." }];

test("a notice is shown once above the lists, and a dismissal holds across a reload", async () => {
  const kept = new Map();
  globalThis.localStorage = { getItem: (k) => (kept.has(k) ? kept.get(k) : null),
                              setItem: (k, v) => { kept.set(k, String(v)); } };
  try {
    const answer = Object.assign(clone(DAY), { notices: clone(NOTICES) });
    const el = await opened({ answer });
    const texts = () => qa(el, ".ag-notice").map((n) => n.textContent.replace(/\s*×\s*$/, "").trim());
    assert.deepEqual(texts(), NOTICES.map((n) => n.text));
    assert.ok(card(el).indexOf("ag-notice") < card(el).indexOf(">On now<"));
    press(btn(el, `Dismiss: ${NOTICES[0].text}`));
    assert.deepEqual(texts(), [NOTICES[1].text]);
    assert.deepEqual(JSON.parse(kept.get("parlorwave_agenda_dismissed")), [NOTICES[0].id]);
    assert.equal(el.calls.filter((c) => c.ws !== TYPE).length, 0, "a dismissal called the service");
    const again = await opened({ answer });                 // a reload: the same event stays dismissed
    assert.deepEqual(qa(again, ".ag-notice").length, 1);
    const fresh = Object.assign(clone(answer), { notices: clone(NOTICES).concat([{ id: "calendar:one_3|missed|2037-05-08T23:00:00-05:00",
      entry: "calendar:one_3", kind: "missed", text: "Night Ferry didn't play at 11:00 PM." }]) });
    assert.equal(qa(await opened({ answer: fresh }), ".ag-notice").length, 2, "a new event was hidden");
  } finally {
    delete globalThis.localStorage;
  }
  // with no storage at all the notice still dismisses, for this page
  const el = await opened({ answer: Object.assign(clone(DAY), { notices: clone(NOTICES) }) });
  press(btn(el, `Dismiss: ${NOTICES[1].text}`));
  assert.equal(qa(el, ".ag-notice").length, 1);
});


// ===========================================================================
// 7. SLICE 3b: an announcement's Cancel and Edit
// ===========================================================================
const SHOES = entry("announcements:rl1", "announcement", { title: "Shoes off at the door.", state: "coming_up",
  via: "request_line", detail: "scheduled", starts_at: "2037-05-08T14:02:00-05:00",
  ends_at: "2037-05-08T14:15:00-05:00", expires_at: "2037-05-08T14:15:00-05:00",
  scope: { queue_id: DEN, name: "Den" }, actions: [offer("cancel"), offer("edit")] });
const DINNER = entry("announcements:c1", "announcement", { title: "Dinner is ready", via: "calendar",
  detail: "scheduled", starts_at: "2037-05-08T18:30:00-05:00", ends_at: "2037-05-08T19:10:00-05:00",
  expires_at: "2037-05-08T19:10:00-05:00", actions: [offer("cancel", true, true), offer("edit", true, true)] });
const field = (el) => q(el, "#ag-edit-text");

test("a Request Line announcement: anyone may cancel it or change its words", async () => {
  const el = await opened({ answer: agenda({ coming_up: [SHOES] }), user: LISTENER,
    act: { ok: true, stored: true, message: "Changed. It will say “Boots off at the door.”" } });
  assert.deepEqual(names(el), ["Cancel: Shoes off at the door.", "Edit: Shoes off at the door."]);
  press(btn(el, "Edit: Shoes off at the door."));
  assert.equal(field(el).attrs.value, "Shoes off at the door.", "the editor starts from the words as they are");
  assert.equal(field(el).attrs.maxlength, "240");
  assert.equal(field(el).attrs["aria-label"], "New words: Shoes off at the door.");
  assert.deepEqual(names(el), ["Save the words: Shoes off at the door.", "Keep it: Shoes off at the door."]);
  type(field(el), "Boots off at the door.");
  press(btn(el, "Save the words: Shoes off at the door."));
  await settle();
  assert.deepEqual(sent(el), [{ type: ACT, entry_id: "announcements:rl1", action: "edit",
                                text: "Boots off at the door." }]);
  assert.match(msg(el).textContent, /Changed\. It will say/);
});

test("Keep it, or the same words, sends nothing", async () => {
  const el = await opened({ answer: agenda({ coming_up: [SHOES] }), user: LISTENER });
  press(btn(el, "Edit: Shoes off at the door."));
  type(field(el), "Something else");
  press(btn(el, "Keep it: Shoes off at the door."));
  assert.equal(field(el), null);
  press(btn(el, "Edit: Shoes off at the door."));
  press(btn(el, "Save the words: Shoes off at the door."));
  await settle();
  assert.deepEqual(sent(el), []);
});

test("the dedicated calendar's announcement: an administrator's, read back before it is changed", async () => {
  const listener = await opened({ answer: agenda({ coming_up: [DINNER] }), user: LISTENER });
  assert.deepEqual(names(listener), [], "a listener sees no trace of an administrator's control");
  const el = await opened({ answer: agenda({ coming_up: [DINNER] }), user: ADMIN,
    act: (m) => (m.confirm ? { ok: true, stored: true, message: "Changed. It will say “Dinner is at seven”." }
      : { ok: true, stored: false, proposal: true,
          message: "I'd change the announcement at 6:30 PM in the ParlorWave Announcements calendar from “Dinner is ready” to “Dinner is at seven”. Nothing changes until it is confirmed." }) });
  press(btn(el, "Edit: Dinner is ready"));
  assert.equal(field(el).attrs.maxlength, "500");
  type(field(el), "Dinner is at seven");
  press(btn(el, "Save the words: Dinner is ready"));
  await settle();
  assert.match(q(el, ".ag-ask").textContent, /from “Dinner is ready” to “Dinner is at seven”/);
  press(btn(el, "Confirm: Dinner is ready"));
  await settle();
  assert.deepEqual(sent(el), [
    { type: ACT, entry_id: "announcements:c1", action: "edit", text: "Dinner is at seven" },
    { type: ACT, entry_id: "announcements:c1", action: "edit", text: "Dinner is at seven", confirm: true }]);
  // Cancel is the service's own read-back too (it asks), never the card's "Cancel this?"
  const c = await opened({ answer: agenda({ coming_up: [DINNER] }), user: ADMIN,
    act: { ok: true, stored: false, proposal: true, message: "I'd remove the announcement. Nothing changes until it is confirmed." } });
  press(btn(c, "Cancel: Dinner is ready"));
  await settle();
  assert.deepEqual(sent(c), [{ type: ACT, entry_id: "announcements:c1", action: "cancel" }]);
});

test("a calendar ParlorWave may not change says where it is changed, and offers nothing", async () => {
  const own = Object.assign(clone(DINNER), { actions: [], changes: "own_calendar" });
  const stuck = Object.assign(clone(DINNER), { id: "announcements:c2", title: "Gate code changed",
    actions: [], changes: "calendar_not_writable" });
  const el = await opened({ answer: agenda({ coming_up: [own, stuck] }), user: ADMIN });
  assert.match(row(el, "Coming up", "Dinner is ready"), /Changed in its own calendar/);
  assert.match(row(el, "Coming up", "Gate code changed"), /This calendar doesn't let ParlorWave change it/);
  assert.deepEqual(names(el), []);
});

let passed = 0;
for (const [name, fn] of tests) {
  try { await fn(); passed++; process.stdout.write(`  ok  ${name}\n`); }
  catch (e) {
    process.stdout.write(`  FAIL ${name}\n       ${String(e && e.message).split("\n").slice(0, 6).join("\n       ")}\n`);
    process.exitCode = 1;
  }
}
Date.now = realNow;
process.stdout.write(`\n${passed}/${tests.length} programming card tests passed\n`);
