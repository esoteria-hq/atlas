// How much the main window redraws for what the user does most.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterAll, afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "../renderer/fake-engine";
import { entryOf, pageOf } from "../renderer/fake-rolodex-pages";
import { openMainWindow, reachAtlas } from "../renderer/open-main-window";
import { messageBox, wait } from "../renderer/open-session";
import { commitsSoFar, type RenderCount, startCounting, stopCounting } from "./render-counter";

// Vitest runs from desktop/; jsdom gives this file no file: URL.
const BUDGETS = resolve("tests/renders/render-budgets.json");
type Budget = Pick<RenderCount, "commits" | "renders">;
const budgets = JSON.parse(readFileSync(BUDGETS, "utf8")) as Record<string, Budget>;
const counted: Record<string, Budget> = {};
const writing = process.env.ATLAS_RENDER_BUDGETS === "write";
const WRITE =
  "write the counts with `ATLAS_RENDER_BUDGETS=write bun run test tests/renders/window.renders.tsx` " +
  "(from desktop/) and keep render-budgets.json's diff";

const STEP_MS = 16;

// A second past a whole minute, not the real time: the window's minute clock ticks on each whole
// minute, and a scenario that crossed one drew that tick's redraw too (once in 20 to 30 runs).
beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 10, 10, 12, 0, 1));
});
afterEach(() => vi.useRealTimers());
afterAll(() => {
  if (writing) writeFileSync(BUDGETS, `${JSON.stringify(counted, null, 2)}\n`);
});

async function quiet(): Promise<void> {
  for (let step = 0; step < 200; step++) {
    const before = commitsSoFar();
    await act(() => vi.advanceTimersByTimeAsync(STEP_MS));
    if (commitsSoFar() === before) return;
  }
  throw new Error("The window never stopped drawing");
}

async function quietWindow(engine = new FakeEngine()) {
  engine.pages.follows = ["cards", "documents"];
  await openMainWindow({ engine });
  await quiet();
  return engine;
}

/**
 * Testing Library's user-event waits on a timer only Jest's fake clock runs, so presses go in as
 * the events they make.
 */
async function press(target: HTMLElement): Promise<void> {
  await act(async () => {
    fireEvent.click(target);
    await vi.advanceTimersByTimeAsync(0);
  });
}

async function type(words: string, { send = false } = {}): Promise<void> {
  for (let end = 1; end <= words.length; end++)
    await act(async () => {
      fireEvent.change(messageBox(), { target: { value: words.slice(0, end) } });
      await vi.advanceTimersByTimeAsync(0);
    });
  if (send)
    await act(async () => {
      fireEvent.keyDown(messageBox(), { key: "Enter" });
      await vi.advanceTimersByTimeAsync(0);
    });
}

async function count(scenario: string, drive: () => Promise<void>): Promise<void> {
  startCounting();
  await drive();
  await quiet();
  const { commits, renders, components } = stopCounting();
  counted[scenario] = { commits, renders };
  if (writing) return;
  const budget = budgets[scenario];
  const most = Object.entries(components).slice(0, 10);
  expect(budget, `${scenario} has no budget: ${WRITE}`).toBeDefined();
  expect(
    { commits: commits <= (budget?.commits ?? 0), renders: renders <= (budget?.renders ?? 0) },
    `${scenario} drew ${commits} commits and ${renders} renders, over its budget ` +
      `${JSON.stringify(budget)}; most drawn: ${JSON.stringify(most)}. Draw less, or if the ` +
      `change redraws more on purpose, ${WRITE}`,
  ).toEqual({ commits: true, renders: true });
}

const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));

it("moving between pages", async () => {
  await quietWindow();

  await count("moving between pages", async () => {
    for (const page of ["Needs you", "People", "Home"]) {
      await press(rail().getByRole("button", { name: page }));
      await quiet();
    }
  });
});

it("typing to Atlas", async () => {
  await quietWindow();
  reachAtlas();
  await quiet();

  await count("typing to Atlas", () => type("When does Acme renew?"));
});

it("a reply streaming in", async () => {
  const engine = await quietWindow();
  reachAtlas();
  await type("When does Acme renew?", { send: true });
  const run = await engine.nextRun();
  await quiet();

  await count("a reply streaming in", async () => {
    for (const word of "Acme renews on 14 March, and Dana signs the order form".split(" ")) {
      await act(async () => {
        run.delta(`${word} `);
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    await act(async () => {
      run.complete();
      await vi.advanceTimersByTimeAsync(0);
    });
  });
});

it("a minute passing on a person's page", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(pageOf(entryOf({ path: "people/ana-lima.md", name: "Ana Lima" })));
  await quietWindow(engine);
  await press(rail().getByRole("button", { name: "People" }));
  await quiet();
  await press(screen.getByRole("button", { name: /Ana Lima/ }));
  await quiet();

  await count("a minute passing on a person's page", async () => {
    for (let second = 0; second < 60; second++) await wait(1_000);
  });
  expect(
    counted["a minute passing on a person's page"]?.commits,
    "The person's page never redrew as the minute turned, so its times froze",
  ).toBeGreaterThanOrEqual(1);
});
