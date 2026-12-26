// "Atlas is stopped" counts only work that waits on the user. What is only urgent (finished news, a
// draft due soon) still stands under Now and still counts as needing the user now.
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { type Need, needCounts, needsOf, whenWords } from "../../src/renderer/api/needs";
import { summaryOf } from "../../src/renderer/app/needs/NeedsOutside";
import { NeedsLine, needsSentence } from "../../src/renderer/app/needs/NeedsLine";
import { areaView } from "../../src/renderer/app/work/use-area";
import { waitingPart } from "../../src/renderer/store/approvals";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo } from "./open-main-window";

const NOW = new Date(2026, 9, 17, 14, 0);
const SECONDS = NOW.getTime() / 1000;

const card = (id: string, extra: Partial<ApprovalCard> = {}): ApprovalCard => ({
  ...structuredClone(PRICING_DRAFT),
  id,
  proposed_at: SECONDS - 3600,
  ...extra,
});

const news = (engine: FakeEngine, id = "renewed") =>
  atlasWork(engine, id, {
    title: "Globex renewed for another year",
    urgency: "now",
    communication: "Globex signed the renewal this morning.",
  });

const question = (engine: FakeEngine) =>
  atlasWork(
    engine,
    "asks",
    { title: "When should the Acme pilot start?", needs_you: true },
    { status: "waiting", wait_reason: "answer" },
  );

const parked = (engine: FakeEngine) =>
  atlasWork(
    engine,
    "parked",
    { title: "Reply to Dana", needs_you: true, reviews: [card("a")] },
    { status: "waiting", wait_reason: "approval" },
  );

/** Work whose helper made a card: the helper waits on the yes, the work on its helper. */
const helped = (engine: FakeEngine) =>
  atlasWork(
    engine,
    "helped",
    { title: "Reply to Sam", needs_you: true, reviews: [card("a")] },
    { status: "waiting", wait_reason: "children" },
  );

const listOf = (
  works: readonly ReturnType<typeof atlasWork>[],
  waiting: readonly ApprovalCard[] = [],
  stuck: readonly ApprovalCard[] = [],
) =>
  needsOf({
    works,
    waiting: waiting.map(waitingPart),
    stuck: stuck.map(waitingPart),
    now: NOW,
  });

const said = (items: readonly Need[]) => {
  const words = needsSentence(items);
  return words && [words.head, words.more].filter(Boolean).join(" ");
};

const status = () => within(screen.getByRole("main")).getAllByRole("status")[0];
const rail = () => screen.getByRole("navigation", { name: "Atlas" });

describe("what stops Atlas", () => {
  it.each<[string, () => Need[], boolean]>([
    ["a question", () => listOf([question(new FakeEngine())]), true],
    [
      "a draft its work waits on",
      () => listOf([parked(new FakeEngine())], [card("a", { execution_id: "parked" })]),
      true,
    ],
    [
      "a draft its work's helper waits on",
      () => listOf([helped(new FakeEngine())], [card("a", { execution_id: "helped" })]),
      true,
    ],
    ["a yes that didn't go", () => listOf([], [], [card("a", { status: "failed" })]), true],
    ["urgent news of finished work", () => listOf([news(new FakeEngine())]), false],
    ["a draft due soon", () => listOf([], [card("a", { urgency: "now" })]), false],
    [
      "a draft of finished work that is urgent",
      () => listOf([news(new FakeEngine())], [card("a", { execution_id: "renewed" })]).slice(1),
      false,
    ],
  ])("%s: under Now either way", (_, list, stops) => {
    const items = list();
    expect(items.map((need) => need.when)).toEqual(["now"]);
    expect(needCounts(items)).toEqual({ stops: stops ? 1 : 0, now: 1, all: 1 });
  });

  it("a card group stops Atlas when the work of any of its cards waits", () => {
    const [group] = listOf(
      [parked(new FakeEngine())],
      [card("a", { group: "g" }), card("b", { group: "g", execution_id: "parked" })],
    );
    expect(group).toMatchObject({ when: "now", stops: true });
  });
});

it("what stops Atlas comes first under Now", () => {
  const items = listOf(
    [news(new FakeEngine()), question(new FakeEngine()), parked(new FakeEngine())],
    [card("soon", { urgency: "now" }), card("a", { execution_id: "parked" }), card("later")],
  );
  expect(items.map((need) => need.key)).toEqual([
    "work:asks",
    "card:a",
    "work:renewed",
    "card:soon",
    "card:later",
  ]);
});

it("a card just dismissed no longer makes its group say Atlas is stopped", () => {
  const [asks] = listOf([question(new FakeEngine())]);
  if (!asks) throw new Error("the question is listed");
  expect(whenWords("now", [asks]).why).toBe("Atlas is stopped");
  expect(whenWords("now", [{ ...asks, leaving: true }]).why).toBe("can't wait");
});

describe("the sentence", () => {
  const stop = () => question(new FakeEngine());
  const drafts = [card("a", { urgency: "now" }), card("b")];
  it("counts the stopped, the urgent news and the drafts each as what they are", () => {
    expect(said(listOf([stop(), news(new FakeEngine())], drafts))).toBe(
      "Atlas is stopped on 1 thing. 1 more is urgent news. 2 more are ready for your yes.",
    );
  });
  it("says a draft due soon is waiting on a yes, never that Atlas is stopped", () => {
    expect(said(listOf([], drafts))).toBe("Atlas is waiting on your yes for 2 things.");
  });
  it("leads with urgent news when nothing stops Atlas", () => {
    expect(said(listOf([news(new FakeEngine())]))).toBe("Atlas has 1 urgent thing to show you.");
    expect(said(listOf([news(new FakeEngine()), news(new FakeEngine(), "two")], drafts))).toBe(
      "Atlas has 2 urgent things to show you. 2 more are ready for your yes.",
    );
  });
});

it("an urgent item keeps its place in the Dock's count and its notice's ring", () => {
  const urgent = card("soon", { urgency: "now" });
  expect(summaryOf(listOf([], [urgent, card("later")]))).toMatchObject({
    count: 2,
    now: 1,
    ringing: ["soon"],
    quiet: ["later"],
  });
});

it("a work area is stopped only on what stops Atlas; its urgent draft is ready for a yes", () => {
  const needs = listOf([], [card("soon", { urgency: "now", area: "sales" })]);
  const view = areaView("sales", {
    needs,
    acts: [],
    suggestions: [],
    connectors: [],
    skills: [],
    summary: null,
    now: NOW.getTime(),
  });
  expect(view.stopped).toEqual([]);
  expect(view.ready).toHaveLength(1);
});

describe("on screen", () => {
  it("with only urgent news: no place says Atlas is stopped, and the news is not an unblock", async () => {
    const engine = new FakeEngine();
    news(engine);
    news(engine, "second");
    const { user } = await openMainWindow({ engine });
    expect(await screen.findByText("Atlas has 2 urgent things to show you.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Atlas, ready" })).toBeVisible();
    await user.click(
      within(rail()).getByRole("button", { name: "Needs you, 2 need you now, 2 in all" }),
    );
    expect(
      await screen.findByRole("heading", { name: /^Now\s*can't wait\s*·?\s*2$/ }),
    ).toBeVisible();
    expect(status()).toHaveTextContent(/^Atlas has 2 urgent things to show you\.$/);
    const row = screen.getByRole("button", { name: "Globex renewed for another year, urgent" });
    expect(row).not.toHaveAccessibleDescription(/stopped/);
    expect(document.body).not.toHaveTextContent(/stopped on|unblock/i);
  });

  it("with both: the line and the rail say how many of them stop Atlas", async () => {
    const engine = new FakeEngine();
    news(engine);
    question(engine);
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Needs you, 2 need you now, 1 stopping Atlas, 2 in all");
    expect(status()).toHaveTextContent(/^Atlas is stopped on 1 thing\. 1 more is urgent news\.$/);
    expect(await screen.findByRole("heading", { name: /^Now\s*can't wait/ })).toBeVisible();
  });

  it("Home shows urgent news as a card, and what stops Atlas before it", async () => {
    const engine = new FakeEngine();
    for (const id of ["one", "two", "three"]) news(engine, id);
    question(engine);
    await openMainWindow({ engine });
    const needs = await screen.findByRole("region", { name: "Needs you" });
    // Three show: the question's card, open, then two of the three pieces of news.
    expect(within(needs).getAllByText("Globex renewed for another year")).toHaveLength(2);
  });

  it("Home with only an urgent draft invites the user to its card, not to an empty start", async () => {
    const engine = new FakeEngine();
    engine.cards.set("soon", card("soon", { urgency: "now" }));
    await openMainWindow({ engine });
    await screen.findByRole("region", { name: "Needs you" });
    expect(document.querySelector("[data-home-invitation]")).toHaveAttribute(
      "data-home-invitation",
      expect.stringMatching(/^(card|show-me)$/),
    );
  });

  it("a work area's urgent draft is counted in ink and never called stopped", async () => {
    const engine = new FakeEngine();
    engine.cards.set("soon", card("soon", { urgency: "now", area: "sales" }));
    const { user } = await openMainWindow({ engine });
    await within(rail()).findByRole("button", { name: "Needs you, 1 needs you now, 1 in all" });
    const work = within(rail()).getByRole("button", { name: "Work" });
    expect(work).not.toHaveAccessibleDescription(/stopped/);
    await user.click(work);
    const menu = await screen.findByRole("menu", { name: "Work" });
    const sales = within(menu).getByRole("menuitem", { name: "Sales, 1 needs you" });
    expect(sales).not.toHaveAccessibleDescription(/stopped/);
    expect(sales.querySelector("[data-rail-badge]")).toHaveAttribute("data-rail-badge", "ink");
    await user.click(within(menu).getByRole("menuitem", { name: "All work" }));
    const needs = await screen.findByRole("region", { name: "Needs you" });
    for (const row of within(needs).getAllByRole("button"))
      expect(row).not.toHaveAccessibleDescription(/stopped/);
  });

  it("a new chat offers help only with what stops Atlas", async () => {
    const engine = new FakeEngine();
    news(engine);
    const { user } = await openMainWindow({ engine });
    await screen.findByText("Atlas has 1 urgent thing to show you.");
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    await screen.findByRole("heading", { name: "What should we work on?" });
    expect(document.body).not.toHaveTextContent("Atlas is stopped on it");
    expect(document.body).not.toHaveTextContent("Help me with “Globex renewed");
  });

  it("when urgent news leaves, never says Atlas is working again", () => {
    const later = card("later");
    const { rerender } = render(<NeedsLine items={listOf([news(new FakeEngine())], [later])} />);
    expect(screen.getByRole("status")).toHaveTextContent(/^Atlas has 1 urgent thing/);
    rerender(<NeedsLine items={listOf([], [later])} />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Atlas is waiting on your yes for 1 thing.",
    );
  });
});
