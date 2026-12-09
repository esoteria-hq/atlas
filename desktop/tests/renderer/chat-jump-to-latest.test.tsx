// Scrolling up in an active chat shows a floating "Jump to latest" button.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { MessageRole } from "../../src/contract/generated";
import { showsEnd } from "../../src/renderer/app/session/LongChat";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { fakeLayout, scrollPageTo } from "./fake-layout";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

type Said = [MessageRole, string];

function turns(count: number): Said[] {
  return Array.from({ length: count }, (_, n): Said[] => [
    ["rep", `Question ${n}`],
    ["atlas", `Answer ${n}`],
  ]).flat();
}

function newestPageOf(engine: FakeEngine, limit: number) {
  const history = engine.handlers["session.history"];
  engine.handlers["session.history"] = (params, reply) =>
    history({ ...params, turns: params.before == null ? limit : params.turns }, reply);
}

const page = () => {
  const main = document.querySelector("main");
  if (!main) throw new Error("No page");
  return main;
};

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

describe("Jump to latest in active chat", () => {
  it("appears when scrolled up in a normal chat and scrolls back to the bottom on click", async () => {
    fakeLayout({
      screen: 600,
      part: 120,
      stack: '[role="log"] > [data-log-column]',
      fitted: true,
    });
    const engine = new FakeEngine();
    engine.seed("acme", turns(12), "Acme");
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await within(sessionLog()).findByText("Answer 11");

    expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();

    await scrollPageTo(0);
    const jump = await screen.findByRole("button", { name: "Jump to latest" });
    expect(showsEnd(page())).toBe(false);

    await user.click(jump);
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull(),
    );
    expect(showsEnd(page())).toBe(true);
  });

  it("appears when scrolled up in a long virtualized chat and jumps back to the end", async () => {
    fakeLayout({
      screen: 600,
      part: 60,
      stack: '[role="log"] > [data-log-column]',
      fitted: true,
    });
    const engine = new FakeEngine();
    engine.seed("long", turns(70), "Long thread");
    newestPageOf(engine, 200);
    const { user } = await openMainWindow({ engine });
    await openFromRail("Long thread");
    await eventually(() => expect(within(sessionLog()).getByText("Answer 69")).toBeVisible());
    await frame();

    expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();

    await scrollPageTo(0);
    const jump = await screen.findByRole("button", { name: "Jump to latest" });
    expect(showsEnd(page())).toBe(false);

    await user.click(jump);
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull(),
    );
    await eventually(() => expect(within(sessionLog()).getByText("Answer 69")).toBeVisible());
  });
});
