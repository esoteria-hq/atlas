// Builder C, A-R18 and S-7 (audit/FIX-SPEC-AREAS.md, audit/RULINGS-AREAS.md): whenever Atlas is
// stopped, Home's order under the box is Stopping Atlas, then Today; with no stop, Today stays
// first (Akash 2026-10-30). Stopping Atlas draws three rows at most before Today, then `All N` at
// its label. First run is unchanged: neither is shown.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { holdUp, output, report } from "./home-today-world";
import { WAITING } from "../../preview/world-cards";

const EMAIL = (() => {
  const email = WAITING.find((card) => card.kind === "email.send");
  if (!email) throw new Error("The preview world has an email draft");
  return email;
})();

/** `count` cards that failed with nothing gone: each stops Atlas, so Home shows it. */
function stuckCards(engine: FakeEngine, count: number) {
  for (let i = 0; i < count; i++) {
    const card = {
      ...structuredClone(EMAIL),
      id: `card-${i}`,
      proposed_at: Date.now() / 1000 - 600 - i * 60,
      status: "failed" as const,
      problem: "Gmail said the address bounced.",
      stuck: true,
    };
    card.summary = `Email to sam${i}@globex.com: Pricing ${i}`;
    engine.cards.set(card.id, card);
  }
}

/** Seven things in Today's output: unread reports Atlas wrote this morning. */
function sevenToday(engine: FakeEngine) {
  for (let i = 0; i < 7; i++) report(engine, `Report ${i}.md`, `routine-${i}`, 5 + i);
}

/** Whether `a` comes before `b` in the document. */
const before = (a: Element, b: Element) =>
  (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;

describe("Home's order under the box", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 13, 9));
  });
  afterEach(() => vi.useRealTimers());

  it("with a stop, Stopping Atlas precedes Today", async () => {
    const engine = new FakeEngine();
    holdUp(engine);
    sevenToday(engine);
    await openMainWindow({ engine });
    const today = await output();
    const stopping = await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(before(stopping, today)).toBe(true);
  });

  it("with no stop, Today is first and Stopping Atlas is not drawn", async () => {
    const engine = new FakeEngine();
    sevenToday(engine);
    await openMainWindow({ engine });
    const today = await output();
    await within(today).findByRole("button", { name: /^Report 0/ });
    expect(screen.queryByRole("region", { name: "Stopping Atlas" })).toBeNull();
    // Today is the first section under the box.
    const sections = [...screen.getByRole("main").querySelectorAll("section[aria-labelledby]")];
    expect(sections[0]).toBe(today);
  });

  it("with five stops, three are drawn, `All N` sits at the label, and Today follows", async () => {
    const engine = new FakeEngine();
    stuckCards(engine, 5);
    sevenToday(engine);
    await openMainWindow({ engine });
    const stopping = await screen.findByRole("region", { name: "Stopping Atlas" });
    await within(stopping).findAllByRole("button", { name: /^Email to sam/ });
    // Rows and the open card together: three of the five, never a fourth.
    const drawn = stopping.querySelectorAll("[data-need-row], [data-need]");
    expect(drawn).toHaveLength(3);
    expect(within(stopping).getByRole("button", { name: /^All 5/ })).toBeInTheDocument();
    const today = await output();
    expect(before(stopping, today)).toBe(true);
  });

  it("first run is unchanged: one sentence, and neither Today nor Stopping Atlas is in view", async () => {
    const engine = new FakeEngine();
    engine.discovery = {
      state: "waiting",
      started_at: null,
      window_after: null,
      first_card_at: null,
      target_at: null,
      findings: [],
      accounts: [],
    };
    await openMainWindow({ engine });
    await screen.findByText("Connect your email and Atlas starts looking.");
    const main = screen.getByRole("main");
    await waitFor(() => expect(main.querySelector("[data-first-run]")).not.toBeNull());
    expect(screen.queryByRole("region", { name: "Stopping Atlas" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Today" })).toBeNull();
  });
});
