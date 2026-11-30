/* Newsroom V1.1, EXECUTED: the Owner's first hands-on review.
 *
 *   1. three sections (audio, written sources, generated bulletins), each
 *      with its own Add, without touching the stored order;
 *   3. a schedule conflict only between sources that actually take a turn
 *      (enabled, same minute, overlapping hours), shown before Save, with
 *      an explicit replacement that never disables anything by itself;
 *   5. credential-like query values shown as dots, the real address kept;
 *   2/4. a Test that tells "readable" from "can air", and shows what the
 *      editorial filter left out.
 *
 * The source list is an invented station with the shape of a real one (a
 * keyed audio source at :00, disabled; the generated briefing hourly at :00;
 * a key-free audio source at :30). Every name, address and id is made up,
 * and so is the key. No Home Assistant, no network. */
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

const FAKE_KEY = "NOT-A-REAL-KEY-0123456789";
const KEYED_URL = `https://podcasts.example.net/rss/audio/w0r1d?api_key=${FAKE_KEY}`;
const STATION = () => ({
  enabled: true, configured: true, complete_save: true, skip_notices_save: true, sources: [
    { id: "custom:1a2b3c4d5e6f7001", name: "Harbor Public Radio", display_name: "Harbor Public Radio", kind: "publisher_audio",
      feed_url: "https://audio.example.org/harbor/hourly.xml", enabled: true, target_minute: 30,
      licence: "unknown", feeds: [], length: "medium", dayparts: ["hourly"] },
    { id: "custom:1a2b3c4d5e6f7002", name: "Northline World Service", display_name: "Northline World Service",
      kind: "publisher_audio", feed_url: KEYED_URL, enabled: false, target_minute: 0,
      licence: "unknown", feeds: [], length: "medium", dayparts: ["hourly"] },
    { id: "custom:1a2b3c4d5e6f7003", name: "Commons Voices", display_name: "Commons Voices", kind: "text_feed",
      feed_url: "https://voices.example.org/feed/", enabled: true, target_minute: 0, licence: "unknown",
      feeds: [], length: "medium", dayparts: ["hourly"] },
    { id: "custom:1a2b3c4d5e6f7004", name: "Civic Notices", display_name: "Civic Notices", kind: "text_feed",
      feed_url: "https://notices.example.com/news.atom", enabled: true, target_minute: 0,
      licence: "unknown", feeds: [], length: "medium", dayparts: ["hourly"] },
    { id: "custom:1a2b3c4d5e6f7005", name: "Regional Press Office", display_name: "Regional Press Office",
      kind: "text_feed", feed_url: "https://press.example.net/rss", enabled: true,
      target_minute: 0, licence: "unknown", feeds: [], length: "medium", dayparts: ["hourly"] },
    { id: "briefing:evening-roundup", name: "Evening Roundup", display_name: "Evening Roundup",
      kind: "generated_briefing", feed_url: "", enabled: true, target_minute: 0, licence: "unknown",
      feeds: ["custom:1a2b3c4d5e6f7003", "custom:1a2b3c4d5e6f7004", "custom:1a2b3c4d5e6f7005"],
      length: "long", dayparts: ["hourly"] },
    { id: "custom:1a2b3c4d5e6f7006", name: "Gadget Desk", display_name: "Gadget Desk", kind: "text_feed",
      feed_url: "https://gadgets.example.com/feed/rss", enabled: true, target_minute: 0, licence: "unknown",
      feeds: [], length: "medium", dayparts: ["hourly"] },
  ],
});

function panel(bulletins = STATION(), user = { is_admin: true }) {
  const el = new PanelClass();
  el._render = () => {};
  el._hass = { user };
  el._newsdesk = { at: Date.now(), data: { newsroom: { bulletins } } };
  return el;
}
const form = (el) => el._renderNewsFeedForm(el._newsBulletins());
const sectionOf = (html, kind) => {
  const at = html.indexOf(`data-section="${kind}"`);
  assert.ok(at >= 0, `no ${kind} section`);
  const next = html.indexOf('data-section="', at + 20);
  return html.slice(at, next < 0 ? html.length : next);
};

// --- 1. sections ------------------------------------------------------------

test("three sections in a fixed order, each with its own heading, count and Add", () => {
  const html = form(panel());
  const order = ["publisher_audio", "text_feed", "generated_briefing"].map((k) => html.indexOf(`data-section="${k}"`));
  assert.ok(order.every((i) => i >= 0) && order[0] < order[1] && order[1] < order[2], String(order));
  for (const [kind, head, add, n] of [
    ["publisher_audio", "Audio News &amp; Podcasts", "+ Add audio feed", 2],
    ["text_feed", "Written RSS News Sources", "+ Add written source", 4],
    ["generated_briefing", "Generated News Bulletins", "+ Add generated bulletin", 1]]) {
    const sec = sectionOf(html, kind);
    assert.ok(sec.includes(head), head);
    assert.ok(sec.includes(`data-srcaddin="${kind}"`) && sec.includes(add), add);
    assert.equal((sec.match(/class="src (?:off)?" data-src=/g) || []).length, n, `${kind} rows`);
    assert.ok(sec.includes(`<span class="src-count">${n}</span>`), `${kind} count`);
  }
  // every row sits in its own kind's section
  assert.ok(sectionOf(html, "publisher_audio").includes("Northline World Service"));
  assert.ok(!sectionOf(html, "publisher_audio").includes("Gadget Desk"));
  assert.ok(sectionOf(html, "text_feed").includes("Gadget Desk"));
  assert.ok(sectionOf(html, "generated_briefing").includes("Evening Roundup"));
  // the existing controls stay
  for (const id of ['id="news-add"', 'id="news-save"', 'id="news-enabled"']) assert.ok(html.includes(id), id);
});

test("grouping on screen never reorders, renames or re-identifies the stored list", () => {
  const el = panel();
  form(el);
  const sent = el._newsPatch().sources;
  assert.deepEqual(sent.map((r) => r.id), STATION().sources.map((s) => s.id));
  assert.deepEqual(sent.map((r) => r.target_minute), [30, 0, 0, 0, 0, 0, 0]);
  assert.deepEqual(sent.map((r) => r.enabled), [true, false, true, true, true, true, true]);
  assert.equal(sent[1].feed_url, KEYED_URL, "the stored address must travel unchanged");
});

test("a section's Add makes a row of that kind, shown in that section", () => {
  const el = panel();
  el._newsSrcAdd("text_feed");
  const added = el._newsSources().at(-1);
  assert.equal(added.kind, "text_feed");
  assert.equal(el._newsEditing, added.id);
  const html = form(el);
  assert.ok(sectionOf(html, "text_feed").includes(`data-src="${added.id}"`));
  assert.ok(!sectionOf(html, "publisher_audio").includes(`data-src="${added.id}"`));
});

test("an empty section says so instead of disappearing", () => {
  const b = STATION();
  b.sources = b.sources.filter((s) => s.kind !== "generated_briefing");
  b.sources.forEach((s) => { s.feeds = []; });
  const sec = sectionOf(form(panel(b)), "generated_briefing");
  assert.ok(sec.includes("No generated bulletin yet."));
  assert.ok(sec.includes('data-srcaddin="generated_briefing"'));
});

// --- 3. conflicts -----------------------------------------------------------

test("The saved list as it is: Northline :00 disabled, the :00 briefing has NO conflict", () => {
  const el = panel();
  const html = form(el);
  assert.deepEqual(el._newsClashes(el._newsSources()), {});
  assert.ok(!html.includes("takes the boundary"), "a disabled source reserved the boundary");
  assert.ok(!html.includes("Schedule conflict"));
  assert.ok(!html.includes("Another source is also set to this"), "the old stale sentence");
});

test("text feeds at :00 never clash with anything", () => {
  const el = panel();
  const rows = el._newsSources();
  for (const r of rows.filter((x) => x.kind === "text_feed")) assert.equal(el._newsTakesTurn(r), false);
});

test("Northline enabled again: the briefing shows the conflict, names Northline and offers the replacement", () => {
  const el = panel();
  el._newsSources()[1].enabled = true;
  const clashes = el._newsClashes(el._newsSources());
  assert.deepEqual(Object.keys(clashes), ["briefing:evening-roundup"]);
  assert.equal(clashes["briefing:evening-roundup"][0].name, "Northline World Service");
  const html = form(el);
  const brief = sectionOf(html, "generated_briefing");
  assert.ok(brief.includes("Northline World Service is also set to :00"), brief.slice(0, 900));
  assert.ok(brief.includes('data-srcprefer="briefing:evening-roundup"'));
  assert.ok(brief.includes("Air this one at :00 instead"));
  assert.ok(sectionOf(html, "publisher_audio").includes("Also set to :00: Evening Roundup. This one takes the boundary."));
  // and it is said before Save, beside the Save button
  const conflicts = html.slice(html.indexOf("news-conflicts"), html.indexOf('id="news-save"'));
  assert.ok(conflicts.includes("Schedule conflict"));
  assert.ok(conflicts.includes("Northline World Service takes the boundary, so Evening Roundup never airs"), conflicts);
  // Lab F3: a source that loses every hour it airs is never told it "waits"
  assert.ok(!html.includes("waits for the next hour"));
  assert.ok(brief.includes("this one never airs."));
});

test("the replacement is explicit: only the press disables Northline, it is kept, and Save says so", () => {
  const el = panel();
  el._newsSources()[1].enabled = true;
  form(el);
  assert.equal(el._newsSources()[1].enabled, true, "rendering a conflict changed a source");
  let notice = null;
  el._setNotice = (ok, text) => { notice = [ok, text]; };
  el._newsPreferSource("briefing:evening-roundup");
  assert.equal(el._newsSources()[1].enabled, false);
  assert.equal(el._newsForm().dirty, true);
  assert.ok(notice && /Northline World Service will be disabled, not deleted, when you press Save/.test(notice[1]), notice);
  const sent = el._newsPatch().sources;
  const keyed = sent.find((r) => r.id === "custom:1a2b3c4d5e6f7002");
  assert.equal(keyed.enabled, false);
  assert.equal(keyed.target_minute, 0, "Northline keeps its minute");
  assert.equal(keyed.feed_url, KEYED_URL, "Northline keeps its address");
  assert.equal(sent.find((r) => r.id === "custom:1a2b3c4d5e6f7001").enabled, true, "Harbor untouched");
  assert.deepEqual(el._newsClashes(el._newsSources()), {});
});

test("the same minute in different hours is not a conflict; overlapping dayparts are", () => {
  const b = STATION();
  b.sources.push({ id: "briefing:evening", name: "Evening Wrap", kind: "generated_briefing", feed_url: "",
                   enabled: true, target_minute: 20, feeds: ["custom:1a2b3c4d5e6f7003"],
                   length: "short", dayparts: ["evening"] });
  b.sources.push({ id: "briefing:morning", name: "Morning Brief", kind: "generated_briefing", feed_url: "",
                   enabled: true, target_minute: 20, feeds: ["custom:1a2b3c4d5e6f7003"],
                   length: "short", dayparts: ["morning"] });
  const el = panel(b);
  assert.deepEqual(el._newsClashes(el._newsSources()), {});
  el._newsSources().at(-1).dayparts = ["morning", "evening"];
  assert.deepEqual(Object.keys(el._newsClashes(el._newsSources())), ["briefing:morning"]);
  // a publisher takes every hour, so it overlaps any daypart at its minute
  el._newsSources().at(-1).dayparts = ["morning"];
  el._newsSources()[0].target_minute = 20;
  assert.deepEqual(Object.keys(el._newsClashes(el._newsSources())).sort(), ["briefing:evening", "briefing:morning"]);
});

test("a half-finished row (no address, or a bulletin reading nothing) reserves nothing", () => {
  const el = panel();
  el._newsSrcAdd("publisher_audio");
  const pub = el._newsSources().at(-1);
  pub.target_minute = 30;                    // Harbor's minute, no address yet
  assert.deepEqual(el._newsClashes(el._newsSources()), {});
  pub.feed_url = "https://audio.example.net/feed.xml";
  assert.deepEqual(Object.keys(el._newsClashes(el._newsSources())), [pub.id]);
});

// Lab A2 / C12: a bulletin whose every feed is switched off has nothing to
// read, so it reserves no minute (news_sources.readable_feeds).
const ALL_FEEDS = ["custom:1a2b3c4d5e6f7003", "custom:1a2b3c4d5e6f7004", "custom:1a2b3c4d5e6f7005"];
const withNorthline = () => { const el = panel(); el._newsSources()[1].enabled = true; return el; };
const feedRow = (el, id) => el._newsSources().find((r) => r.id === id);

test("a bulletin whose feeds are ALL disabled takes no turn and says so; Northline keeps :00", () => {
  const el = withNorthline();
  for (const id of ALL_FEEDS) feedRow(el, id).enabled = false;
  const brief = el._newsSources().find((r) => r.kind === "generated_briefing");
  assert.equal(el._newsTakesTurn(brief), false);
  assert.deepEqual(el._newsClashes(el._newsSources()), {});
  const html = form(el);
  assert.ok(!html.includes("Schedule conflict"));
  assert.ok(sectionOf(html, "generated_briefing").includes("Reads no enabled feed, so it takes no turn"));
  assert.ok(!sectionOf(html, "publisher_audio").includes("Also set to :00"));
  // once the backend's own status says so, it is said once, not twice
  el._newsBulletins().sources.find((s) => s.id === "briefing:evening-roundup").briefing = {
    phase: "idle", label: "Takes no turn", detail: "Reads no enabled feed, so it takes no turn and reserves no minute." };
  const again = sectionOf(form(el), "generated_briefing");
  assert.equal(again.split("Reads no enabled feed").length - 1, 1, again);
  // ... and a feed switched back on in the draft retires the stale sentence
  feedRow(el, ALL_FEEDS[0]).enabled = true;
  assert.ok(!sectionOf(form(el), "generated_briefing").includes("Reads no enabled feed"));
});

test("a stored \"Never airs\" is said by the live clash note, once, and goes with the clash", () => {
  const el = withNorthline();
  el._newsBulletins().sources.find((s) => s.id === "briefing:evening-roundup").briefing = {
    phase: "held", label: "Never airs", detail: "Northline World Service also airs at :00 in every hour this one airs." };
  const brief = sectionOf(form(el), "generated_briefing").split('class="news-conflicts"')[0];   // the card, not the banner
  assert.equal(brief.split("never airs").length - 1 + brief.split("Never airs").length - 1, 1, brief);
  el._newsSources()[1].enabled = false;                       // the draft fixes it
  assert.ok(!/never airs/i.test(sectionOf(form(el), "generated_briefing")));
});

test("one enabled feed is enough; re-enabling a feed puts the bulletin back in contention", () => {
  const el = withNorthline();
  feedRow(el, ALL_FEEDS[0]).enabled = false;
  feedRow(el, ALL_FEEDS[1]).enabled = false;                 // one of three still on
  assert.deepEqual(Object.keys(el._newsClashes(el._newsSources())), ["briefing:evening-roundup"]);
  feedRow(el, ALL_FEEDS[2]).enabled = false;                 // none on
  assert.deepEqual(el._newsClashes(el._newsSources()), {});
  feedRow(el, ALL_FEEDS[1]).enabled = true;                  // restored
  assert.deepEqual(Object.keys(el._newsClashes(el._newsSources())), ["briefing:evening-roundup"]);
  assert.ok(!sectionOf(form(el), "generated_briefing").includes("Reads no enabled feed"));
});

test("a bulletin that loses only SOME hours is told it airs in the others, not that it waits", () => {
  const b = STATION();
  b.sources.push({ id: "briefing:wide", name: "Day Brief", kind: "generated_briefing", feed_url: "",
                   enabled: true, target_minute: 20, feeds: ["custom:1a2b3c4d5e6f7003"],
                   length: "short", dayparts: ["morning"] });
  b.sources.push({ id: "briefing:narrow", name: "Late Brief", kind: "generated_briefing", feed_url: "",
                   enabled: true, target_minute: 20, feeds: ["custom:1a2b3c4d5e6f7004"],
                   length: "short", dayparts: ["morning", "evening"] });
  const el = panel(b);
  const html = form(el);
  const conflicts = html.slice(html.indexOf("news-conflicts"), html.indexOf('id="news-save"'));
  assert.ok(conflicts.includes("Day Brief takes the boundary, so Late Brief airs only in the hours they do not share"), conflicts);
  assert.ok(html.includes("this one airs only in the hours they do not share."));
  assert.ok(!html.includes("waits for the next hour"));
  el._newsSources().at(-1).dayparts = ["morning"];          // now every hour it airs is shared
  assert.ok(form(el).includes("Day Brief takes the boundary, so Late Brief never airs"));
});

test("a non-administrator sees the conflict but cannot press the replacement", () => {
  const el = panel(STATION(), { is_admin: false });
  el._newsSources()[1].enabled = true;
  const html = form(el);
  assert.ok(/data-srcprefer="briefing:evening-roundup"\s+disabled/.test(html));
});

// --- 5. credentials -----------------------------------------------------------

test("the Northline card shows the address with its key as dots; the key is nowhere on screen", () => {
  const el = panel();
  const html = form(el);
  assert.ok(!html.includes(FAKE_KEY), "the key rendered");
  assert.ok(html.includes("api_key=•••"));
  assert.ok(html.includes("https://audio.example.org/harbor/hourly.xml"), "a key-free address is shown as is");
});

test("the editor hides the keyed address until asked, then edits the real one", () => {
  const el = panel();
  const keyed = el._newsSources()[1];
  el._newsEditing = keyed.id;
  let ed = el._renderNewsSourceEditor(keyed);
  assert.ok(!ed.includes(FAKE_KEY));
  assert.ok(ed.includes(`data-srcreveal="${keyed.id}"`));
  assert.ok(!ed.includes(`data-srcurl="${keyed.id}"`), "a box holding the key was rendered");
  el._newsRevealUrl = keyed.id;
  ed = el._renderNewsSourceEditor(keyed);
  assert.ok(ed.includes(`data-srcurl="${keyed.id}"`) && ed.includes(FAKE_KEY), "the person asked to see it");
  // an address without a key needs no reveal
  const plain = el._newsSources()[0];
  assert.ok(el._renderNewsSourceEditor(plain).includes(`data-srcurl="${plain.id}"`));
});

test("every credential-like name is masked, the rest of the address is kept", () => {
  const el = panel();
  for (const [raw, shown] of [
    ["https://a.example/f?api_key=abc", "https://a.example/f?api_key=•••"],
    ["https://a.example/f?x=1&token=t0k&y=2", "https://a.example/f?x=1&token=•••&y=2"],
    ["https://a.example/f?key=k&sig=s", "https://a.example/f?key=•••&sig=•••"],
    ["https://a.example/f?apikey=Z&access_token=Q", "https://a.example/f?apikey=•••&access_token=•••"],
    ["https://user:pw@a.example/f", "https://•••@a.example/f"],
    ["https://a.example/f?monkey=1&keyword=news", "https://a.example/f?monkey=1&keyword=news"],
    ["Redirected to https://a.example/f?api_key=abc; save the final address.",
     "Redirected to https://a.example/f?api_key=•••; save the final address."],
  ]) assert.equal(el._maskSecrets(raw), shown, raw);
  assert.equal(el._newsUrlSensitive("https://audio.example.org/harbor/hourly.xml"), false);
  assert.equal(el._newsUrlSensitive(KEYED_URL), true);
});

test("a Test's warnings and errors are masked too", () => {
  const el = panel();
  el._newsProfile = { id: "custom:1a2b3c4d5e6f7006", result: {
    ok: true, feed_title: "Feed", format: "rss", frequency: {}, depth: {}, stories: { roundup: 1 },
    licence: { declared: "unknown" }, warnings: [`Redirected to ${KEYED_URL}; save the final address.`],
    airable: { verdict: "airable", stories: 1, of: 1, reasons: [] } } };
  assert.ok(!el._renderNewsProfile().includes(FAKE_KEY));
  el._newsProfile = { id: "x", result: { ok: false, errors: [{ code: "unreachable", message: `No answer from ${KEYED_URL}` }] } };
  assert.ok(!el._renderNewsProfile().includes(FAKE_KEY));
  el._newsTest = { id: "x", result: { ok: false, reason: "unreachable", error: `GET ${KEYED_URL} failed` } };
  assert.ok(!el._renderNewsTest().includes(FAKE_KEY));
});

// --- 2 and 4. the Test result -------------------------------------------------

const SPECTRUM_BEFORE = {
  ok: true, feed_title: "Local News", format: "rss", item_count: 100,
  frequency: { per_day: null, confidence: "none" }, depth: { class: "detailed-summary" },
  stories: { roundup: 0, feature: 0, not_airable: 100 }, licence: { declared: "unknown" },
  warnings: ["100 of 100 stories have no usable publication time; they cannot be checked for freshness and will not air."],
  airable: { verdict: "none_airable", stories: 0, of: 100,
             reasons: [{ reason: "no time", label: "no usable publication time", count: 100 }] },
  filtered: { count: 0, reasons: [], notices: 0, skip_notices: false },
};

test("a readable feed whose stories cannot air says so in its heading, colour and reasons", () => {
  const el = panel();
  el._newsProfile = { id: "custom:1a2b3c4d5e6f7006", result: SPECTRUM_BEFORE };
  const html = el._renderNewsProfile();
  assert.ok(html.includes('class="news-test warn"'), "shown as if it were fine");
  assert.ok(html.includes("This feed can be read, but none of its stories can air"));
  assert.ok(html.includes("Why: 100 no usable publication time."));
  assert.ok(!html.includes("news-test good"));
});

test("an airable feed says how many of its stories can air, and what the filter left out", () => {
  const el = panel();
  el._newsProfile = { id: "custom:1a2b3c4d5e6f7006", result: {
    ok: true, feed_title: "Gadget Desk", format: "rss", item_count: 50,
    frequency: { per_day: 21.4, confidence: "high" }, depth: { class: "detailed-summary" },
    stories: { roundup: 22, feature: 0, not_airable: 28 }, licence: { declared: "unknown" }, warnings: [],
    airable: { verdict: "airable", stories: 22, of: 50, reasons: [] },
    filtered: { count: 24, notices: 0, skip_notices: false, reasons: [
      { reason: "shopping or deals", count: 15, examples: ["The 10 Best Early Holiday Headphone Deals (2026)"] },
      { reason: "buying guide or product ranking", count: 8, examples: ["Best Desk Lamps (2026): Our Honest Picks"] },
      { reason: "product review", count: 1, examples: ["A Kettle (2026) Review: Fine"] }] } } };
  const html = el._renderNewsProfile();
  assert.ok(html.includes('class="news-test good"'));
  assert.ok(html.includes("This feed can be read, and 22 of its 50 stories can air now"));
  assert.ok(html.includes("Not news for a bulletin: 24"));
  assert.ok(html.includes("15 shopping or deals, 8 buying guide or product ranking, 1 product review"));
  assert.ok(html.includes("Best Desk Lamps"));
  assert.ok(html.includes("never aired and never counted as aired"));
});

test("routine notices are counted, and the feed's own choice is what the Test says", () => {
  const el = panel();
  const gov = el._newsSources().find((r) => r.id === "custom:1a2b3c4d5e6f7004");
  const result = { ok: true, feed_title: "Civic Notices", format: "atom", frequency: {}, depth: {},
                   stories: { roundup: 18 }, licence: { declared: "unknown" }, warnings: [],
                   airable: { verdict: "airable", stories: 18, of: 20, reasons: [] },
                   filtered: { count: 0, reasons: [], notices: 7, skip_notices: false } };
  el._newsProfile = { id: gov.id, result };
  assert.ok(el._renderNewsProfile().includes("7 routine notices: kept. Turn on Skip routine notices in Edit"));
  gov.skip_notices = true;
  assert.ok(el._renderNewsProfile().includes("7 routine notices: left out for this feed once you press Save"));
});

// --- the notices setting ---------------------------------------------------------

test("Skip routine notices is a text feed's own setting and travels with Save", () => {
  const el = panel();
  const gov = el._newsSources().find((r) => r.id === "custom:1a2b3c4d5e6f7004");
  el._newsEditing = gov.id;
  const ed = el._renderNewsSourceEditor(gov);
  assert.ok(ed.includes(`data-srcnotices="${gov.id}"`) && ed.includes("Skip routine notices"));
  assert.ok(!el._renderNewsSourceEditor(el._newsSources()[0]).includes("data-srcnotices"), "not on a publisher");
  el._newsSrcEdit(gov.id, "skip_notices", true);
  const sent = el._newsPatch().sources;
  assert.equal(sent.find((r) => r.id === gov.id).skip_notices, true);
  assert.equal(sent.find((r) => r.id === "custom:1a2b3c4d5e6f7003").skip_notices, false);
  for (const r of sent.filter((x) => x.kind !== "text_feed")) assert.equal("skip_notices" in r, false, r.id);
});

test("an older backend is never sent the new key, and the toggle is not offered", () => {
  const b = STATION();
  delete b.skip_notices_save;
  const el = panel(b);
  for (const r of el._newsPatch().sources) assert.equal("skip_notices" in r, false, r.id);
  const gov = el._newsSources().find((r) => r.id === "custom:1a2b3c4d5e6f7004");
  assert.ok(!el._renderNewsSourceEditor(gov).includes("data-srcnotices"));
});

let failed = 0;
for (const [name, fn] of tests) {
  try { await fn(); console.log(`ok   ${name}`); }
  catch (e) { failed++; console.log(`FAIL ${name}\n     ${e && e.stack || e}`); }
}
console.log(`${tests.length - failed}/${tests.length} passed`);
process.exit(failed ? 1 : 0);
