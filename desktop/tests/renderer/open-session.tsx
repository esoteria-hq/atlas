// Opens the main window against a fake engine for the Session page's tests.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import type { ServerConnection } from "../../src/preload/bridge";
import { flushChatDeltas } from "../../src/renderer/store/chat-run-events";
import type { FakeEngine } from "./fake-engine";
import { DEV_SERVER, openMainWindow, reachAtlas } from "./open-main-window";

/**
 * Opens the main window on a desktop whose main process knows `server`, talking to `engine`, and
 * lets it connect. It opens on Home and reaches for Atlas: the user's first message goes in Home's
 * ask box, which starts a session and opens the Session page, as it does for the user.
 */
export async function openSessionPage(
  engine: FakeEngine,
  server: ServerConnection | null = DEV_SERVER,
) {
  const { user, compose } = await openMainWindow({ engine, server });
  // Reached for unless it is open already: a test cut off by its time limit goes on typing, and a
  // letter typed anywhere opens the next window's box. A second press would open the orb's menu.
  messageBox();
  return { user, messageBox, compose };
}

/** Opens the main window on an existing `teammate` session (SendToUser bubbles). */
export async function openTeammateSession(
  engine: FakeEngine,
  title = "Teammate chat",
  server: ServerConnection | null = DEV_SERVER,
) {
  engine.stored.createdWith("teammate-1", { chat_mode: "teammate" });
  engine.stored.session("teammate-1").title = title;
  const { user, compose } = await openMainWindow({ engine, server });
  await openFromRail(title);
  return { user, messageBox, compose };
}

/** The Session page's box, or Home's ask box before a session opens, reached for as the user
 * does. */
export const messageBox = () => {
  const box = screen.queryByRole("textbox", { name: "Message Atlas" });
  if (box) return box;
  const home = { name: "Ask Atlas" };
  if (!screen.queryByRole("textbox", home)) reachAtlas();
  return screen.getByRole("textbox", home);
};

/** A click, not user-event, and no real timer: some tests run on a fake clock. */
export async function openFromRail(title: string) {
  if (vi.isFakeTimers()) await engineDoes(() => undefined);
  const name = (said: string) => said === title || said === `${title}, waits on you`;
  const row = vi.isFakeTimers()
    ? screen.getByRole("button", { name })
    : await screen.findByRole("button", { name });
  fireEvent.click(row);
  await engineDoes(() => undefined);
}

/** Opens a card settled in a chat from its settled line to the whole card;
 * the line must be on screen already. */
export async function openSettled(card: HTMLElement) {
  fireEvent.click(within(card).getByRole("button", { name: "Show the card" }));
  await engineDoes(() => undefined);
}

/** Let the engine act, then let its frames land and the page render. */
export async function engineDoes(action: () => void): Promise<void> {
  await act(async () => {
    action();
    if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
    else await new Promise((resolve) => setTimeout(resolve, 0));
    flushChatDeltas();
  });
}

/** Let `ms` pass on the fake clock. */
export async function wait(ms: number): Promise<void> {
  await act(() => vi.advanceTimersByTimeAsync(ms));
}

export const sessionLog = () => screen.getByRole("log", { name: "Messages" });

/**
 * One entry per message: who said it ("you" or "atlas"), then what it shows, less words only a
 * screen reader hears.
 */
export const said = () =>
  [...sessionLog().querySelectorAll("article")].map((message) => {
    const seen = message.cloneNode(true) as HTMLElement;
    for (const hidden of seen.querySelectorAll(".sr-only")) hidden.remove();
    return `${message.dataset.role === "rep" ? "you" : "atlas"}${(seen.textContent ?? "").trim()}`;
  });

export const sessionCalls = (engine: FakeEngine) =>
  engine.calls.filter(
    (method) =>
      method === "prompt.submit" ||
      (method.startsWith("session.") && method !== "session.list" && method !== "session.marks"),
  );
