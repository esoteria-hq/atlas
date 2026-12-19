// Not now and Dismiss on every card.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { setAsideWords } from "../../src/shared/card-outcome";
import { clearUndo, runUndo } from "../../src/renderer/store/undo";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { PRICING_DRAFT, reviewingCard } from "./fake-execution-reviews";
import {
  openCard,
  openMainWindow,
  railTo,
  searchTo,
  shownCard,
  undoRunsOut,
} from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

afterEach(() => {
  vi.useRealTimers();
  clearUndo();
});

const DRAFT: ApprovalCard = { ...structuredClone(PRICING_DRAFT), session_id: "compose-1" };
const BACK = /^Set aside\. Back (tomorrow |\w+day )?at 8 am\.$/;
const undoSetAside = () =>
  screen.findByRole("button", { name: /^Undo: Set aside\. Back (tomorrow |\w+day )?at 8 am$/ });

it("says when a set-aside card comes back: the morning's clock, and its day when not today", () => {
  const at = (day: number, hour: number, minute = 0) =>
    new Date(2026, 9, day, hour, minute).getTime();
  expect(setAsideWords(at(16, 8) / 1000, at(16, 6))).toBe("Set aside. Back at 8 am.");
  expect(setAsideWords(at(17, 8) / 1000, at(16, 21))).toBe("Set aside. Back tomorrow at 8 am.");
  expect(setAsideWords(at(19, 8, 30) / 1000, at(16, 21))).toBe(
    "Set aside. Back Monday at 8:30 am.",
  );
});

it("says when it comes back on the rep's own clock, not this computer's", () => {
  const morningInKolkata = Date.UTC(2026, 9, 17, 2, 30) / 1000;
  const eveningInKolkata = Date.UTC(2026, 9, 16, 15, 0);
  expect(setAsideWords(morningInKolkata, eveningInKolkata, "Asia/Kolkata")).toBe(
    "Set aside. Back tomorrow at 8 am.",
  );
  const morningInNewYork = Date.UTC(2026, 9, 17, 12, 0) / 1000;
  const nightInNewYork = Date.UTC(2026, 9, 17, 3, 0);
  expect(setAsideWords(morningInNewYork, nightInNewYork, "America/New_York")).toBe(
    "Set aside. Back tomorrow at 8 am.",
  );
  expect(setAsideWords(morningInNewYork, nightInNewYork, "Asia/Kolkata")).toBe(
    "Set aside. Back at 5:30 pm.",
  );
});

it("an approval card's Not now says when it would come back on the rep's clock", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(Date.UTC(2026, 9, 16, 1, 0));
  const engine = new FakeEngine();
  engine.rep = { ...engine.rep, timezone: { name: "Asia/Kolkata", device_id: null } };
  engine.waiting(structuredClone(DRAFT));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard(DRAFT.summary));

  await waitFor(() =>
    expect(card.getByRole("button", { name: "Not now" })).toHaveAttribute("title", "Back at 8 am"),
  );
});

it("an approval card's Not now sets it aside until the morning, says so, and it is back then", async () => {
  const engine = new FakeEngine();
  engine.waiting(structuredClone(DRAFT));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard(DRAFT.summary));

  await user.click(card.getByRole("button", { name: "Not now" }));

  await waitFor(() =>
    expect(screen.queryByRole("region", { name: DRAFT.summary })).not.toBeInTheDocument(),
  );
  expect(engine.decisions).toMatchObject([
    { approval_id: DRAFT.id, decision: "not_now", by: "pressed" },
  ]);
  expect(await undoSetAside()).toBeVisible();
  expect(engine.cards.get(DRAFT.id)?.status).toBe("pending");

  await engineDoes(() => engine.attention.morningCame());
  expect(await shownCard(DRAFT.summary)).toBeVisible();
});

it("a draft card's Discard removes it for good, and no card offers Not interested", async () => {
  const engine = new FakeEngine();
  engine.waiting(structuredClone(DRAFT));
  atlasWork(engine, "pilot", { title: "Pilot proposal", communication: "Wingtip might buy." });
  const { user } = await openMainWindow({ engine });
  expect(await shownCard("Pilot proposal")).toBeVisible();
  expect(screen.queryByText(/Not interested|Remind me in one hour/)).toBeNull();
  await railTo(user, /^Needs you/);
  const card = within(await shownCard(DRAFT.summary));

  await user.click(card.getByRole("button", { name: "Discard" }));

  await waitFor(() => expect(engine.cards.get(DRAFT.id)?.status).toBe("dismissed"));
  expect(engine.decisions).toMatchObject([
    { approval_id: DRAFT.id, decision: "dismiss", by: "pressed" },
  ]);
});

it("a spoken “not now” sets the lit card aside and “dismiss it” dismisses it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.waiting(structuredClone(DRAFT));
  engine.waiting({ ...structuredClone(DRAFT), id: "draft-2", summary: "Email to raj@acme.com" });
  const { user, say } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await shownCard(DRAFT.summary);

  expect(await say("not now")).toMatchObject({
    kind: "acted",
    notice: "Setting it aside.",
  });
  await undoRunsOut();
  expect(await say("dismiss it")).toMatchObject({
    kind: "acted",
    notice: "Dismissing it.",
  });
  await undoRunsOut();

  await waitFor(() =>
    expect(engine.decisions.map(({ decision, by }) => [decision, by])).toEqual([
      ["not_now", "spoken"],
      ["dismiss", "spoken"],
    ]),
  );
});

it("Needs you lists what is set aside, and Bring it back now puts each back (live 2026-10-20)", async () => {
  const engine = new FakeEngine();
  engine.waiting(structuredClone(DRAFT));
  atlasWork(engine, "pilot", { title: "Pilot proposal", communication: "Wingtip might buy." });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const draft = within(await openCard(user, DRAFT.summary));
  await user.click(draft.getByRole("button", { name: "Not now" }));
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: DRAFT.summary })).not.toBeInTheDocument(),
  );

  const aside = within(await screen.findByRole("region", { name: "Set aside" }));
  const row = within(await aside.findByRole("listitem", { name: DRAFT.heading ?? DRAFT.summary }));
  expect(row.getByText(/^Back (tomorrow |\w+day )?at 8 am\.$/)).toBeVisible();
  await user.click(row.getByRole("button", { name: "Bring it back now" }));

  expect(await screen.findByRole("region", { name: DRAFT.summary })).toBeVisible();
  expect(engine.decisions.at(-1)).toMatchObject({
    approval_id: DRAFT.id,
    decision: "back_now",
    by: "pressed",
  });
  await waitFor(() => expect(screen.queryByRole("region", { name: "Set aside" })).toBeNull());
});

it("an Atlas card's Not now says when it comes back", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "pilot", { title: "Pilot proposal", communication: "Wingtip might buy." });
  const { user } = await openMainWindow({ engine });
  const card = within(await shownCard("Pilot proposal"));

  await user.click(card.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Not now" }));

  await waitFor(() =>
    expect(screen.queryByRole("region", { name: "Pilot proposal" })).not.toBeInTheDocument(),
  );
  expect(await undoSetAside()).toBeVisible();
  expect(
    engine.requests.find((request) => request.method === "execution.attention")?.params,
  ).toEqual({ task_id: "pilot", action: "not_now" });
});

it("a question card outside a chat has Not now, which sets it aside until the morning", async () => {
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
        {
          question: "Which region should Atlas look in?",
          options: ["Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await shownCard("Which region should Atlas look in?"));

  await user.click(card.getByRole("button", { name: "Not now" }));

  await waitFor(() =>
    expect(
      screen.queryByRole("region", { name: "Which region should Atlas look in?" }),
    ).not.toBeInTheDocument(),
  );
  expect(await undoSetAside()).toBeVisible();
});

it.each([
  [
    "stuck",
    {
      title: "The pipeline read is stuck",
      needs_you: true,
      stuck: { fix: "try_again" as const, reason: "HubSpot timed out." },
    },
    { status: "waiting" as const, wait_reason: "try-again" },
  ],
  [
    "question",
    { title: "Weekly prospects", needs_you: true },
    { status: "waiting" as const, wait_reason: "answer" },
  ],
])(
  "a %s card's Stop stops its work and takes it off; What Atlas did brings it back",
  async (_kind, card, task) => {
    const engine = new FakeEngine();
    atlasWork(engine, "pipeline", card, task);
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          {
            question: "Which region should Atlas look in?",
            options: ["Europe"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const name = "stuck" in card ? card.title : "Which region should Atlas look in?";
    const shown = within(await screen.findByRole("region", { name }));

    if ("stuck" in card) {
      await user.click(shown.getByRole("button", { name: "More" }));
      await user.click(await screen.findByRole("menuitem", { name: "Stop" }));
    } else {
      await user.click(shown.getByRole("button", { name: "Stop" }));
    }

    await waitFor(() => expect(screen.queryByRole("region", { name })).not.toBeInTheDocument());
    await searchTo(user, "Activity");
    await user.click(await screen.findByRole("tab", { name: /^Dismissed/ }));
    const dismissed = within(await shownCard("Dismissed"));
    const row = within(dismissed.getByRole("listitem", { name: card.title }));
    await user.click(row.getByRole("button", { name: "Bring back" }));
    expect(
      await screen.findByText(
        `Atlas is looking at “${card.title}” again. You'll get a fresh card if it still needs you.`,
      ),
    ).toBeInTheDocument();
  },
);

it("a result's Dismiss takes the approval card its work prepared, and What Atlas did brings both back", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const { user } = await openMainWindow({ engine });
  const result = within(await shownCard("Pricing follow-up"));
  expect(await shownCard(PRICING_DRAFT.summary)).toBeVisible();

  await user.click(result.getByRole("button", { name: "Dismiss" }));

  await waitFor(() => {
    expect(screen.queryByRole("region", { name: "Pricing follow-up" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: PRICING_DRAFT.summary })).not.toBeInTheDocument();
  });
  expect(engine.cards.get(PRICING_DRAFT.id)?.status).toBe("dismissed");

  await searchTo(user, "Activity");
  await user.click(await screen.findByRole("tab", { name: /^Dismissed/ }));
  const dismissed = within(await shownCard("Dismissed"));
  const row = within(dismissed.getByRole("listitem", { name: "Pricing follow-up" }));
  await user.click(row.getByRole("button", { name: "Bring back" }));

  await waitFor(() => expect(screen.queryByRole("region", { name: "Dismissed" })).toBeNull());
  expect(engine.requests.find((request) => request.method === "trail.bring_back")?.params).toEqual({
    card: "atlas",
    id: "pricing-review",
  });
  await railTo(user, "Home");
  expect(await shownCard("Pricing follow-up")).toBeVisible();
  await railTo(user, /^Needs you/);
  expect(await openCard(user, PRICING_DRAFT.summary)).toBeVisible();
});

it("a refused Bring back says the engine's reason on its row", async () => {
  const engine = new FakeEngine();
  engine.attention.dismissed = [
    { card: "approval", id: "gone", heading: "Email to Lee", dismissed_at: Date.now() / 1000 },
  ];
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "Activity");
  await user.click(await screen.findByRole("tab", { name: /^Dismissed/ }));
  const row = within(
    within(await shownCard("Dismissed")).getByRole("listitem", {
      name: "Email to Lee",
    }),
  );

  await user.click(row.getByRole("button", { name: "Bring back" }));

  expect(await row.findByRole("alert")).toHaveTextContent("This card is no longer kept.");
});

it("a card Atlas withdrew says why on its row, and still has Bring back", async () => {
  const engine = new FakeEngine();
  engine.attention.dismissed = [
    {
      card: "atlas",
      id: "dana-reply",
      heading: "Dana wants pricing",
      dismissed_at: Date.now() / 1000,
      withdrawn_reason: "You replied to Dana yourself in Gmail.",
    },
  ];
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "Activity");
  await user.click(await screen.findByRole("tab", { name: /^Dismissed/ }));
  const row = within(
    within(await shownCard("Dismissed")).getByRole("listitem", {
      name: "Dana wants pricing",
    }),
  );

  expect(row.getByText("Withdrawn by Atlas")).toBeVisible();
  expect(row.getByText("You replied to Dana yourself in Gmail.")).toBeVisible();
  expect(row.getByRole("button", { name: "Bring back" })).toBeEnabled();
});

it("a Bring back the engine didn't take says so on its row, which stays", async () => {
  const engine = new FakeEngine();
  engine.attention.dismissed = [
    { card: "approval", id: "lee", heading: "Email to Lee", dismissed_at: Date.now() / 1000 },
  ];
  engine.attention.bringsBack = false;
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "Activity");
  await user.click(await screen.findByRole("tab", { name: /^Dismissed/ }));
  const row = within(
    within(await shownCard("Dismissed")).getByRole("listitem", {
      name: "Email to Lee",
    }),
  );

  await user.click(row.getByRole("button", { name: "Bring back" }));

  expect(await row.findByRole("alert")).toHaveTextContent("Atlas couldn't bring it back.");
  expect(row.getByRole("button", { name: "Bring back" })).toBeEnabled();
});

it("in a chat, a card set aside stays in its place, says when it's back and can come back now", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Email Priya{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete("call-1", "DraftExternalMessage", true, "Proposed.");
    run.proposeCard("call-1", { ...structuredClone(DRAFT), session_id: run.sessionId });
    run.complete("It waits for your yes.");
  });
  const card = within(await shownCard(DRAFT.summary));

  await opened.user.click(card.getByRole("button", { name: "Not now" }));

  expect(await undoSetAside()).toBeVisible();
  expect(card.queryByRole("button", { name: "Send" })).toBeNull();
  expect(card.getByText(BACK)).toBeVisible();
  expect(card.getByRole("button", { name: "Bring it back now" })).toBeVisible();
  await engineDoes(() => engine.attention.morningCame());
  expect(await card.findByRole("button", { name: "Send" })).toBeVisible();
  expect(card.queryByText(BACK)).toBeNull();
});

it("an approval card's set-aside toast has Undo, which brings the card back at once", async () => {
  const engine = new FakeEngine();
  engine.waiting(structuredClone(DRAFT));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await user.click(within(await shownCard(DRAFT.summary)).getByRole("button", { name: "Not now" }));
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: DRAFT.summary })).not.toBeInTheDocument(),
  );

  await user.click(await undoSetAside());

  expect(await shownCard(DRAFT.summary)).toBeVisible();
  expect(engine.decisions.at(-1)).toMatchObject({
    approval_id: DRAFT.id,
    decision: "back_now",
    by: "pressed",
  });
  const draft = engine.cards.get(DRAFT.id);
  expect(
    draft?.lifecycle.status === "pending" ? draft.lifecycle.set_aside_until : undefined,
  ).toBeNull();
  await waitFor(() => expect(screen.queryByRole("region", { name: "Set aside" })).toBeNull());
});

it("an Atlas card's set-aside toast has Undo, which brings the card back at once", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "pilot", { title: "Pilot proposal", communication: "Wingtip might buy." });
  const { user } = await openMainWindow({ engine });
  await user.click(within(await shownCard("Pilot proposal")).getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Not now" }));
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: "Pilot proposal" })).not.toBeInTheDocument(),
  );

  await user.click(await undoSetAside());

  expect(await shownCard("Pilot proposal")).toBeVisible();
  expect(
    engine.requests.filter((request) => request.method === "execution.attention").at(-1)?.params,
  ).toEqual({ task_id: "pilot", action: "back_now" });
});

it("a question card's set-aside toast has Undo, which brings the same question back", async () => {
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
        {
          question: "Which region should Atlas look in?",
          options: ["Europe"],
          answer_kind: "choice" as const,
          presentation: "question",
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const asked = "Which region should Atlas look in?";
  await user.click(within(await shownCard(asked)).getByRole("button", { name: "Not now" }));
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: asked })).not.toBeInTheDocument(),
  );
  const [notNow] = engine.requests.filter((request) => request.method === "execution.attention");

  await user.click(await undoSetAside());

  expect(await shownCard(asked)).toBeVisible();
  expect(
    engine.requests.filter((request) => request.method === "execution.attention").at(-1)?.params,
  ).toEqual({ ...notNow?.params, action: "back_now" });
});

it("in a chat, the set-aside toast's Undo gives the card its keys back", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Email Priya{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete("call-1", "DraftExternalMessage", true, "Proposed.");
    run.proposeCard("call-1", { ...structuredClone(DRAFT), session_id: run.sessionId });
    run.complete("It waits for your yes.");
  });
  const card = within(await shownCard(DRAFT.summary));
  await opened.user.click(card.getByRole("button", { name: "Not now" }));
  expect(await card.findByRole("button", { name: "Bring it back now" })).toBeVisible();

  await opened.user.click(await undoSetAside());

  expect(await card.findByRole("button", { name: "Send" })).toBeVisible();
  expect(card.queryByText(BACK)).toBeNull();
  expect(engine.decisions.at(-1)).toMatchObject({ approval_id: DRAFT.id, decision: "back_now" });
});

it("closing a set-aside toast with Close notification hides it immediately while ⌘Z still brings the card back", async () => {
  const engine = new FakeEngine();
  engine.waiting(structuredClone(DRAFT));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await user.click(within(await shownCard(DRAFT.summary)).getByRole("button", { name: "Not now" }));
  expect(await undoSetAside()).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Close notification" }));
  expect(screen.queryByRole("button", { name: /^Undo: Set aside/ })).toBeNull();

  await act(() => runUndo());
  expect(await shownCard(DRAFT.summary)).toBeVisible();
});
