// Opens the main window against a fake engine for the Session page's tests, and lets a test drive
// both as the rep would.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import type { ServerConnection } from "../../src/preload/bridge";
import type { FakeEngine } from "./fake-engine";
import { DEV_SERVER, openMainWindow } from "./open-main-window";

/**
 * Opens the main window on a desktop whose main process knows `server`, talking to `engine`, and
 * lets it connect. It opens on Home: the rep's first message goes in Home's ask box, which starts a
 * session and opens the Session page, as it does for the rep.
 */
export async function openSessionPage(
  engine: FakeEngine,
  server: ServerConnection | null = DEV_SERVER,
) {
  const { user, compose } = await openMainWindow({ engine, server });
  return { user, messageBox, compose };
}

/** Where the rep writes now: the Session page's box, or Home's ask box before a session opens. */
export const messageBox = () =>
  screen.queryByRole("textbox", { name: "Message Atlas" }) ??
  screen.getByRole("textbox", { name: "Ask Atlas" });

/** Opens a session from the rail. A click, not user-event, and no waiting on a real timer: some
 * tests run on a fake clock. */
export async function openFromRail(title: string) {
  if (vi.isFakeTimers()) await engineDoes(() => undefined);
  // A chat Atlas is stopped on the user in is named so too (ESO-415); the user reads its title.
  const name = (said: string) => said === title || said === `${title}, waits on you`;
  const row = vi.isFakeTimers()
    ? screen.getByRole("button", { name })
    : await screen.findByRole("button", { name });
  fireEvent.click(row);
  await engineDoes(() => undefined);
}

/** Opens a card settled in a chat from its settled line to the whole card (GLOSSARY: Settled
 * line); the line must be on screen already. */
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
  });
}

/** Let `ms` pass on the fake clock. */
export async function wait(ms: number): Promise<void> {
  await act(() => vi.advanceTimersByTimeAsync(ms));
}

/** The open session's messages, as the page shows them. */
export const sessionLog = () => screen.getByRole("log", { name: "Messages" });

/** What the transcript shows, one entry per message: who said it ("you" or "atlas"), then what
 * it shows, leaving out words only a screen reader hears and the space a streaming reply ends on. */
export const said = () =>
  [...sessionLog().querySelectorAll("article")].map((message) => {
    const seen = message.cloneNode(true) as HTMLElement;
    for (const hidden of seen.querySelectorAll(".sr-only")) hidden.remove();
    return `${message.dataset.role === "rep" ? "you" : "atlas"}${(seen.textContent ?? "").trim()}`;
  });

/** Session execution traffic, independent of background capacity and rail reads. */
export const sessionCalls = (engine: FakeEngine) =>
  engine.calls.filter(
    (method) =>
      method === "prompt.submit" ||
      (method.startsWith("session.") && method !== "session.list" && method !== "session.marks"),
  );
