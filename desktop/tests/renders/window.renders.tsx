// How much the main window redraws for what the user does most: moving between pages, typing to
// Atlas and reading a reply as it streams. Each scenario counts React's commits and component
// renders on the fake clock, so a run counts the same every time, and fails when a count passes
// its budget in render-budgets.json; `ATLAS_RENDER_BUDGETS=write bun run test tests/renders/window.renders.tsx`
// writes the counts there, so a change that redraws more shows in its diff (T3 Code keeps its
// render counts the same way: scripts/render-metrics.ts).
import { act, fireEvent, screen, within } from "@testing-library/react";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterAll, afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "../renderer/fake-engine";
import { openMainWindow } from "../renderer/open-main-window";
import { messageBox } from "../renderer/open-session";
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

/** A step of the fake clock: about a frame. */
const STEP_MS = 16;

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());
afterAll(() => {
  if (writing) writeFileSync(BUDGETS, `${JSON.stringify(counted, null, 2)}\n`);
});

/** Lets the window draw until a step passes with nothing drawn. */
async function quiet(): Promise<void> {
  for (let step = 0; step < 200; step++) {
    const before = commitsSoFar();
    await act(() => vi.advanceTimersByTimeAsync(STEP_MS));
    if (commitsSoFar() === before) return;
  }
  throw new Error("The window never stopped drawing");
}

/** A window open on Home, quiet, with an engine that follows every page, as Atlas's does. */
async function quietWindow() {
  const engine = new FakeEngine();
  engine.pages.follows = ["cards", "documents"];
  await openMainWindow({ engine });
  await quiet();
  return engine;
}

/** Testing Library's user-event waits on a timer only Jest's fake clock runs, so the user's
 * presses and keys go in as the events they make. */
async function press(target: HTMLElement): Promise<void> {
  await act(async () => {
    fireEvent.click(target);
    await vi.advanceTimersByTimeAsync(0);
  });
}

/** Types `words` into the message box a letter at a time, then sends them with Enter if `send`. */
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

/** Counts what `drive` draws, through the quiet after it, as `scenario`. */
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
    for (const page of ["Needs you", "Routines", "Rolodex", "Home"]) {
      await press(rail().getByRole("button", { name: page }));
      await quiet();
    }
  });
});

it("typing to Atlas", async () => {
  await quietWindow();

  await count("typing to Atlas", () => type("When does Acme renew?"));
});

it("a reply streaming in", async () => {
  const engine = await quietWindow();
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
