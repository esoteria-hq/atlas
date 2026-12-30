// Every card of Atlas's own work has the same parts in the same places.
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openCard, openMainWindow, railTo, shownCard, openWaiting } from "./open-main-window";

const before = (first: HTMLElement, second: HTMLElement) =>
  expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

it("a question on Atlas's own card says what happened above it", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "tier",
    {
      title: "Which tier should Priya's quote use?",
      communication: "An earlier result's words, not this question's.",
      needs_you: true,
    },
    { status: "waiting", wait_reason: "answer" },
  );
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "q-1",
      happened: "The quote and the reply are drafted; only the tier is missing.",
      questions: [
        {
          question: "Which tier should Priya's quote use?",
          options: ["Starter", "Growth"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard("Which tier should Priya's quote use?"));
  const happened = card.getByText(/only the tier is missing/);
  before(happened, card.getByText("Starter"));
  expect(card.queryByText(/An earlier result/)).toBeNull();
});

function twoQuestions(engine: FakeEngine) {
  const ask = (id: string, title: string, extra: object) => {
    atlasWork(
      engine,
      id,
      { title, needs_you: true, ...extra },
      { status: "waiting", wait_reason: "answer" },
    );
  };
  ask("tier", "Which tier should Priya's quote use?", {
    category: "grow",
    worth: {
      deal_id: "deal-acme",
      amount_cents: 4_000_000,
      currency: "USD",
      book: "grow" as const,
      basis: "Acme pilot",
      how: "Acme's open deal, $40,000 at Proposal",
      source: "HubSpot deal 18273645",
      by: "atlas" as const,
    },
  });
  ask("lunch", "Which day suits Dana for lunch?", {});
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer({
      question_id: `q-${task_id}`,
      questions: [
        {
          question:
            task_id === "tier"
              ? "Which tier should Priya's quote use?"
              : "Which day suits Dana for lunch?",
          options: ["One", "Two"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
}

const tagOf = (card: HTMLElement) => card.querySelector("[data-card-top]")?.textContent ?? "";

const answerTags = (card: HTMLElement) =>
  within(card)
    .queryAllByText("Answer")
    .filter((said) => !said.closest("button"));

describe.each([
  ["on Needs you", true],
  ["on Home", false],
])("a question of Atlas's work %s carries its tag", (_, needsYou) => {
  it("its figure's when its work reaches a deal, and no Answer badge when unpriced", async () => {
    const engine = new FakeEngine();
    twoQuestions(engine);
    const { user } = await openMainWindow({ engine });
    if (needsYou) await railTo(user, /^Needs you/);
    // Home holds the first alone.
    if (!needsYou) {
      await openWaiting();
      const first = await shownCard("Which day suits Dana for lunch?");
      expect(answerTags(first)).toEqual([]);
      return;
    }
    const tier = await openCard(user, "Which tier should Priya's quote use?");
    expect(tagOf(tier)).toContain("$40,000");
    expect(answerTags(tier)).toEqual([]);
    const lunch = await openCard(user, "Which day suits Dana for lunch?");
    expect(tagOf(lunch)).not.toContain("Answer");
    expect(answerTags(lunch)).toEqual([]);
  });
});

it("a stuck card the engine raised doesn't show an earlier result as what happened", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "inbox",
    {
      title: "Atlas can't keep reading your inbox",
      communication: "Last week's summary of your inbox.",
      needs_you: true,
      stuck: { fix: "try_again", reason: "Atlas has failed at reading your inbox for a day." },
    },
    { status: "waiting", wait_reason: "try-again" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard("Atlas can't keep reading your inbox"));
  expect(card.getByText(/failed at reading your inbox/)).toBeVisible();
  expect(card.queryByText("Last week's summary of your inbox.")).toBeNull();
});
