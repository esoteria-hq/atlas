// Every card of Atlas's own work has the same parts in the same places: its heading, what happened,
// a result's suggested next step on its own "Your move" line, then what it rests on under "Why".
import { within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openCard, openMainWindow, railTo, shownCard } from "./open-main-window";

const before = (first: HTMLElement, second: HTMLElement) =>
  expect(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

it("a result says what happened, then the rep's next move, then why", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "deck", {
    title: "Send Priya the Acme pricing deck by Friday",
    communication: "Priya asked for the updated deck before Friday's call. I drafted a reply.",
    your_move: "Check the reply and send it.",
    evidence: ["Priya's email, Tue 9:48 am"],
  });
  await openMainWindow({ engine });
  const card = within(await shownCard("Send Priya the Acme pricing deck by Friday"));
  const happened = card.getByText(/Priya asked for the updated deck/);
  const move = card.getByText("Check the reply and send it.");
  expect(card.getByText("Your move")).toBeVisible();
  before(happened, move);
  before(move, card.getByText("Why"));
});

it("a result with no next move has no Your move line", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "quiet", {
    title: "Acme renewed for another year",
    communication: "Acme signed the renewal this morning.",
  });
  await openMainWindow({ engine });
  const card = within(await shownCard("Acme renewed for another year"));
  expect(card.getByText("Acme signed the renewal this morning.")).toBeVisible();
  expect(card.queryByText("Your move")).toBeNull();
});

it("a stuck card says what its fix lets Atlas finish under its heading, then what happened", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "hubspot",
    {
      title: "Check the Acme deal before Priya's follow-up goes",
      communication: "I drafted the follow-up to Priya.",
      needs_you: true,
      stuck_reason: "Connect HubSpot and I'll check the deal before you send.",
      stuck_fix: "connect",
      stuck_connector: "hubspot",
      stuck_by_atlas: true,
    },
    { status: "waiting", wait_reason: "blocked" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard("Check the Acme deal before Priya's follow-up goes"));
  // The reason is the paused card's one line under its heading (issues/05 of home-today-output).
  const happened = card.getByText("I drafted the follow-up to Priya.");
  before(card.getByText(/Connect HubSpot and I.ll check the deal/), happened);
});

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

/** Two questions of Atlas's work waiting on the user: one whose work reaches a $40,000 deal, one
 * with no figure behind it. */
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

/** A question card's top line, which its tag ends as every card on Needs you's does (it names
 * where the work came from, so not "Question"). */
const tagOf = (card: HTMLElement) => card.querySelector("[data-card-top]")?.textContent ?? "";

/** The grey Answer a card says outside its keys. */
const answerTags = (card: HTMLElement) =>
  within(card)
    .queryAllByText("Answer")
    .filter((said) => !said.closest("button"));

describe.each([
  ["on Needs you", true],
  ["on Home", false],
])("a question of Atlas's work %s carries its tag", (_, needsYou) => {
  it("its figure's when its work reaches a deal, else Answer, grey, on its top line", async () => {
    const engine = new FakeEngine();
    twoQuestions(engine);
    const { user } = await openMainWindow({ engine });
    if (needsYou) await railTo(user, /^Needs you/);
    const tier = await openCard(user, "Which tier should Priya's quote use?");
    expect(tagOf(tier)).toContain("$40,000");
    expect(answerTags(tier)).toEqual([]);
    const lunch = await openCard(user, "Which day suits Dana for lunch?");
    expect(tagOf(lunch)).toContain("Answer");
    expect(answerTags(lunch)).toHaveLength(1);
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
      stuck_reason: "Atlas has failed at reading your inbox for a day.",
      stuck_fix: "try_again",
    },
    { status: "waiting", wait_reason: "try-again" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard("Atlas can't keep reading your inbox"));
  expect(card.getByText(/failed at reading your inbox/)).toBeVisible();
  expect(card.queryByText("Last week's summary of your inbox.")).toBeNull();
});
