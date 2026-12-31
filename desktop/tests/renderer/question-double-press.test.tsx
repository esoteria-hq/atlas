// A double click on an answer answers that question alone: the next one's answers come up under the
// same still pointer.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const asks = (question: string, options: string[]): AskedQuestion => ({
  question,
  options,
  answer_kind: "choice",
  presentation: "question",
});

async function twoSteps() {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "prospects",
    { title: "Weekly prospects", needs_you: true },
    { status: "waiting", wait_reason: "answer" },
  );
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q-1",
      questions: [
        asks("Which region?", ["Europe", "Asia"]),
        asks("Which segment?", ["Enterprise", "Mid-market"]),
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await screen.findByRole("region", { name: "Which region?" });
  const first = await within(card).findByRole("button", { name: "Europe" });
  return { user, engine, first };
}
const answered = (engine: FakeEngine) =>
  engine.requests.some((one) => one.method === "task.answer");

it("takes the second press of a pair for the question before, never for the next", async () => {
  const { user, engine, first } = await twoSteps();
  await user.pointer([{ keys: "[MouseLeft]", target: first }]);
  const next = await screen.findByRole("button", { name: "Enterprise" });
  // The browser counts the second press of a pair, wherever it lands.
  next.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 2 }));
  expect(await screen.findByRole("region", { name: "Which segment?" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Enterprise" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  await user.click(screen.getByRole("button", { name: "Mid-market" }));
  expect(answered(engine)).toBe(true);
});

it("takes a letter pressed twice in a hurry for one answer", async () => {
  const { user, engine, first } = await twoSteps();
  first.focus();
  await user.keyboard("bb");
  expect(await screen.findByRole("region", { name: "Which segment?" })).toBeVisible();
  expect(answered(engine)).toBe(false);
  await user.keyboard("a");
  expect(answered(engine)).toBe(true);
});
