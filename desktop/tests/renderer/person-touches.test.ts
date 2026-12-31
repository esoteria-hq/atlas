// A page's touches as days: every line is kept, and a section with any other kind of line is left
// as it was written.
import { expect, it } from "vitest";
import type { CalendarMeeting } from "../../src/renderer/api/meetings";
import { lineOf, marksOf } from "../../src/renderer/app/person/line-of-days";
import { touchesOf } from "../../src/renderer/app/person/touches";

it("reads each line's day, how they were in touch and what passed", () => {
  expect(
    touchesOf(
      "- 2026-10-22 · email · She asked for pricing.\n- 2026-10-18 · LinkedIn · She wrote.",
    ),
  ).toEqual([
    { day: "2026-10-22", kind: "email", words: "She asked for pricing." },
    { day: "2026-10-18", kind: null, words: "LinkedIn · She wrote." },
  ]);
});

it("reads nothing from a section holding a line with no day, so none is dropped", () => {
  expect(touchesOf("- 2026-10-22 · email · Pricing.\nThey met in Oslo.")).toBeNull();
  expect(touchesOf("")).toBeNull();
});

const SECTIONS = [
  {
    heading: "Touches",
    preview: null,
    markdown:
      "- 2026-10-22 · email · [[people/priya-shah]] sent **pricing** ([note](../raw/a.md)).\n- 2026-10-18 · meeting · Security review.",
  },
  { heading: "Notes", preview: null, markdown: "- 2026-10-20 · email · not a touch" },
];
const NOW = new Date(2026, 9, 23, 9).getTime();
const NOTHING = {
  sections: [],
  meetings: [],
  deals: [],
  reminder: null,
  now: NOW,
};

it("lays touches, a reminder and a deal's close along one line, in order", () => {
  const marks = marksOf({
    ...NOTHING,
    sections: SECTIONS,
    reminder: { id: "r1", day: "2026-10-25", what: "send pricing" },
    deals: [{ name: "Pilot", close: "2026-11-30", page: null }],
  });
  expect(marks.map(({ kind, title }) => [kind, title])).toEqual([
    ["meeting", "Security review."],
    ["email", "priya shah sent pricing (note)."],
    ["reminder", "send pricing"],
    ["close", "Pilot closes"],
  ]);
});

it("a call on the calendar and the page's own line about it are one mark", () => {
  const met: CalendarMeeting = {
    id: "m1",
    title: "Security review with Raj",
    start: new Date(2026, 9, 18, 15).toISOString(),
    end: new Date(2026, 9, 18, 16).toISOString(),
    attendees: ["Priya Shah"],
    brief: { state: "absent" },
  };
  const marks = marksOf({ ...NOTHING, sections: SECTIONS, meetings: [met] });
  expect(marks.filter((mark) => mark.kind === "meeting")).toEqual([
    expect.objectContaining({ title: "Security review with Raj", words: "Security review." }),
  ]);
});

const FRAME = { behind: 400, now: 360, ahead: 340 };

it("keeps now a place of its own, two on one day in lanes of their own, all of it on the line", () => {
  const marks = marksOf({
    ...NOTHING,
    sections: SECTIONS,
    deals: ["a", "b"].map((name) => ({ name, close: "2026-12-20", page: null })),
  });
  const line = lineOf(marks, NOW, FRAME);
  expect(line.now.to - line.now.from).toBe(360);
  expect(line.now.from).toBeGreaterThanOrEqual(FRAME.behind);
  expect(line.width - line.now.to).toBeGreaterThanOrEqual(FRAME.ahead);
  const [been, coming] = [line.placed.slice(0, 2), line.placed.slice(2)];
  for (const { x } of been) expect(x).toBeLessThan(line.now.from);
  for (const { x } of coming) {
    expect(x).toBeGreaterThan(line.now.to);
    expect(x).toBeLessThan(line.width);
  }
  expect(line.lanes).toBe(2);
  expect(coming.map((one) => one.lane)).toEqual([0, 1]);
});

it("reads a place on the line as the day drawn there, either side of now", () => {
  const line = lineOf(marksOf({ ...NOTHING, sections: SECTIONS }), NOW, FRAME);
  for (const { mark, x } of line.placed)
    expect(Math.abs(line.timeAt(x) - mark.at)).toBeLessThan(60_000);
  expect(line.timeAt((line.now.from + line.now.to) / 2)).toBe(NOW);
  expect(line.timeAt(line.width)).toBeGreaterThan(NOW);
});

it("folds a long quiet into a short stretch that says how long it was", () => {
  const markdown = "- 2025-10-20 · email · First hello.\n- 2026-10-18 · email · Hello again.";
  const line = lineOf(
    marksOf({ ...NOTHING, sections: [{ heading: "Touches", preview: null, markdown }] }),
    NOW,
    FRAME,
  );
  expect(line.quiet.map((one) => one.words)).toEqual(["12 quiet months"]);
  expect(line.width).toBeLessThan(1400);
});

it("knows the source notes a touch cites, so a link to one lights its day", () => {
  const [, pricing] = marksOf({ ...NOTHING, sections: SECTIONS });
  expect(pricing?.sources).toEqual(["raw/a.md"]);
});

it("names a mark on the side it has room, and leaves one with none unnamed", () => {
  const markdown = [
    "- 2026-08-20 · email · Hello.",
    "- 2026-10-21 · email · Pricing asked for.",
    "- 2026-10-22 · email · Pricing sent.",
  ].join("\n");
  const { placed } = lineOf(
    marksOf({ ...NOTHING, sections: [{ heading: "Touches", preview: null, markdown }] }),
    NOW,
    FRAME,
  );
  expect(placed.map((one) => one.side)).toEqual(["after", "before", "before"]);
  for (const one of placed.slice(1)) expect(one.room).toBeGreaterThan(80);
});
