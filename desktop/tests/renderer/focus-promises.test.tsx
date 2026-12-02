// The two places whose comments promised a check of where focus is now make it (A-HELD-3 (4)
// (d)): Routines' `focusWhenDrawn` stops once the user put focus somewhere else that is still
// drawn, and the folded rail's `toComposer` leaves focus that something in the page already took.
import { QueryClient } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { RoutineSuggestion } from "../../src/renderer/api/routines";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, openOffer, railTo } from "./open-main-window";
import { sessionLog } from "./open-session";
import { BUILT_INS, MARKET, PIPELINE } from "./routines-world";

const pause = (ms = 300) => act(() => new Promise<void>((done) => setTimeout(done, ms)));
const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

afterEach(() => vi.restoreAllMocks());

const QUARTER: RoutineSuggestion = {
  id: "s-quarter",
  name: "Quarter-end chase",
  what: "list the deals due to close this quarter",
  cadence: "every Monday at 9 am",
  evidence: "You asked about the quarter's deals four times this month.",
};

it("an opened suggestion stops taking focus once the user put it on another row, even when that row goes", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, QUARTER]);
  const clients = vi.spyOn(QueryClient.prototype, "mount");
  const { user } = await openMainWindow({ engine: new FakeEngine(), sources: routines.sources });
  const queries = clients.mock.contexts.at(-1) as QueryClient;
  clients.mockRestore();
  await railTo(user, "Routines");
  const offer = await openOffer(user, "Friday pipeline recap");
  // Focus follows the open on the frame after it is drawn.
  await waitFor(() => expect(offer).toHaveFocus());
  // The user moves on to the other suggestion's row; then a read lands without it (dismissed
  // elsewhere), so focus drops to nothing while the open card is still drawn.
  const other = screen.getByRole("button", { name: "Quarter-end chase" });
  act(() => other.focus());
  routines.suggestions = [PIPELINE];
  await act(() => queries.invalidateQueries());
  await pause();
  expect(screen.queryByRole("button", { name: "Quarter-end chase" })).toBeNull();
  expect(offer).not.toHaveFocus();
});

it("a chat chosen from the folded rail's menu leaves focus something in the page already took", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ],
    "Acme",
  );
  const { user } = await openMainWindow({ engine });
  await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  act(() => screen.getByRole("button", { name: /^Chats/ }).focus());
  await user.keyboard("{ArrowRight}");
  const menu = await screen.findByRole("menu", { name: "Chats" });
  await user.keyboard("{ArrowDown}{ArrowDown}");
  fireEvent.keyDown(within(menu).getByRole("menuitem", { name: "Acme" }), { key: "Enter" });
  // Before the composer's frame, something in the page takes focus: the chat's log.
  const log = sessionLog();
  if (!log.hasAttribute("tabindex")) log.tabIndex = -1;
  act(() => log.focus());
  await frame();
  await frame();
  expect(document.activeElement).toBe(log);
});
