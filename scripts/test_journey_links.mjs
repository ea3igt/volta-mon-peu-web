import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

// Run the actual production helpers with lightweight DOM primitives. These
// checks guard stale links after a record or the chapter catalog changes.
const source = readFileSync(new URL("../assets/app.js", import.meta.url), "utf8");
const helpers = source.slice(source.indexOf("function journeyDay("), source.indexOf("function datedDetailItem("));

function harness() {
  const state = {
    meta: { journey_start_date: "2025-11-30" },
    youtube: { videos: [
      { id: "abcdefghijk", title: "Dia 36 de La Volta al Món a Peu", days: [36] },
      { id: "ABCDEFGHIJK", title: "Dia 74 de La Volta al Món a Peu", days: [74] },
    ] },
  };
  const context = vm.createContext({
    stats: state,
    number0: new Intl.NumberFormat("ca-ES", { maximumFractionDigits: 0 }),
    document: {
      createElement(tagName) { return { tagName, setAttribute(name, value) { this[name] = value; } }; },
      createTextNode(textContent) { return { textContent }; },
    },
  });
  vm.runInContext(helpers, context);
  return { state, day: context.journeyDay, element: context.journeyDayElement };
}

test("journey day is inclusive and independent of daylight saving", () => {
  const { day } = harness();
  assert.equal(day("2025-11-30"), 1);
  assert.equal(day("2026-01-04"), 36);
  assert.equal(day("2026-03-29"), 120);
  assert.equal(day("2026-10-25"), 330);
  assert.equal(day("2025-11-29"), null);
});

test("changing a milestone date changes both the day and its video", () => {
  const { element } = harness();
  const record = { date: "2026-01-04", journey_day: 36 };
  const before = element(record.date, true);
  assert.equal(before.textContent, "36");
  assert.equal(before.href, "https://www.youtube.com/watch?v=abcdefghijk");
  record.date = "2026-02-11";
  // An old stored day must not override the record's updated calendar date.
  const after = element(record.date, true);
  assert.equal(after.textContent, "74");
  assert.equal(after.href, "https://www.youtube.com/watch?v=ABCDEFGHIJK");
  assert.equal(after["aria-label"], "Dia 74 del viatge");
});

test("changing a dated record changes its full day-link label", () => {
  const { element } = harness();
  assert.equal(element("2026-01-04").textContent, "Dia 36 del viatge");
  const updated = element("2026-02-11");
  assert.equal(updated.textContent, "Dia 74 del viatge");
  assert.equal(updated.href, "https://www.youtube.com/watch?v=ABCDEFGHIJK");
});

test("a later published chapter turns a plain day into a direct link", () => {
  const { state, element } = harness();
  assert.equal(element("2026-01-05").tagName, "span");
  state.youtube.videos.push({ id: "0123456789_", title: "Dia 37 de La Volta al Món a Peu", days: [37] });
  assert.equal(element("2026-01-05").href, "https://www.youtube.com/watch?v=0123456789_");
});

test("an updated catalog replaces the URL and ambiguous matches lose the link", () => {
  const { state, element } = harness();
  state.youtube.videos[0].id = "0123456789_";
  assert.equal(element("2026-01-04").href, "https://www.youtube.com/watch?v=0123456789_");
  state.youtube.videos.push({ id: "9876543210_", days: [36] });
  const ambiguous = element("2026-01-04", true);
  assert.equal(ambiguous.tagName, "span");
  assert.equal(ambiguous.textContent, "36");
  assert.equal(ambiguous.href, undefined);
});
