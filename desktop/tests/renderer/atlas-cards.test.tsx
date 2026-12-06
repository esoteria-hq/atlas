// Atlas cards on the desktop, one thing each (spec .scratch/card-system decisions 3, 4, 5, 9, 10):
// a result, a question, a stuck card and an approval card, each with its about line and its
// Grow/Save/Answer tag, never inside another card; Approvals lists what needs the rep, Home those
// first and then the results.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { WAITING } from "../../preview/world-cards";
import { atlasWork, publishedFile, routineRun } from "./fake-atlas-work";
import { moreItems, openCard, openMainWindow, railTo, shownCard, actOf } from "./open-main-window";
import { engineDoes } from "./open-session";
import { atMidday } from "./midday";

// Its work is seeded minutes ago and read back as today's: at midnight it would be yesterday's.
atMidday();

const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));
const SEATS_ESTIMATE = {
  amount_cents: 4_000_000,
  currency: "USD",
  basis: "Wingtip's 40-seat plan",
  how: "40 seats × $1,000 a year",
  source: "Wingtip's careers page, 40 sales roles posted this week",
};
const card = async (name: string | RegExp) => within(await shownCard(name));
/** A result's row on Home, which says where it came from and carries its tag; opened, its body
 * grows under it with no top line or heading of its own. */
const row = (name: string) => screen.getByRole("button", { name: actOf(name) });

describe("a result card", () => {
  it("says where it came from, its heading and words, its files and why, with Answer under them when nothing gives it a figure", async () => {
    const engine = new FakeEngine();
    const file = publishedFile(engine, "monday-run", "Quiet deals.md");
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      communication: "Contoso, Litware and Wingtip haven't replied in two weeks.",
      category: "grow",
      category_reason: "Each quiet deal is pipeline at risk.",
      evidence: ["Contoso last replied 15 days ago."],
      files: [file],
    });
    const { user } = await openMainWindow({ engine });

    const result = await card("Three deals went quiet");
    // Where it came from is in the row's description: the row shows its title (REDESIGN-R5 P4).
    expect(row("Three deals went quiet")).toHaveAccessibleDescription(/Weekly prospects routine/);
    // Its title is said once, on its row.
    expect(result.queryByRole("heading")).toBeNull();
    expect(result.getByText(/haven't replied in two weeks/)).toBeVisible();
    expect(result.getByRole("group", { name: "Quiet deals.md" })).toBeVisible();
    // Grow shows only beside a figure (an open deal or Atlas's estimate); without one, Answer.
    expect(row("Three deals went quiet")).toHaveTextContent("Answer");
    expect(row("Three deals went quiet")).not.toHaveTextContent("Grow");
    expect(result.queryByText(/Each quiet deal is pipeline at risk/)).toBeNull();
    expect(result.queryByText("Contoso last replied 15 days ago.")).not.toBeVisible();
    await user.click(result.getByText("Why"));
    expect(result.getByText("Contoso last replied 15 days ago.")).toBeVisible();
    // No status line, no wrapper, nothing of the run's own.
    expect(result.queryByText(/^(Completed|Done|Latest progress|Working|Needs you)$/)).toBeNull();
    expect(screen.queryByText("PRIVATE run words")).not.toBeInTheDocument();
    expect(result.getByRole("button", { name: "Not now" })).toBeVisible();
    expect(result.getByRole("button", { name: "Dismiss" })).toBeVisible();
  });

  it("opens its file like a chat's file card, on What Atlas did", async () => {
    const engine = new FakeEngine();
    const file = publishedFile(engine, "monday-run", "Quiet deals.md");
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      communication: "Three deals went quiet.",
      files: [file],
    });
    const { user } = await openMainWindow({ engine });
    const shown = within(
      (await card("Three deals went quiet")).getByRole("group", {
        name: "Quiet deals.md",
      }),
    );
    expect(shown.getByText(/Text ·/)).toBeVisible();
    await user.click(shown.getByRole("button", { name: "Open" }));
    expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
    expect(await screen.findByRole("article", { name: /Quiet deals\.md/ })).toBeInTheDocument();
  });

  it("opens a picture its work made large where the card is", async () => {
    const engine = new FakeEngine();
    const made = publishedFile(engine, "monday-run", "rocket.png");
    const file = { ...made, kind: "image" as const, media_type: "image/png" };
    engine.publishedFiles.set(file.id, file);
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Your launch icon is ready",
      communication: "Here is the rocket icon.",
      files: [file],
    });
    const { user } = await openMainWindow({ engine });
    const shown = within(
      (await card("Your launch icon is ready")).getByRole("group", { name: "rocket.png" }),
    );

    await user.click(shown.getByRole("button", { name: "View" }));

    const viewer = await screen.findByRole("dialog", { name: "rocket.png" });
    expect(within(viewer).getByRole("figure", { name: "rocket.png" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "What Atlas did" })).toBeNull();
  });

  it("names the app item its work came from, with Open to it", async () => {
    const engine = new FakeEngine();
    atlasWork(engine, "blocker", {
      title: "Staging is blocked on an API key",
      communication: "ENG-412 waits on a staging API key from you.",
      about: {
        routine: null,
        item: {
          app: "Linear",
          title: "ENG-412 · API key for staging",
          state: "In Progress",
          people: ["Sam Lee"],
          link: "https://linear.app/northwind/issue/ENG-412",
          ref: "ENG-412",
        },
      },
    });
    await openMainWindow({ engine });
    const result = await card("Staging is blocked on an API key");
    // Where it came from is in the row's description: the row shows its title (REDESIGN-R5 P4).
    expect(row("Staging is blocked on an API key")).toHaveAccessibleDescription(/Linear · ENG-412/);
    // Opened, its body keeps the way to the item: its app and short reference, never its whole
    // title (live 2026-10-22), which hover shows.
    expect(result.getByText("Linear · ENG-412")).toHaveAttribute(
      "title",
      "ENG-412 · API key for staging",
    );
    expect(result.getByRole("link", { name: "Open in Linear" })).toHaveAttribute(
      "href",
      "https://linear.app/northwind/issue/ENG-412",
    );
  });

  it("names the meeting its work came from, with nothing to open", async () => {
    // Live 2026-10-20 questions after a call's write-up read "From something in your apps".
    const engine = new FakeEngine();
    atlasWork(engine, "call", {
      title: "Acme wants the pilot dates",
      communication: "Nina asked for the pilot dates on the call.",
      about: {
        routine: null,
        item: {
          app: "Calendar",
          title: "Acme renewal call",
          state: null,
          people: [],
          link: null,
        },
      },
    });
    await openMainWindow({ engine });
    const result = await card("Acme wants the pilot dates");
    // Where it came from is in the row's description: the row shows its title (REDESIGN-R5 P4).
    expect(row("Acme wants the pilot dates")).toHaveAccessibleDescription(/Calendar/);
    expect(row("Acme wants the pilot dates")).not.toHaveTextContent(/From something in your apps/);
    expect(result.queryByText(/From something in your apps/)).toBeNull();
    expect(result.queryByRole("link", { name: /Open in/ })).toBeNull();
  });

  it("shows Atlas's estimate as a deal's figure is, marked an estimate, and an answer grey alone", async () => {
    const engine = new FakeEngine();
    atlasWork(engine, "seats", {
      title: "Wingtip is hiring 40 reps",
      communication: "Wingtip posted 40 sales roles this week.",
      category: "grow",
      category_reason: "A team that size buys seats.",
      estimate: SEATS_ESTIMATE,
    });
    atlasWork(engine, "faq", {
      title: "Acme's security review is done",
      communication: "Acme signed off the security review.",
      category: "answer",
      category_reason: "Answers your question about Acme.",
      // Earlier today.
      scheduled_at: Math.floor(Date.now() / 1000) - 60,
    });
    const { user } = await openMainWindow({ engine });
    const seats = await card("Wingtip is hiring 40 reps");
    // The figure and its book on its row; the tag is a label. How Atlas worked it out is folded
    // under the card's Details (R131), out of sight until it opens.
    expect(row("Wingtip is hiring 40 reps")).toHaveTextContent("$40,000"); // allow-word: rep
    expect(row("Wingtip is hiring 40 reps")).toHaveTextContent("Grow"); // allow-word: rep
    expect(seats.queryByRole("button", { name: /^Grow: / })).toBeNull();
    for (const words of ["Worked out", "40 seats × $1,000 a year"])
      for (const shown of seats.queryAllByText(words)) expect(shown).not.toBeVisible();
    // The older result is a line under the newest; it opens in its place.
    await user.click(screen.getByRole("button", { name: actOf("Acme's security review is done") }));
    const faq = await card("Acme's security review is done");
    // An Answer is the word alone: Atlas's reason for it isn't shown.
    expect(row("Acme's security review is done")).toHaveTextContent("Answer");
    expect(faq.queryByText(/Answers your question about Acme/)).toBeNull();
    expect(faq.queryByText(/\$/)).toBeNull();
  });

  it("shows the open deal the work reaches, and a stuck card does too", async () => {
    const engine = new FakeEngine();
    const worth = {
      deal_id: "deal-acme",
      amount_cents: 4_000_000,
      currency: "USD",
      book: "grow" as const,
      basis: "Acme pilot",
      how: "Acme's open deal, $40,000 at Proposal",
      source: "HubSpot deal 18273645",
      by: "atlas" as const,
    };
    atlasWork(engine, "pilot", {
      title: "Priya asked for the pilot plan",
      communication: "Priya wants the pilot plan by Friday.",
      category: "grow",
      worth,
    });
    atlasWork(
      engine,
      "pilot-stuck",
      {
        title: "Atlas can't read the pilot thread",
        needs_you: true,
        stuck_reason: "Gmail stopped letting Atlas read the thread.",
        stuck_fix: "try_again",
        worth,
      },
      { status: "failed" },
    );
    const { user } = await openMainWindow({ engine });
    await card("Priya asked for the pilot plan");
    expect(row("Priya asked for the pilot plan")).toHaveTextContent("$40,000");
    await railTo(user, /^Needs you/);
    const stuck = await card("Atlas can't read the pilot thread");
    // Paused work's pill says its state alone; its money comes back once it goes on (`pillSays`).
    expect(stuck.getByText("Paused")).toBeVisible();
    expect(stuck.queryByText("$40,000")).toBeNull();
  });

  it("is on Home in Today's output, below what stops Atlas while Atlas is stopped (A-R18), and never on Approvals", async () => {
    const engine = new FakeEngine();
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      communication: "Three deals went quiet.",
    });
    atlasWork(
      engine,
      "lost-hubspot",
      {
        title: "HubSpot stopped letting Atlas in",
        needs_you: true,
        stuck_reason: "HubSpot no longer accepts Atlas's sign-in.",
        stuck_fix: "connect",
        stuck_connector: "hubspot",
      },
      { status: "waiting", wait_reason: "connect" },
    );
    const { user } = await openMainWindow({ engine });
    const needs = await screen.findByRole("region", { name: "Stopping Atlas" });
    const output = await screen.findByRole("region", { name: "Today" });
    expect(
      within(needs).getByRole("region", {
        name: "HubSpot stopped letting Atlas in",
      }),
    ).toBeVisible();
    // A result is a line in Today's output, opening in place. Atlas is stopped here, so what
    // stops it leads Home and Today's output follows (A-R18, FIX-SPEC-AREAS; with no stop, Today
    // leads: home-order.test.tsx).
    expect(
      within(output).getByRole("button", { name: actOf("Three deals went quiet") }),
    ).toBeVisible();
    expect(needs.compareDocumentPosition(output) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(await shownCard("Three deals went quiet")).toBeVisible();

    await railTo(user, /^Needs you/);
    expect(await shownCard("HubSpot stopped letting Atlas in")).toBeVisible();
    expect(screen.queryByRole("region", { name: actOf("Three deals went quiet") })).toBeNull();
    expect(screen.queryByText(/Atlas lately/)).toBeNull();
  });
});

describe("a stuck card", () => {
  const stuck = (engine: FakeEngine, fix: "try_again" | "connect" | "take_over") =>
    routineRun(
      engine,
      "pipeline-run",
      "Weekly pipeline",
      {
        title: "The pipeline read is stuck",
        needs_you: true,
        stuck_reason: "Atlas couldn't read HubSpot's deals: HubSpot timed out three times.",
        stuck_fix: fix,
        stuck_connector: fix === "connect" ? "google" : null,
      },
      {
        status: "waiting",
        wait_reason: fix === "try_again" ? "try-again" : "connect",
      },
    );

  it("says why in Atlas's words, never a wait code, and Try again carries the work on", async () => {
    const engine = new FakeEngine();
    const work = stuck(engine, "try_again");
    // A follow-up of the work still going: Try again is the card's own, never the follow-up's.
    work.followups = [
      {
        ...work.task,
        id: "pipeline-followup",
        status: "running",
        parent_id: null,
      },
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card("The pipeline read is stuck");
    expect(shown.getByText("Weekly pipeline routine")).toBeVisible();
    expect(shown.getByText(/HubSpot timed out three times/)).toBeVisible();
    expect(shown.queryByText(/try-again/)).toBeNull();
    await user.click(shown.getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
        task_id: "pipeline-run",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "The pipeline read is stuck" })).toBeNull(),
    );
  });

  // One key stops the work, and it says so (the user, 2026-11-06).
  it("Not now, Stop, then its fix rightmost, and Stop stops the work", async () => {
    const engine = new FakeEngine();
    stuck(engine, "try_again");
    const { user } = await openMainWindow({ engine });
    const stuckCard = await card("The pipeline read is stuck");
    const keys = stuckCard.getAllByRole("button").map((button) => button.textContent);
    expect(keys.slice(-3)).toEqual(["Not now", "Stop", "Try again"]);
    expect(stuckCard.queryByRole("button", { name: "Dismiss" })).toBeNull();
    await user.click(stuckCard.getByRole("button", { name: "Stop" }));
    await waitFor(() =>
      expect(engine.requests.find((r) => r.method === "execution.attention")?.params).toEqual({
        task_id: "pipeline-run",
        action: "dismiss",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "The pipeline read is stuck" })).toBeNull(),
    );
  });

  it("Connect opens that connector's own steps, and once connected the work carries on", async () => {
    const engine = new FakeEngine();
    stuck(engine, "connect");
    const { user } = await openMainWindow({ engine });
    await user.click(
      (await card("The pipeline read is stuck")).getByRole("button", {
        name: "Connect",
      }),
    );
    expect(await screen.findByRole("dialog", { name: /Google/ })).toBeVisible();

    // The rep finishes connecting in their browser; the engine's recovery loop carries it on.
    engine.connect("rep@acme.com");
    await user.keyboard("{Escape}");
    await railTo(user, /^Needs you/);
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "The pipeline read is stuck" })).toBeNull(),
    );
  });

  it("Take over hands the rep the cloud computer, and Hand back carries the work on", async () => {
    const engine = new FakeEngine();
    stuck(engine, "take_over");
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card("The pipeline read is stuck");
    await user.click(shown.getByRole("button", { name: "Take over" }));
    expect(engine.screenControl).toEqual([{ asked: "take_over", session: "job-pipeline-run" }]);
    const computer = within(await shown.findByRole("complementary", { name: "Screen" }));
    // While the rep holds it, the Screen's Hand back is the one key for it.
    await waitFor(() => expect(shown.queryAllByRole("button", { name: "Take over" })).toEqual([]));
    await user.click(computer.getByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: "job-pipeline-run",
      continued: true,
    });
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "The pipeline read is stuck" })).toBeNull(),
    );
  });

  it("Hand back carries the work on even when the rep took over again from its Screen", async () => {
    const engine = new FakeEngine();
    stuck(engine, "take_over");
    // The engine leaves the card up until Hand back: this time it keeps it to be taken again.
    engine.handlers["screen.hand_back"] = ({ session_id, continue_session }, { answer }) => {
      engine.screenControl.push({
        asked: "hand_back",
        session: session_id ?? null,
        continued: !!continue_session,
      });
      answer({ holder: "atlas", message_id: null, continuation: "not_requested" });
    };
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card("The pipeline read is stuck");
    await user.click(shown.getByRole("button", { name: "Take over" }));
    const computer = within(await shown.findByRole("complementary", { name: "Screen" }));
    await user.click(computer.getByRole("button", { name: "Hand back" }));
    await user.click(await computer.findByRole("button", { name: "Take over" }));
    await user.click(await computer.findByRole("button", { name: "Hand back" }));
    expect(engine.screenControl.at(-1)).toEqual({
      asked: "hand_back",
      session: "job-pipeline-run",
      continued: true,
    });
  });
});

describe("a question card", () => {
  it("is drawn while its question is read, never blank", async () => {
    const engine = new FakeEngine();
    routineRun(
      engine,
      "prospects",
      "Weekly prospects",
      { title: "Weekly prospects", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = () => undefined;
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const asking = await card("Question");
    expect(asking.getByText("Weekly prospects routine")).toBeVisible();
    expect(
      screen.getByRole("region", { name: "Question" }).querySelector("[aria-busy='true']"),
    ).not.toBeNull();
  });

  it("is its own card with the about line, its question as the heading", async () => {
    const engine = new FakeEngine();
    routineRun(
      engine,
      "prospects",
      "Weekly prospects",
      {
        title: "Weekly prospects",
        needs_you: true,
        category: "grow",
        category_reason: "New prospects are new pipeline.",
        estimate: SEATS_ESTIMATE,
      },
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
    const asked = await card("Which region should Atlas look in?");
    expect(asked.getByText("Weekly prospects routine")).toBeVisible();
    expect(asked.getByText("$40,000")).toBeVisible();
    expect(asked.getByText("Grow")).toBeVisible();
    expect(
      asked.getByRole("heading", {
        name: "Which region should Atlas look in?",
      }),
    ).toBeVisible();
    expect(screen.queryByRole("region", { name: "Weekly prospects" })).toBeNull();
  });
});

describe("an approval card a routine prepared", () => {
  const owned = (): ApprovalCard => ({
    ...structuredClone(PRICING_DRAFT),
    execution_id: "monday-run",
    category: "grow",
    category_reason: "The Acme pilot is an open deal.",
  });

  it("stands on its own on Needs you with the routine's about line, its result on Home, counted once", async () => {
    const engine = new FakeEngine();
    const draft = owned();
    engine.waiting(draft);
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      communication: "Three deals went quiet; a nudge to Priya waits for your yes.",
      reviews: [draft],
    });
    const { user } = await openMainWindow({ engine });
    expect(await rail().findByRole("button", { name: "Needs you, 1" })).toBeInTheDocument();
    // The result is its own card on Home, never holding the draft, which waits on Needs you: its
    // work isn't parked on it, so it doesn't hold Atlas's work up.
    const result = await card("Three deals went quiet");
    expect(result.queryByRole("region", { name: PRICING_DRAFT.summary })).toBeNull();
    expect(screen.queryByRole("region", { name: PRICING_DRAFT.summary })).toBeNull();

    await railTo(user, /^Needs you/);
    const shown = await card(PRICING_DRAFT.summary);
    expect(shown.getByText("Weekly prospects routine")).toBeVisible();
    // No deal and no estimate behind it: an Answer.
    expect(shown.getByText("Answer")).toBeVisible();
    expect(screen.getAllByRole("region", { name: PRICING_DRAFT.summary })).toHaveLength(1);
  });

  it("says its own about line, even once the work that prepared it is set aside", async () => {
    const engine = new FakeEngine();
    const draft = {
      ...owned(),
      about: {
        routine: null,
        item: {
          app: "HubSpot",
          title: "Acme pilot",
          state: "Proposal",
          people: [],
          link: "https://app.hubspot.com/contacts/1/record/0-3/9",
        },
      },
    };
    engine.waiting(draft);
    const work = routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      reviews: [draft],
    });
    work.set_aside_until = Date.now() / 1000 + 3600;
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card(PRICING_DRAFT.summary);
    expect(shown.getByText("HubSpot")).toHaveAttribute("title", "Acme pilot");
    expect(shown.getByRole("link", { name: "Open in HubSpot" })).toBeVisible();
  });

  it("with no deal behind it, carries the estimate of the work that prepared it", async () => {
    const engine = new FakeEngine();
    const draft = owned();
    engine.waiting(draft);
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      category: "grow",
      estimate: SEATS_ESTIMATE,
      reviews: [draft],
    });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card(PRICING_DRAFT.summary);
    expect(shown.getByText("$40,000")).toBeVisible();
    expect(shown.getByText("· Estimate")).toBeVisible();
  });

  it("an approval card from a chat carries its Answer line on Approvals, with no about line", async () => {
    const engine = new FakeEngine();
    engine.waiting({
      ...structuredClone(PRICING_DRAFT),
      category: "answer",
      category_reason: "No deal behind it.",
    });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card(PRICING_DRAFT.summary);
    expect(shown.getByText("Answer")).toBeVisible();
    expect(shown.queryByText(/No deal behind it/)).toBeNull();
    expect(shown.queryByText(/ routine$/)).toBeNull();
  });
});

describe("Approvals", () => {
  it("lists every approval, question and stuck card whatever work it belongs to, counted once each", async () => {
    const engine = new FakeEngine();
    const draft = {
      ...structuredClone(PRICING_DRAFT),
      execution_id: "pricing",
    };
    engine.waiting(draft);
    atlasWork(engine, "pricing", {
      title: "Pricing follow-up",
      communication: "The pricing follow-up waits for your yes.",
      needs_you: true,
      reviews: [draft],
    });
    routineRun(
      engine,
      "stuck-run",
      "Weekly pipeline",
      {
        title: "The pipeline read is stuck",
        needs_you: true,
        stuck_reason: "HubSpot timed out.",
        stuck_fix: "try_again",
      },
      { status: "waiting", wait_reason: "try-again" },
    );
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    // What holds Atlas's work up opens first, under Now; the draft is a line under Today.
    expect(await shownCard("The pipeline read is stuck")).toBeVisible();
    expect(await openCard(user, PRICING_DRAFT.summary)).toBeVisible();
    expect(screen.queryByRole("region", { name: actOf("Pricing follow-up") })).toBeNull();
    expect(
      rail().getByRole("button", { name: "Needs you, 1 stopping Atlas, 2 in all" }),
    ).toBeInTheDocument();
    // The line: what stops Atlas in ink (R59), then what is ready.
    const head = screen.getByText("Atlas is stopped on 1 thing.");
    expect(head).toHaveClass("font-medium", "text-ink");
    expect(head.parentElement).toHaveTextContent(
      /^Atlas is stopped on 1 thing\. 1 more is ready for your yes\./,
    );
  });

  it("a yes on Needs you goes after its countdown and leaves; one that failed comes back stuck", async () => {
    const engine = new FakeEngine();
    const draft = {
      ...structuredClone(PRICING_DRAFT),
      session_id: "compose-1",
    };
    engine.waiting(draft);
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card(draft.summary);

    await user.click(shown.getByRole("button", { name: draft.yes_word }));

    await waitFor(() => expect(screen.queryByRole("region", { name: draft.summary })).toBeNull());
    // Gone from what waits; how it is going is said only under Decided.
    expect(
      within(screen.getByRole("region", { name: "What needs you" })).queryByText(
        /Not sent|Sending…/,
      ),
    ).toBeNull();
    // Nothing went: never silent, it is back as a stuck card saying why.
    await engineDoes(() => engine.settleCard(draft.id, "failed", "Gmail said no."));
    const stuck = await card(draft.summary);
    expect(stuck.getByText("Gmail said no.")).toBeVisible();
    expect(stuck.getByText("Didn't send")).toBeVisible();
    // Its app is not connected here: connecting it is the main key, Try again behind More.
    expect(stuck.getByRole("button", { name: /^(Connect|Reconnect) / })).toBeVisible();
    expect(await moreItems(user, await shownCard(draft.summary))).toEqual(["Try again"]);
  });

  it("Home's way to Needs you counts what needs the user as the rail does, one work's two cards as one thing", async () => {
    const engine = new FakeEngine();
    engine.waiting({
      ...structuredClone(PRICING_DRAFT),
      session_id: "compose-1",
    });
    routineRun(
      engine,
      "stuck-run",
      "Weekly pipeline",
      {
        title: "The pipeline read is stuck",
        needs_you: true,
        stuck_reason: "HubSpot timed out.",
        stuck_fix: "try_again",
      },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          {
            question: "Which pipeline should Atlas read?",
            options: [],
            answer_kind: "text" as const,
            presentation: "question",
          },
        ],
      });
    await openMainWindow({ engine });

    expect(
      await rail().findByRole("button", { name: "Needs you, 1 stopping Atlas, 2 in all" }),
    ).toBeInTheDocument();
    // Home holds only what holds Atlas's work up (the stuck work, once); its link counts it all.
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(within(held).getByRole("button", { name: "All 2" })).toBeVisible();
    expect(within(held).queryByRole("region", { name: PRICING_DRAFT.summary })).toBeNull();
  });

  it("says “cards” for what isn't a draft", async () => {
    const engine = new FakeEngine();
    engine.waiting({
      ...structuredClone(PRICING_DRAFT),
      id: "invite",
      kind: "calendar.change",
      summary: "Invite priya@acme.com",
      email: null,
      calendar: {
        action: "create",
        title: "Acme pilot",
        start: "2026-10-20T15:00:00",
        end: "2026-10-20T15:30:00",
        attendees: ["priya@acme.com"],
        location: "",
        description: "",
        response: null,
      },
    });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    expect(
      await screen.findByText(/^Atlas is waiting on your yes for 1 thing\./),
    ).toBeInTheDocument();
    expect(screen.queryByText(/draft/)).toBeNull();
  });
});

describe("an approval card's body", () => {
  const waiting = (id: string) => {
    const found = WAITING.find((card) => card.id === id);
    if (!found) throw new Error(`No card ${id}`);
    return structuredClone(found);
  };

  it("says what to know before its yes in grey, never the warning colour, and a plain fact plainly", async () => {
    const engine = new FakeEngine();
    const note = waiting("c-note");
    engine.waiting({
      ...note,
      note: note.note && { ...note.note, shared: false },
    });
    const slackCard = waiting("c-slack");
    engine.waiting({
      ...slackCard,
      slack: slackCard.slack && {
        ...slackCard.slack,
        warnings: ["Notifies everyone in #deals"],
      },
    });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const slack = within(await openCard(user, "Slack to #deals: Acme pilot update"));
    const warning = slack.getByRole("list", { name: "Before you say yes" });
    expect(warning).toHaveTextContent("Notifies everyone in #deals");
    expect(warning).toHaveClass("text-ink-3");
    expect(warning).not.toHaveClass("text-warn");
    const added = within(await openCard(user, note.summary));
    expect(added.getByText("Added at the end of the note")).toBeVisible();
    expect(added.queryByRole("list", { name: "Before you say yes" })).toBeNull();
  });

  it("names the account a raw request acts in once", async () => {
    const engine = new FakeEngine();
    const google = waiting("c-google");
    engine.waiting({ ...google, acts_from: google.account });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = await card(google.summary);
    expect(shown.getAllByText(new RegExp(`In ${google.account}`))).toHaveLength(1);
  });
});
