// Routine runs and Atlas's own work through the whole main window: each makes its own cards (a
// result, a question, a stuck card, its approval cards), on Home and Approvals.
import { screen, within, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import type { AskedQuestion } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openCard, openMainWindow, railTo, shownCard, actOf } from "./open-main-window";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { PRICING_DRAFT, reviewingCard } from "./fake-execution-reviews";
import { atlasWork, publishedFile, routineRun } from "./fake-atlas-work";
import { atMidday } from "./midday";

// Its work is seeded minutes ago and read back as today's: at midnight it would be yesterday's.
atMidday();

const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));
const region = async (name: string | RegExp) => within(await shownCard(name));

it("a routine retrying quietly makes no card and needs nothing from the rep", async () => {
  const engine = new FakeEngine();
  routineRun(
    engine,
    "price-watch",
    "Price watch",
    { title: "Price watch", needs_you: false },
    {
      status: "waiting",
      wait_reason: "routine-retry",
      result: "Temporary read failure",
    },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Price watch" })).toBeNull();
  expect(screen.queryByText(/Temporary read failure/)).toBeNull();
  expect(rail().getByRole("button", { name: "Needs you" })).toBeInTheDocument();
});

it("a finished routine's result is a result card on Home with Ask Atlas, never an approval", async () => {
  const engine = new FakeEngine();
  routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline" },
    { result: "Three quiet deals." },
  );
  const { user } = await openMainWindow({ engine });
  const card = await region("Monday pipeline");
  expect(card.getByText("Three quiet deals.")).toBeVisible();
  expect(card.queryByRole("button", { name: /^Approve$/ })).toBeNull();
  await user.click(card.getByRole("button", { name: "Ask Atlas" }));
  await user.type(card.getByRole("textbox", { name: "Ask Atlas about this result" }), "Why?");
  await user.click(card.getByRole("button", { name: "Ask" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "execution.ask")?.params).toEqual({
      task_id: "monday-run",
      text: "Why?",
    }),
  );
  await railTo(user, /^Needs you/);
  expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
  expect(screen.queryByText(/questions? for you/)).not.toBeInTheDocument();
});

// Live 2026-10-22 a question asked of a result came back after a while with nothing on the card
// meanwhile, and the card had no ink key.
it("a question asked of a result shows at once with Atlas's working line until its answer lands", async () => {
  const engine = new FakeEngine();
  const work = routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline" },
    { result: "Three quiet deals." },
  );
  const { user } = await openMainWindow({ engine });
  const card = await region("Monday pipeline");
  const ask = card.getByRole("button", { name: "Ask Atlas" });
  // The card's one ink key, as every card's rightmost is.
  expect(ask).toHaveClass("btn-primary");
  await user.click(ask);
  await user.type(card.getByRole("textbox", { name: "Ask Atlas about this result" }), "Why?");
  await user.click(card.getByRole("button", { name: "Ask" }));

  // At once: the question, and the working line in place of Ask Atlas.
  expect(await card.findByText("Why?")).toBeVisible();
  expect(card.getByRole("status")).toHaveTextContent("Reading your ask.");
  expect(card.queryByRole("button", { name: "Ask Atlas" })).toBeNull();

  // The engine's next read carries the follow-up still going, then its answer.
  const message = (id: number, role: "rep" | "atlas", text: string) => ({
    id,
    role,
    text,
    created_at: 1,
    parts: [],
    interrupted: false,
    compacted: false,
  });
  const followup = {
    ...work.task,
    id: "followup-monday-run",
    status: "running" as const,
  };
  engine.executions.set("monday-run", {
    ...work,
    followups: [followup],
    discussion: [message(1, "rep", "Why?")],
  });
  await waitFor(() => expect(card.getAllByText("Why?")).toHaveLength(1));
  expect(card.getByRole("status")).toHaveTextContent("Reading your ask.");

  engine.executions.set("monday-run", {
    ...work,
    followups: [{ ...followup, status: "completed" }],
    discussion: [message(1, "rep", "Why?"), message(2, "atlas", "Two deals went quiet.")],
  });
  expect(await card.findByText("Two deals went quiet.")).toBeVisible();
  expect(card.queryByRole("status")).toBeNull();
  expect(card.getByRole("button", { name: "Ask Atlas" })).toBeVisible();
});

it("says so when Atlas couldn't answer a question asked of a result", async () => {
  const engine = new FakeEngine();
  const work = routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline" },
    { result: "Three quiet deals." },
  );
  engine.executions.set("monday-run", {
    ...work,
    followups: [{ ...work.task, id: "followup-monday-run", status: "failed" }],
  });
  await openMainWindow({ engine });
  const card = await region("Monday pipeline");
  expect(card.getByRole("alert")).toHaveTextContent("Atlas couldn't answer that. Ask it again.");
  expect(card.queryByRole("status")).toBeNull();
});

it("collects every answer and addresses the selected execution and question version", async () => {
  const engine = new FakeEngine();
  for (const id of ["fifth-monday", "other-routine"])
    routineRun(
      engine,
      id,
      id,
      { title: id, needs_you: true },
      { status: "waiting", wait_reason: "answer", result: "Choose sources." },
    );
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer({
      question_id: `${task_id}:question-v2`,
      questions: [
        {
          question: `Which region for ${task_id}?`,
          options: ["India", "Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
        {
          question: "Which segment?",
          options: ["Enterprise", "Startup"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const replies: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    replies.push(params);
    answer({ accepted: true });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  // Both routines' questions hold their work up: both are under Now, one open at a time.
  expect(await screen.findByText(/^Atlas is stopped on 2 things\./)).toBeInTheDocument();
  const run = within(await openCard(user, "Which region for fifth-monday?"));
  expect(run.getByText("fifth-monday routine")).toBeVisible();
  await user.click(run.getByRole("button", { name: "India" }));
  expect(run.getByText("2 of 2")).toBeInTheDocument();
  expect(run.getByRole("button", { name: "Done" })).toHaveClass("btn-primary");
  expect(replies).toEqual([]);
  // The last question's pick answers them all, as one tap (ESO-101 C4), after its Undo.
  await user.click(run.getByRole("button", { name: "Enterprise" }));
  await waitFor(() => expect(replies).toHaveLength(1));
  expect(replies).toEqual([
    {
      task_id: "fifth-monday",
      question_id: "fifth-monday:question-v2",
      text: "Which region for fifth-monday?: India\nWhich segment?: Enterprise",
    },
  ]);
  expect(engine.calls).not.toContain("prompt.submit");
});

it("a notice opens its work's result card on Approvals, before its document", async () => {
  const engine = new FakeEngine();
  for (const id of ["older-run", "newer-run"])
    routineRun(engine, id, id, { title: id }, { result: `Result for ${id}` });
  let openAlert:
    ((target: import("../../src/contract/generated").NotificationTarget) => void) | undefined;
  await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "mac",
        show: async () => true,
        onOpen: (callback) => {
          openAlert = callback;
          return () => undefined;
        },
      },
    },
  });
  openAlert?.({
    session_id: "job-newer-run",
    execution_id: "newer-run",
    document_id: null,
  });
  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  expect(await screen.findByText("Result for newer-run")).toBeInTheDocument();
  openAlert?.({
    session_id: "job-older-run",
    execution_id: "older-run",
    document_id: "brief-document",
  });
  expect(await screen.findByText("Result for older-run")).toBeInTheDocument();
  expect(screen.queryByText("Result for newer-run")).not.toBeInTheDocument();
});

const readinessQuestion = (engine: FakeEngine) => {
  routineRun(
    engine,
    "lost-access",
    "Monday mail",
    { title: "Monday mail", needs_you: true },
    {
      status: "waiting",
      wait_reason: "answer",
      result: "Reconnect Maya’s account",
    },
  );
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({
      question_id: "readiness:v2",
      questions: [
        {
          question: "Reconnect Maya’s account",
          options: ["I've fixed the access", "Stop this execution"],
          answer_kind: "choice" as const,
        } as AskedQuestion,
      ],
    });
  const replies: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    replies.push(params);
    answer({ accepted: true });
  };
  return replies;
};

it("submits the offered access-repair Stop value without turning it into a continuation", async () => {
  const engine = new FakeEngine();
  const replies = readinessQuestion(engine);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await region("Reconnect Maya’s account");
  // One question: a pick answers it at once, after the click's Undo (0 in tests).
  await user.click(card.getByRole("button", { name: "Stop this execution" }));
  await waitFor(() =>
    expect(replies).toEqual([
      {
        task_id: "lost-access",
        question_id: "readiness:v2",
        text: "Stop this execution",
      },
    ]),
  );
  expect(engine.calls).not.toContain("task.continue");
});

it("holds a sent answer five seconds with Undo, then says what the user said", async () => {
  const engine = new FakeEngine();
  const replies = readinessQuestion(engine);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await region("Reconnect Maya’s account");
  setPressUndoMs(5_000);
  // A pick is the answer: it waits out its Undo with no Answer key pressed.
  await user.click(await screen.findByRole("button", { name: "Stop this execution" }));
  expect(
    await screen.findByText(/Telling Atlas “Stop this execution” in \d s/),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Undo" }));
  expect(replies).toEqual([]);
  setPressUndoMs(0);
  await user.click(await screen.findByRole("button", { name: "Stop this execution" }));
  await waitFor(() => expect(replies).toHaveLength(1));
  expect(await screen.findByText(/You said “Stop this execution”/)).toBeInTheDocument();
});

it("a result's file opens on What Atlas did, the file beside everything Atlas did", async () => {
  const engine = new FakeEngine();
  const file = publishedFile(engine, "monday-run", "Quiet deals.md");
  routineRun(
    engine,
    "monday-run",
    "Monday pipeline",
    { title: "Monday pipeline", files: [file] },
    { result: "Three quiet deals." },
  );
  const { user } = await openMainWindow({ engine });
  const card = await region("Monday pipeline");
  await user.click(
    within(card.getByRole("group", { name: "Quiet deals.md" })).getByRole("button", {
      name: "Open",
    }),
  );
  expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
  expect(screen.getByRole("region", { name: "What Atlas did: Everything" })).toBeInTheDocument();
  expect(await screen.findByRole("article", { name: /Quiet deals\.md/ })).toBeInTheDocument();
  const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
  await waitFor(() =>
    expect(crumbs.querySelector('[aria-current="page"]')).toHaveTextContent("Quiet deals.md"),
  );
});

it("shows useful event communication without leaking background model text", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "pilot-event",
    {
      category: "grow",
      evidence: ["The customer requested the pilot handoff in today’s email."],
      category_reason: "A successful pilot can advance the relationship.",
      communication: "The customer handoff is ready for your review.",
      title: "Pilot handoff",
    },
    {
      result: "PRIVATE background bookkeeping",
      checkpoint: "PRIVATE internal checkpoint",
    },
  );
  const { user } = await openMainWindow({ engine });
  const card = await region("Pilot handoff");
  expect(card.getByText("The customer handoff is ready for your review.")).toBeVisible();
  // No figure behind it, so it is an Answer (on its row, which the opened body sits under) and
  // Atlas's reason stays its own.
  expect(screen.getByRole("button", { name: actOf("Pilot handoff") })).toHaveTextContent("Answer");
  expect(card.queryByText(/A successful pilot can advance the relationship/)).toBeNull();
  await user.click(card.getByText("Why"));
  expect(
    card.getByText("The customer requested the pilot handoff in today’s email."),
  ).toBeVisible();
  expect(screen.queryByText(/PRIVATE/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Approve$/ })).not.toBeInTheDocument();
});

it("labels each result by its own category, on the card and on its line", async () => {
  const engine = new FakeEngine();
  for (const [id, title, category] of [
    ["pilot", "Pilot proposal", "grow"],
    ["invoice", "Invoice fee", "save"],
  ] as const)
    atlasWork(engine, id, {
      category,
      estimate: {
        amount_cents: 1_200_000,
        currency: "USD",
        basis: title,
        how: "12 seats × $1,000 a year",
        source: `${title} in the CRM`,
      },
      communication: `${title} is ready.`,
      evidence: ["Same fact.", "Same fact."],
      title,
      // Today, the pilot newest.
      scheduled_at: Math.floor(Date.now() / 1000) - (id === "pilot" ? 0 : 1),
    });
  const { user } = await openMainWindow({ engine });
  const shown = await region("Pilot proposal");
  // Its tag is on its row, which the opened body sits under.
  expect(screen.getByRole("button", { name: actOf("Pilot proposal") })).toHaveTextContent("Grow");
  await user.click(shown.getByText("Why"));
  expect(shown.getAllByText("Same fact.")).toHaveLength(2);
  expect(screen.getByRole("button", { name: actOf("Invoice fee") })).toHaveTextContent("Save");
  const pilot = engine.executions.get("pilot");
  if (!pilot) throw new Error("Expected the pilot card");
  engine.executions.set("pilot", {
    ...pilot,
    communication: "Pilot proposal was revised.",
  });
  expect(await shown.findByText("Pilot proposal was revised.")).toBeVisible();
});

it("Not now sets a result aside through its own work without approving an action", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "invoice-review", {
    category: "save",
    category_reason: "Avoid a verified late fee.",
    communication: "The invoice is ready for your review.",
    title: "Invoice review",
  });
  const { user } = await openMainWindow({ engine });
  const card = await region("Invoice review");
  expect(screen.getByRole("button", { name: actOf("Invoice review") })).toHaveTextContent("Answer");
  await user.click(card.getByRole("button", { name: "Not now" }));
  await waitFor(() =>
    expect(screen.queryByText("The invoice is ready for your review.")).not.toBeInTheDocument(),
  );
  expect(
    engine.requests.find((request) => request.method === "execution.attention")?.params,
  ).toMatchObject({ task_id: "invoice-review", action: "not_now" });
  expect(engine.calls).not.toContain("approval.decide");
  expect(engine.calls).not.toContain("task.stop");
});

it("Dismiss takes a result off for good, and a refusal says why and keeps it", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "opportunity", {
    communication: "Wingtip might want the 40-seat plan.",
    title: "Wingtip opportunity",
  });
  atlasWork(engine, "obligation", {
    communication: "The Globex contract renews Friday.",
    title: "Globex renewal",
    // Earlier today.
    scheduled_at: Math.floor(Date.now() / 1000) - 60,
  });
  const { user } = await openMainWindow({ engine });
  await user.click(
    (await region("Wingtip opportunity")).getByRole("button", {
      name: "Dismiss",
    }),
  );
  const next = await region("Globex renewal");
  expect(screen.queryByRole("region", { name: "Wingtip opportunity" })).toBeNull();
  expect(engine.executions.get("opportunity")?.dismissed).toBe(true);
  // The engine let the work go meanwhile: Dismiss is refused.
  engine.tasks.delete("obligation");
  await user.click(next.getByRole("button", { name: "Dismiss" }));
  expect(await next.findByRole("alert")).toHaveTextContent("This card is no longer kept.");
  expect(next.getByText("The Globex contract renews Friday.")).toBeVisible();
});

it("an event card's review is its own card on Home, with the work's about line, decided there", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const { user } = await openMainWindow({ engine });
  const review = await region(PRICING_DRAFT.summary);
  expect(review.getByText(/Here is the pricing we discussed/)).toBeVisible();
  // Work no app item or routine started has no about line: no vague words for it.
  expect(review.queryByText(/From something in your apps/)).toBeNull();
  expect(screen.getAllByRole("region", { name: PRICING_DRAFT.summary })).toHaveLength(1);
  // Its fields are edited in place there.
  expect(review.getByRole("textbox", { name: /Subject/i })).toBeVisible();
  await user.click(await review.findByRole("button", { name: "Send" }));
  await waitFor(() =>
    expect(engine.decisions).toMatchObject([
      expect.objectContaining({ approval_id: "draft-1", decision: "approve" }),
    ]),
  );
  // The result is its own row, never holding the review card in it (Rule A: one open at a time).
  const result = await region("Pricing follow-up");
  expect(result.queryByRole("region", { name: PRICING_DRAFT.summary })).toBeNull();
});

it("an event card's review is in the Approvals stack once, and Discard decides it", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const review = await region(PRICING_DRAFT.summary);
  expect(screen.getAllByRole("region", { name: PRICING_DRAFT.summary })).toHaveLength(1);
  expect(screen.queryByRole("region", { name: actOf("Pricing follow-up") })).toBeNull();
  await user.click(review.getByRole("button", { name: "Discard" }));
  await waitFor(() =>
    expect(engine.decisions).toMatchObject([
      expect.objectContaining({ approval_id: "draft-1", decision: "dismiss" }),
    ]),
  );
});

it("Home shows a routine's blocker as holding Atlas's work up and its finished result in Today's output, not its quiet retry", async () => {
  const engine = new FakeEngine();
  routineRun(
    engine,
    "monday-sign-in",
    "CRM sync",
    { title: "CRM sign-in needed", needs_you: true },
    {
      status: "waiting",
      wait_reason: "sign-in",
      result: "Sign in to the CRM.",
    },
  );
  routineRun(
    engine,
    "monday-quiet",
    "Price watch",
    { title: "Price watch" },
    {
      status: "waiting",
      wait_reason: "routine-retry",
      result: "Temporary read failure",
    },
  );
  routineRun(
    engine,
    "monday-done",
    "Monday pipeline",
    { title: "Monday pipeline" },
    { result: "Three quiet deals." },
  );
  await openMainWindow({ engine });
  const needs = within(await screen.findByRole("region", { name: "Stopping Atlas" }));
  expect(await needs.findByRole("region", { name: "CRM sign-in needed" })).toBeVisible();
  expect(screen.getByText(/^Atlas is stopped on 1 thing\./)).toBeInTheDocument();
  // Its finished result is a line in Today's output, opening in place.
  const output = within(screen.getByRole("region", { name: "Today" }));
  expect(output.getByRole("button", { name: actOf("Monday pipeline") })).toBeVisible();
  expect(await shownCard("Monday pipeline")).toBeVisible();
  expect(screen.queryByText("Price watch")).not.toBeInTheDocument();
});

it("opens the file a card's own work prepared without approving anything", async () => {
  const engine = new FakeEngine();
  const file = publishedFile(engine, "pricing-review", "pricing.md");
  atlasWork(engine, "pricing-review", {
    category: "grow",
    communication: "The pricing follow-up is written.",
    prepared_files: [file.id],
    files: [file, publishedFile(engine, "pricing-review", "scratch.md")],
    title: "Pricing follow-up",
  });
  const { user } = await openMainWindow({ engine });
  const card = await region("Pricing follow-up");
  // Only the file its words link, not every file the work made along the way.
  expect(card.queryByRole("group", { name: "scratch.md" })).toBeNull();
  await user.click(
    within(card.getByRole("group", { name: "pricing.md" })).getByRole("button", { name: "Open" }),
  );
  expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
  expect(engine.calls).not.toContain("approval.decide");
});

it("answers a helper's question on its own card without exposing private work", async () => {
  const engine = new FakeEngine();
  const parent = atlasWork(
    engine,
    "proposal-parent",
    { title: "Choose the proposal term", needs_you: true },
    {
      status: "waiting",
      wait_reason: "children",
      instruction: "PRIVATE parent investigation",
    },
  );
  engine.tasks.set("proposal-helper", {
    ...parent.task,
    id: "proposal-helper",
    session_id: "private-helper",
    parent_id: parent.id,
    instruction: "PRIVATE delegated investigation",
    wait_reason: "answer",
  });
  engine.handlers["task.questions"] = ({ task_id }, { answer }) =>
    answer({
      question_id: task_id === "proposal-helper" ? "helper-choice-v1" : null,
      questions:
        task_id === "proposal-helper"
          ? [
              {
                question: "The proposal is prepared. Which term should it use?",
                options: ["One year", "Three years"],
                answer_kind: "choice" as const,
              } as AskedQuestion,
            ]
          : [],
    });
  const replies: unknown[] = [];
  engine.handlers["task.answer"] = (params, { answer }) => {
    replies.push(params);
    answer({ accepted: true });
  };
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await region("The proposal is prepared. Which term should it use?");
  await user.click(card.getByRole("button", { name: "One year" }));
  await waitFor(() =>
    expect(replies).toEqual([
      {
        task_id: "proposal-helper",
        question_id: "helper-choice-v1",
        text: "One year",
      },
    ]),
  );
  expect(screen.queryByText(/PRIVATE/)).not.toBeInTheDocument();
  expect(engine.calls).not.toContain("prompt.submit");
});

it("a routine that checks in sits open on Approvals, says what it did and continues", async () => {
  const engine = new FakeEngine();
  const words = "I've reviewed 40 of 90 deals; 50 are left. Shall I keep going?";
  routineRun(
    engine,
    "long-review",
    "Deal review",
    { title: "Deal review" },
    {
      status: "waiting",
      wait_reason: "check-in",
      result: words,
      checkpoint: words,
      checkpoint_generation: 4,
    },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const run = await region("Deal review");
  expect(run.getByText("Paused")).toBeVisible();
  expect(run.getByText(words)).toBeVisible();
  await user.click(run.getByRole("button", { name: "Continue" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
      task_id: "long-review",
    }),
  );
});
