// The main window tells main which chat is open, so an error the desktop logs joins that chat's
// Trace (main/beats.ts `beatErrors`); off a chat it says none is.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

describe("the chat open in the main window", () => {
  beforeEach(() => vi.stubGlobal("indexedDB", undefined));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("is told to main as it opens, and none once the window leaves it", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    const told: (string | null)[] = [];
    const { user } = await openMainWindow({
      engine,
      bridge: {
        mainWindow: {
          takeNavigation: async () => null,
          onNavigate: () => () => undefined,
          isFullScreen: async () => false,
          onFullScreen: () => () => undefined,
          isShown: async () => true,
          onShown: () => () => undefined,
          openChat: (sessionId) => void told.push(sessionId),
        },
      },
    });
    expect(told.at(-1)).toBeNull();

    const chats = within(await screen.findByRole("group", { name: "Chats" }));
    await user.click(await chats.findByRole("button", { name: "How is Acme doing?" }));
    await waitFor(() => expect(told.at(-1)).toBe("acme"));

    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Home",
      }),
    );
    await waitFor(() => expect(told.at(-1)).toBeNull());
  });
});
