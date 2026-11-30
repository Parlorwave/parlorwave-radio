/* The Newsroom's three kinds of source, EXECUTED (RSS Newsroom M7).
 *
 * The source contracts in test_panel_newsroom.py pin what the file can
 * render; this runs the real methods: what a Save actually sends for each
 * kind, that a stored row keeps its identity and a new row sends none, the
 * five-feed cap and the daypart chips, and that every kind of row and
 * editor renders without throwing. No Home Assistant, no network. */
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const PANEL = process.env.PANEL_JS
  ? resolve(process.env.PANEL_JS)
  : join(HERE, "..", "custom_components", "parlorwave_radio", "panel", "parlorwave-radio-panel.js");

class FakeEl {
  constructor() { this.children = []; this.dataset = {}; this._byId = {}; this.innerHTML = ""; }
  getElementById(id) { return this._byId[id] || null; }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  addEventListener() {}
  removeEventListener() {}
}
globalThis.HTMLElement = class {
  constructor() { this.style = { setProperty() {}, removeProperty() {}, getPropertyValue() { return ""; } }; }
  attachShadow() { this.shadowRoot = new FakeEl(); return this.shadowRoot; }
};
let PanelClass = null;
globalThis.customElements = { get: () => undefined, define: (_n, c) => { PanelClass = c; } };
await import(PANEL);
assert.ok(PanelClass, "the panel did not register its custom element");

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

const STORED = {
  enabled: true, configured: true, sources: [
    { id: "custom:aaaa", name: "Morning Audio", display_name: "Morning Audio",
      feed_url: "https://audio.example.net/feed.xml", enabled: true, target_minute: 0,
      kind: "publisher_audio", licence: "unknown", feeds: [], length: "medium",
      dayparts: ["hourly"], last_aired_label: "Last aired 10:00" },
    { id: "custom:bbbb", name: "City Desk", display_name: "City Desk",
      feed_url: "https://city.example.net/rss", enabled: true, target_minute: 0,
      kind: "text_feed", licence: "cc-by", feature_use: true, feeds: [],
      profile: { ok: true, depth: "full-text", per_day: 3.5 }, read_by: ["The Briefing"] },
    { id: "briefing:the-briefing", name: "The Briefing", display_name: "The Briefing",
      feed_url: "", enabled: true, target_minute: 20, kind: "generated_briefing",
      feeds: ["custom:bbbb"], length: "short", dayparts: ["morning", "evening"],
      briefing: { phase: "ready", label: "Ready to air",
                  detail: "A roundup of about 120 words, ready for its slot at 8:20 AM." } },
  ],
};

function panel() {
  const el = new PanelClass();
  el._render = () => {};
  el._newsdesk = { at: Date.now(), data: { newsroom: { bulletins: STORED } } };
  return el;
}

test("a Save sends each kind in the shape the backend stores", () => {
  const el = panel();
  const patch = el._newsPatch();
  assert.equal(patch.sources.length, 3);
  const [pub, text, brief] = patch.sources;
  assert.deepEqual(pub, { name: "Morning Audio", enabled: true, kind: "publisher_audio",
                          id: "custom:aaaa", feed_url: "https://audio.example.net/feed.xml",
                          target_minute: 0 });
  // the stored Test summary is NOT re-sent for an untouched row: the backend
  // carries it across a Save that does not mention it (carry_extended)
  assert.deepEqual(text, { name: "City Desk", enabled: true, kind: "text_feed", id: "custom:bbbb",
                           feed_url: "https://city.example.net/rss", licence: "cc-by",
                           target_minute: 0 });
  assert.deepEqual(brief, { name: "The Briefing", enabled: true, kind: "generated_briefing",
                            id: "briefing:the-briefing", feed_url: "", feeds: ["custom:bbbb"],
                            length: "short", dayparts: ["morning", "evening"], target_minute: 20 });
  // nothing the VIEW added travels back as a setting
  for (const row of patch.sources) {
    for (const leak of ["display_name", "last_aired_label", "read_by", "briefing", "feature_use"]) {
      assert.equal(leak in row, false, `${leak} leaked into the Save`);
    }
  }
});

test("a fresh Test travels with the next Save as the backend's bounded summary", () => {
  const el = panel();
  const row = el._newsSources().find((r) => r.kind === "text_feed");
  row.profile = { ok: true, format: "rss", depth: "full-text", per_day: 3.5, roundup: 4 };
  const sent = el._newsPatch().sources.find((r) => r.kind === "text_feed");
  assert.deepEqual(sent.profile, { ok: true, format: "rss", depth: "full-text", per_day: 3.5, roundup: 4 });
});

test("a new row sends no id, and a new text feed never takes a turn", () => {
  const el = panel();
  el._newsSrcAdd("text_feed");
  const row = el._newsSources().at(-1);
  row.feed_url = "https://wire.example.net/rss"; row.name = "Harbor Wire"; row.licence = "ogl-v3";
  row.target_minute = 45;                      // whatever a stale box held
  const sent = el._newsPatch().sources.at(-1);
  assert.equal("id" in sent, false, "a new row must let the backend derive its id");
  assert.equal(sent.kind, "text_feed");
  assert.equal(sent.target_minute, 0);
  assert.equal(sent.licence, "ogl-v3");
});

test("a publisher or text feed without an address is dropped; a bulletin is kept", () => {
  const el = panel();
  el._newsSrcAdd("publisher_audio");
  el._newsSrcAdd("generated_briefing");
  const sources = el._newsPatch().sources;
  assert.equal(sources.length, 4, "the empty publisher row was sent");
  assert.equal(sources.at(-1).kind, "generated_briefing");
  assert.deepEqual(sources.at(-1).feeds, []);
});

test("Save is refused while a bulletin reads no feed, in a sentence", () => {
  const el = panel();
  el._newsSrcAdd("generated_briefing");
  const why = el._newsSaveBlocker();
  assert.ok(why && why.includes("reads no text feed yet"), why);
  el._newsSources().at(-1).feeds = ["custom:bbbb"];
  assert.equal(el._newsSaveBlocker(), null);
});

test("a bulletin reads at most five feeds", () => {
  const el = panel();
  const brief = el._newsSources().find((r) => r.kind === "generated_briefing");
  for (let i = 0; i < 8; i++) el._newsToggleFeed(brief.id, `custom:f${i}`, true);
  assert.equal(brief.feeds.length, 5);
  el._newsToggleFeed(brief.id, "custom:bbbb", false);
  assert.equal(brief.feeds.includes("custom:bbbb"), false);
  assert.equal(el._newsPatch().sources.at(-1).feeds.length, 4);
});

test("Every hour stands alone, the dayparts combine, and the last one cannot go", () => {
  const el = panel();
  const brief = el._newsSources().find((r) => r.kind === "generated_briefing");
  el._newsTogglePart(brief.id, "afternoon");
  assert.deepEqual(brief.dayparts, ["morning", "afternoon", "evening"]);
  el._newsTogglePart(brief.id, "hourly");
  assert.deepEqual(brief.dayparts, ["hourly"]);
  el._newsTogglePart(brief.id, "morning");
  assert.deepEqual(brief.dayparts, ["morning"]);
  el._newsTogglePart(brief.id, "morning");
  assert.deepEqual(brief.dayparts, ["morning"], "the last daypart must stay");
  assert.equal(el._newsBriefWhen(brief), "Mornings at :20");
  el._newsTogglePart(brief.id, "evening");
  assert.equal(el._newsBriefWhen(brief), "Mornings and evenings at :20");
});

test("every kind of row and editor renders, with its tag and its status", () => {
  const el = panel();
  const rows = el._newsSources();
  const html = rows.map((r, i) => el._renderNewsSource(r, i, rows)).join("");
  assert.ok(html.includes("Publisher audio") && html.includes("Text feed") && html.includes("Generated bulletin"));
  assert.ok(html.includes("Ready to air"), "the bulletin's phase is not shown");
  assert.ok(html.includes("Read by The Briefing"), "the text feed does not say who reads it");
  assert.ok(html.includes("Mornings and evenings at :20"));
  assert.ok(html.includes("Short · reads City Desk"));
  // a text feed is tested through the profile, never through Test Feed
  assert.ok(html.includes('data-srcprofile="custom:bbbb"'));
  assert.ok(!html.includes('data-srctest="custom:bbbb"'));
  for (const r of rows) {
    el._newsEditing = r.id;
    const ed = el._renderNewsSourceEditor(r);
    assert.equal(typeof ed, "string");
  }
  const brief = rows.find((r) => r.kind === "generated_briefing");
  const ed = el._renderNewsSourceEditor(brief);
  assert.ok(ed.includes("Reads these text feeds") && ed.includes("Length") && ed.includes("When"));
  assert.equal((ed.match(/data-srcfeed=/g) || []).length, 1, "one checkbox per text feed");
});

test("an unsaved text feed cannot be chosen by a bulletin yet", () => {
  const el = panel();
  el._newsSrcAdd("text_feed");
  const brief = el._newsSources().find((r) => r.kind === "generated_briefing");
  const ed = el._renderNewsSourceEditor(brief);
  assert.ok(ed.includes("save first"));
  assert.equal((ed.match(/data-srcfeed=/g) || []).length, 2);
});

test("the profile card renders a good answer, a refusal and an error", () => {
  const el = panel();
  el._newsProfile = { id: "custom:bbbb", result: {
    ok: true, format: "rss", feed_title: "City Desk", item_count: 15,
    depth: { class: "full-text" }, frequency: { per_day: 3.5, confidence: "high", newest_age_h: 2 },
    licence: { declared: "cc-by", feature_use: true, note: "CC BY: attribution." },
    stories: { roundup: 4, feature: 2, not_airable: 9 },
    sample: [{ title: "Council approves budget", age_h: 2.1, suitability: "feature + roundup" }],
    warnings: ["3 of 15 stories are cut off in the feed."] } };
  let html = el._renderNewsProfile();
  assert.ok(html.includes("This feed can be read") && html.includes("3.5 stories a day")
            && html.includes("Full stories") && html.includes("Council approves budget")
            && html.includes("cut off") && html.includes("a single story may be read in full"));
  el._newsProfile = { id: "x", result: { ok: false, errors: [{ code: "not_a_feed",
    message: "This address is a web page, not an RSS or Atom feed." }] } };
  html = el._renderNewsProfile();
  assert.ok(html.includes("cannot be read") && html.includes("web page"));
  el._newsProfile = { id: "x", error: "boom" };
  assert.ok(el._renderNewsProfile().includes("Could not run the test"));
  el._newsProfile = { id: "x", running: true };
  assert.equal(el._renderNewsProfile(), "");
});

test("the wire marks a ready bulletin warm and carries its sentence", () => {
  const el = panel();
  const html = el._renderNewsWire({ configured: true, wire: [
    { id: "b", source: "The Briefing", generated: true, kind_label: "Generated bulletin",
      schedule_label: "Mornings at :20", state: "ready", state_label: "Ready to air",
      detail: "A roundup of about 120 words, ready for its slot at 8:20 AM." },
    { id: "p", source: "Morning Audio", generated: false, kind_label: "Publisher audio",
      schedule_label: "Every hour at :00", state: "waiting", state_label: "Nothing collected yet" },
  ] });
  const rows = html.split('<div class="wire ');
  assert.ok(rows[1].includes("The Briefing") && !rows[1].includes("quiet") && rows[1].includes("about 120 words"));
  assert.ok(rows[2].includes("Morning Audio") && rows[2].includes("quiet"));
});

test("the Newsroom's Save says its list is the whole list, so a removal sticks", () => {
  const el = panel();
  // ...but only to a backend that says it understands that
  assert.equal("sources_complete" in el._newsPatch(), false, "an older backend refuses the key");
  STORED.complete_save = true;
  try { assert.equal(panel()._newsPatch().sources_complete, true); }
  finally { delete STORED.complete_save; }
});

test("removing a text feed also takes it off the bulletin that read it", () => {
  const el = panel();
  el._newsSrcRemove("custom:bbbb");
  const patch = el._newsPatch();
  assert.equal(patch.sources.some((r) => r.id === "custom:bbbb"), false);
  const brief = patch.sources.find((r) => r.kind === "generated_briefing");
  assert.deepEqual(brief.feeds, []);
  // ...and the Save then asks for a feed or the bulletin's removal, in a sentence
  assert.ok((el._newsSaveBlocker() || "").includes("reads no text feed yet"));
});

test("a disabled text feed says so, on its own row and on the bulletin that names it", () => {
  const el = panel();
  const rows = el._newsSources();
  rows.find((r) => r.id === "custom:bbbb").enabled = false;
  const html = rows.map((r, i) => el._renderNewsSource(r, i, rows)).join("");
  assert.ok(html.includes("Disabled: no bulletin reads it"), "the text row still claims a reader");
  assert.ok(html.includes("reads City Desk (disabled)"), "the bulletin does not say its feed is off");
});

test("a non-administrator is told who can change the Newsroom, before any other blocker", () => {
  const el = panel();
  el._hass = { user: { is_admin: false } };
  // ...even with a row that would otherwise block the Save for its own reason
  el._newsSources().push({ id: null, name: "Typed", feed_url: "", enabled: true, kind: "text_feed",
                           licence: "unknown", feeds: [], isNew: true });
  assert.equal(el._newsSaveBlocker(), "Only a Home Assistant administrator can change the Newsroom.");
  assert.equal(el._newsReadOnly(), true);
});

test("an administrator, and a panel that does not know its user, keep the ordinary Save", () => {
  for (const hass of [{ user: { is_admin: true } }, { user: {} }, {}, null]) {
    const el = panel();
    el._hass = hass;
    assert.equal(el._newsReadOnly(), false, JSON.stringify(hass));
    assert.equal(el._newsSaveBlocker(), null, JSON.stringify(hass));
  }
});

let passed = 0, failed = 0;
for (const [name, fn] of tests) {
  try { fn(); passed++; process.stdout.write(`ok - ${name}\n`); }
  catch (e) { failed++; process.stdout.write(`FAIL - ${name}\n  ${e && e.stack || e}\n`); }
}
process.stdout.write(`${passed} passed, ${failed} failed\n`);
process.exit(failed ? 1 : 0);
