// What the words in the box are about: the starts they name and the area they call.
import { describe, expect, it } from "vitest";
import { AREAS, BUSINESS } from "../../src/renderer/app/work/areas";
import { areaCalled, matchedFirst, matchStarts } from "../../src/renderer/app/work/match-starts";

const start = (id: string, title: string, say = "") => ({ id, title, say });
const STARTS = [
  start("pay", "Payments matched to invoices", "Match my payments to my invoices"),
  start("cash", "Cash for the next 13 weeks", "Forecast my cash"),
  start("chase", "Quiet deals chased", "Find deals with no activity"),
];
const called = (said: string) =>
  BUSINESS[
    areaCalled(
      BUSINESS,
      BUSINESS.map((area) => matchStarts(area.starters, said)),
      said,
    )
  ]?.id ?? null;

describe("the starts some words name", () => {
  it("are found by the start of a word, one or many, the title counting for more", () => {
    expect([...matchStarts(STARTS, "chase the unpaid invoice")]).toEqual([
      ["pay", 2],
      ["chase", 2],
    ]);
    expect([...matchStarts(STARTS, "forecast")]).toEqual([["cash", 1]]);
  });

  it("are none for words that say nothing, or too few letters", () => {
    for (const said of ["", "what should I do", "in my", "ca"])
      expect(matchStarts(STARTS, said).size).toBe(0);
  });

  it("stand first, the rest in the order they were", () => {
    expect(matchedFirst(STARTS, matchStarts(STARTS, "deals")).map((one) => one.id)).toEqual([
      "chase",
      "pay",
      "cash",
    ]);
  });
});

describe("the area some words are about", () => {
  it.each([
    ["chase the unpaid invoice", "finance"],
    ["who is in the pipeline", "sales"],
    ["what did competitors change", "marketing"],
    ["compare two vendors", "operations"],
  ])("%s: %s", (said, area) => expect(called(said)).toBe(area));

  it("is none for words about nothing here", () => {
    expect(called("hello there")).toBeNull();
    expect(AREAS.length).toBeGreaterThan(BUSINESS.length);
  });
});
