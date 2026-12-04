// On Windows the helper can't announce and Narrator speaks only what the focused window raises, so
// main hands its announcements ("Listening", a capsule notice) to the main window, whose assertive
// region says each once while the window has focus.
import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  $announced,
  ANNOUNCED_MS,
  followAnnouncements,
} from "../../src/renderer/lib/use-main-announcements";
import { openMainWindow } from "./open-main-window";

function fakeAnnouncements() {
  const listeners = new Set<(words: string) => void>();
  return {
    onAnnounce: (listener: (words: string) => void) => {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    announce: (words: string) => {
      for (const listener of listeners) listener(words);
    },
  };
}

function alertSaying(words: string): HTMLElement | null {
  return screen.queryByText(words)?.closest<HTMLElement>("[aria-live]") ?? null;
}

afterEach(() => {
  act(() => $announced.set(null));
  vi.useRealTimers();
});

describe("main's announcements in the main window", () => {
  it("says each in an assertive region, again when the same words come again", async () => {
    const main = fakeAnnouncements();
    await openMainWindow({
      bridge: {
        mainWindow: {
          takeNavigation: async () => null,
          onNavigate: () => () => undefined,
          isFullScreen: async () => false,
          onFullScreen: () => () => undefined,
          isShown: async () => true,
          onShown: () => () => undefined,
          onAnnounce: main.onAnnounce,
        },
      },
    });

    act(() => main.announce("Listening"));
    const region = alertSaying("Listening");
    expect(region?.getAttribute("aria-live")).toBe("assertive");
    const first = region?.firstElementChild;

    act(() => main.announce("Listening"));
    expect(alertSaying("Listening")?.firstElementChild).not.toBe(first);

    act(() => main.announce("Finish setting up Atlas. Open Atlas."));
    expect(alertSaying("Finish setting up Atlas. Open Atlas.")).not.toBeNull();
  });

  it("lets an announcement go once it has been read, a newer one keeping its own time", () => {
    vi.useFakeTimers();
    const main = fakeAnnouncements();
    const stop = followAnnouncements(main);
    main.announce("Listening");
    vi.advanceTimersByTime(ANNOUNCED_MS - 100);
    main.announce("Didn't catch that.");
    vi.advanceTimersByTime(100);
    expect($announced.get()?.words).toBe("Didn't catch that.");
    vi.advanceTimersByTime(ANNOUNCED_MS);
    expect($announced.get()).toBeNull();
    stop();
    main.announce("Listening");
    expect($announced.get()).toBeNull();
  });

  it("listens for nothing where main can't announce (the website)", () => {
    expect(() => followAnnouncements({})()).not.toThrow();
  });
});
