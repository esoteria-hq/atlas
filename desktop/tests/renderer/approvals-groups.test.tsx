// Needs you's group heads (R59) and taste set T1 "d" (R60): what each group's head and the
// page's line say, and the fold row.
import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, railTo } from "./open-main-window";

// R59: the group heads say "Atlas is stopped" once, in ink behind the pause mark; Today's
// "ready for your yes" is the line's to say, so the head reads "Today · 1" and is named in full.
describe("the group heads (R59)", () => {
  it("Now in ink with the pause mark; Today's why is read, not drawn; taste c unchanged", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "paused-work",
      {
        title: "Main still red",
        needs_you: true,
        stuck_reason: "Atlas couldn't read why main is failing.",
        stuck_fix: "try_again",
      },
      { status: "waiting", wait_reason: "try-again" },
    );
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const now = await screen.findByRole("heading", { name: /^Now/ });
    const stopped = within(now).getByText("Atlas is stopped").closest(".text-ink") as HTMLElement;
    expect(stopped).toHaveClass("font-medium");
    expect(stopped.querySelector('svg[data-icon="pause"]')).not.toBeNull();
    const today = screen.getByRole("heading", { name: /^Today/ });
    expect(today).toHaveTextContent(/ready for your yes/);
    expect(within(today).getByText("ready for your yes")).toHaveClass("sr-only");
    expect(today.querySelector("svg")).toBeNull();
  });

  // A walk of the redesign (run 2026-11-13-06-16-14-20) saw rows under a pinned head sliced
  // right at its words, as if they showed through: the head's ground was its line alone.
  it("a pinned head grounds its words with paper above and below them", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "paused-work",
      {
        title: "Main still red",
        needs_you: true,
        stuck_reason: "Atlas couldn't read why main is failing.",
        stuck_fix: "try_again",
      },
      { status: "waiting", wait_reason: "try-again" },
    );
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await screen.findByRole("heading", { name: /^Now/ });
    for (const name of [/^Now/, /^Today/]) {
      expect(screen.getByRole("heading", { name })).toHaveClass("sticky", "bg-paper-2", "py-2");
    }
  });

  it("taste c keeps its own names and draws no pause mark in a head", async () => {
    vi.stubEnv("DEV", true);
    const { setVariant } = await import("../../src/renderer/lib/variant");
    setVariant("needs", "c");
    try {
      const engine = new FakeEngine();
      atlasWork(
        engine,
        "paused-work",
        {
          title: "Main still red",
          needs_you: true,
          stuck_reason: "Atlas couldn't read why main is failing.",
          stuck_fix: "try_again",
        },
        { status: "waiting", wait_reason: "try-again" },
      );
      const { PRICING_DRAFT } = await import("./fake-execution-reviews");
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      const { user } = await openMainWindow({ engine });
      await railTo(user, /^Needs you/);
      const stopping = await screen.findByRole("heading", { name: /^Stopping Atlas/ });
      expect(stopping.querySelector("svg")).toBeNull();
      expect(screen.getByRole("heading", { name: /^Ready for your yes/ })).toBeVisible();
    } finally {
      setVariant("needs", "a");
      vi.unstubAllEnvs();
    }
  });
});

// R60: taste set T1 "d": the line is the head alone; the Now group as in "a"; one fold row with
// the money figure alone at its right end. With nothing in Now it is "a".
describe("taste set T1 d (R60)", () => {
  const withD = async (run: () => Promise<void>) => {
    vi.stubEnv("DEV", true);
    const { setVariant } = await import("../../src/renderer/lib/variant");
    setVariant("needs", "d");
    try {
      await run();
    } finally {
      setVariant("needs", "a");
      vi.unstubAllEnvs();
    }
  };

  it("prints the head alone and folds the yeses to one row carrying their money", async () =>
    withD(async () => {
      const engine = new FakeEngine();
      atlasWork(
        engine,
        "paused-work",
        {
          title: "Main still red",
          needs_you: true,
          stuck_reason: "Atlas couldn't read why main is failing.",
          stuck_fix: "try_again",
        },
        { status: "waiting", wait_reason: "try-again" },
      );
      const { PRICING_DRAFT } = await import("./fake-execution-reviews");
      engine.cards.set(PRICING_DRAFT.id, {
        ...structuredClone(PRICING_DRAFT),
        value: {
          deal_id: "deal-acme",
          amount_cents: 2_250_000,
          currency: "USD",
          book: "grow",
          basis: "Acme pilot",
          how: "Acme's open deal",
          source: "HubSpot deal 1",
          by: "atlas",
        },
      });
      const { user } = await openMainWindow({ engine });
      await railTo(user, /^Needs you/);
      const line = await screen.findByText("Atlas is stopped on 1 thing.");
      expect(line.closest("p")).toHaveTextContent(/^Atlas is stopped on 1 thing\.$/);
      expect(screen.getByRole("heading", { name: /^Now/ })).toBeVisible();
      expect(screen.queryByRole("heading", { name: /^Today/ })).toBeNull();
      const fold = screen.getByRole("button", { name: /1 more is ready for your yes/ });
      const figure = fold.querySelector(".tabular-nums");
      expect(figure).toHaveClass("font-medium", "text-ink");
      expect(figure?.textContent).toBe("$22,500");
      await user.click(fold);
      expect(await screen.findByRole("heading", { name: /^Today/ })).toBeVisible();
    }));

  it("with nothing in Now draws what a draws", async () =>
    withD(async () => {
      const engine = new FakeEngine();
      const { PRICING_DRAFT } = await import("./fake-execution-reviews");
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      const { user } = await openMainWindow({ engine });
      await railTo(user, /^Needs you/);
      expect(await screen.findByText(/^Atlas is waiting on your yes for 1 thing\./)).toBeVisible();
      expect(screen.getByRole("heading", { name: /^Today/ })).toBeVisible();
      expect(screen.queryByRole("button", { name: /more (is|are) ready for your yes/ })).toBeNull();
    }));
});
