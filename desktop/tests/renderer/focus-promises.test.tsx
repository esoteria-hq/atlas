// A place whose comment promised a check of where focus is now makes it (A-HELD-3 (4) (d)): the
// folded rail's `toComposer` leaves focus that something in the page already took.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { sessionLog } from "./open-session";

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

afterEach(() => vi.restoreAllMocks());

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
