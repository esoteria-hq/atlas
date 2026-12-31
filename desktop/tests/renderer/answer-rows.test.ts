// How many answers stand side by side in a question's tray.
import { expect, it } from "vitest";
import { answerRows } from "../../src/renderer/app/cards/answer-rows";

const named = (...words: string[]) => words.map((each) => ({ words: each }));
const LONG = "Write to their new CFO first, with last year's numbers and what changed since then";

it("stands short answers in one row, whatever a chat's card holds of them", () => {
  expect(answerRows(named("Yes", "No"), 664)).toEqual([2]);
  expect(answerRows(named("Yes", "No"), 300)).toEqual([2]);
  expect(answerRows(named("Lisbon", "Austin", "Singapore", "New York", "Online"), 664)).toEqual([
    5,
  ]);
});

it("takes two even rows where one is too tight, and never leaves three as two and one", () => {
  const five = named("Faster close", "Audit ready Scope 3", "Fewer sheets", "One place", "Price");
  expect(answerRows(five, 480)).toEqual([3, 2]);
  expect(answerRows(five.slice(0, 4), 330)).toEqual([2, 2]);
  expect(answerRows(named("Email", "LinkedIn", "Phone"), 250)).toEqual([1, 1, 1]);
});

it("stands long answers one to a row", () => {
  expect(answerRows(named(LONG, LONG, "Wait"), 664)).toEqual([1, 1, 1]);
  expect(answerRows([{ words: "Wait", detail: LONG + LONG }, { words: "Go" }], 300)).toEqual([
    1, 1,
  ]);
});

it("stands in one row until its tray is measured", () => {
  expect(answerRows(named(LONG, LONG, LONG), 0)).toEqual([3]);
});
