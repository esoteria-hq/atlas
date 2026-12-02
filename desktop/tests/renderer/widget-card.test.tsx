// Atlas's SendToUser widget in a chat: the question card with its options, its help line, a box for
// the user's own words only when Atlas allowed them, and a pick answered as the user's next message
// (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md).
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AskedQuestion, TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const WHO_FIRST: AskedQuestion = {
  presentation: "widget",
  question: "Who should I reach first?",
  options: ["Founders", "Sales leaders", "Delete the list"],
  answer_kind: "choice",
  danger: "Delete the list",
  help_text: "Your list has 40 people.",
  allow_custom: false,
  dismiss_on_move_on: false,
};

async function asked(question: AskedQuestion) {
  const engine = new FakeEngine();
  const task: TaskView = {
    steps: [],
    id: "t1",
    session_id: "acme",
    instruction: "Run outreach for me",
    parent_id: null,
    status: "waiting",
    wait_reason: "answer",
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
  engine.tasks.set(task.id, task);
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({ question_id: "widget-1", questions: [question] });
  engine.seed(
    "acme",
    [
      ["rep", "Run outreach for me"],
      ["atlas", "I found the product story, but no target segment."],
    ],
    "Acme",
  );
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("I found the product story, but no target segment.");
  const card = await screen.findByRole("region", { name: question.question });
  return { ...page, engine, card };
}

it("a widget shows as a question card with its options and its help line", async () => {
  const { card } = await asked(WHO_FIRST);

  const options = within(card).getByRole("group", { name: "Who should I reach first?" });
  expect(
    within(options)
      .getAllByRole("button")
      .map((option) => option.textContent),
  ).toEqual(["AFounders", "BSales leaders", "CDelete the list"]);
  expect(within(card).getByText("Your list has 40 people.")).toBeInTheDocument();
  // No allowCustom: only its options answer it.
  expect(within(card).queryByRole("textbox")).toBeNull();
});

it("a single pick immediately goes as the user's next message", async () => {
  const { card, engine, user } = await asked(WHO_FIRST);

  await user.click(within(card).getByRole("button", { name: "Founders" }));
  await waitFor(() => expect(engine.calls).toContain("task.answer"));

  const run = await engine.nextRun();
  expect(run.prompt).toBe("Founders");
  expect(engine.calls).toContain("task.answer");
});

// The own-answer box opens from "Something else…", as Grok Bot's (the user, 2026-11-06).
it("with allowCustom the user may write their own answer behind Something else", async () => {
  const { card, engine, user } = await asked({ ...WHO_FIRST, allow_custom: true });

  expect(within(card).queryByRole("textbox", { name: "Or write your own answer" })).toBeNull();
  await user.click(within(card).getByRole("button", { name: "Something else…" }));
  await user.type(
    within(card).getByRole("textbox", { name: "Or write your own answer" }),
    "CFOs first{Enter}",
  );

  const run = await engine.nextRun();
  expect(run.prompt).toBe("CFOs first");
});

it("shows each option's explanation and preserves recommended and destructive choices", async () => {
  const { card } = await asked({
    ...WHO_FIRST,
    option_details: {
      Founders: { description: "They own the budget.", style: "primary" },
      "Sales leaders": { description: "Remove inactive contacts.", style: "danger" },
      "Delete the list": { description: "Remove every contact.", style: "danger" },
    },
  });
  const founders = within(card).getByRole("button", { name: "Founders" });
  expect(founders).toHaveAccessibleDescription("They own the budget.");
  expect(within(founders).getByText("Founders")).toHaveClass("font-medium");
  for (const label of ["Sales leaders", "Delete the list"]) {
    const option = within(card).getByRole("button", { name: label });
    expect(within(option).getByText(label)).toHaveClass("text-warn");
  }
  expect(within(card).getByText("Remove inactive contacts.")).toBeVisible();
  expect(within(card).getByText("Remove every contact.")).toBeVisible();
});

it("several widget picks wait for Answer", async () => {
  const { card, engine, user } = await asked({ ...WHO_FIRST, multi_select: true });
  await user.click(within(card).getByRole("button", { name: "Founders" }));
  await user.click(within(card).getByRole("button", { name: "Sales leaders" }));
  expect(engine.calls).not.toContain("task.answer");
  await user.click(within(card).getByRole("button", { name: "Answer" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Founders\nSales leaders");
});

// Live 2026-11-03 the picks filled the own-answer box ("MarcusPriya"), and typing there edited them.
it("several picks stay out of the own-answer box, and words written there go with them", async () => {
  const { card, engine, user } = await asked({
    ...WHO_FIRST,
    multi_select: true,
    allow_custom: true,
  });
  await user.click(within(card).getByRole("button", { name: "Founders" }));
  await user.click(within(card).getByRole("button", { name: "Sales leaders" }));
  await user.click(within(card).getByRole("button", { name: "Something else…" }));
  const own = within(card).getByRole("textbox", { name: "Or write your own answer" });
  expect(own).toHaveValue("");
  await user.type(own, "CFOs too");
  expect(within(card).getByRole("button", { name: "Founders" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await user.click(within(card).getByRole("button", { name: "Answer" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Founders\nSales leaders\nCFOs too");
});

// Live 2026-11-03 Answer with nothing picked looked pressable and did nothing at all.
it("Answer waits, unpressable, until something is picked", async () => {
  const { card, engine, user } = await asked({ ...WHO_FIRST, multi_select: true });
  expect(within(card).getByRole("button", { name: "Answer" })).toBeDisabled();
  expect(engine.calls).not.toContain("task.answer");
  await user.click(within(card).getByRole("button", { name: "Founders" }));
  expect(within(card).getByRole("button", { name: "Answer" })).toBeEnabled();
});

it("a legacy question still waits for Answer after one pick", async () => {
  const { card, engine, user } = await asked({ ...WHO_FIRST, presentation: "question" });
  await user.click(within(card).getByRole("button", { name: "Founders" }));
  expect(engine.calls).not.toContain("task.answer");
  await user.click(within(card).getByRole("button", { name: "Answer" }));
  const run = await engine.nextRun();
  expect(run.prompt).toBe("Founders");
});
