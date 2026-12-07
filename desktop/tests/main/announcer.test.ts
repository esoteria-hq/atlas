// An announcement reaches the user's screen reader while focus stays in the user's app: the helper
// on a Mac; on Windows the main window's live region while that window has focus, else a Windows
// notification when a screen reader runs, as Narrator reads one from behind and nothing else.
import { describe, expect, it, vi } from "vitest";
import { announcer, spokenNotification } from "../../src/main/announcer";

const native = vi.hoisted(() => ({
  shown: [] as { options: object; closed: boolean }[],
}));
vi.mock("electron", () => ({
  Notification: class {
    private readonly seen: { options: object; closed: boolean };
    constructor(options: object) {
      this.seen = { options, closed: false };
    }
    show() {
      native.shown.push(this.seen);
    }
    close() {
      this.seen.closed = true;
    }
  },
}));

async function heard(
  platform: NodeJS.Platform,
  { focused = false, screenReader = false }: { focused?: boolean; screenReader?: boolean } = {},
) {
  const helper: string[] = [];
  const mainWindow: string[] = [];
  const notification: string[] = [];
  const announce = announcer(platform, {
    helper: (words) => void helper.push(words),
    mainWindow: (words) => void mainWindow.push(words),
    notification: (words) => void notification.push(words),
    mainWindowFocused: () => focused,
    screenReader: () => Promise.resolve(screenReader),
  });
  announce("Listening");
  announce("Your microphone is silent.");
  await new Promise((resolve) => setTimeout(resolve, 0));
  return { helper, mainWindow, notification };
}

const BOTH = ["Listening", "Your microphone is silent."];

describe("an announcement", () => {
  it("goes to the helper on a Mac, as VoiceOver says it whatever has focus", async () => {
    expect(await heard("darwin", { screenReader: true })).toEqual({
      helper: BOTH,
      mainWindow: [],
      notification: [],
    });
  });

  it("goes to the main window on Windows while that window has focus", async () => {
    expect(await heard("win32", { focused: true, screenReader: true })).toEqual({
      helper: [],
      mainWindow: BOTH,
      notification: [],
    });
  });

  it("is a Windows notification while another app has focus and a screen reader runs", async () => {
    expect(await heard("win32", { screenReader: true })).toEqual({
      helper: [],
      mainWindow: [],
      notification: BOTH,
    });
  });

  it("shows no notification on Windows when no screen reader runs", async () => {
    expect(await heard("win32")).toEqual({
      helper: [],
      mainWindow: BOTH,
      notification: [],
    });
  });

  it("goes to the main window on Windows when that window takes focus while the helper answers", async () => {
    let focused = false;
    let answer: (on: boolean) => void = () => undefined;
    const mainWindow: string[] = [];
    const notification: string[] = [];
    const announce = announcer("win32", {
      helper: () => undefined,
      mainWindow: (words) => void mainWindow.push(words),
      notification: (words) => void notification.push(words),
      mainWindowFocused: () => focused,
      screenReader: () => new Promise((resolve) => (answer = resolve)),
    });
    announce("Listening");
    focused = true;
    answer(true);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect({ mainWindow, notification }).toEqual({ mainWindow: ["Listening"], notification: [] });
  });

  it("on Windows never waits on the helper once it has answered, and asks it again every 10 s", async () => {
    vi.useFakeTimers();
    try {
      const asks: ((on: boolean) => void)[] = [];
      const mainWindow: string[] = [];
      const notification: string[] = [];
      const announce = announcer("win32", {
        helper: () => undefined,
        mainWindow: (words) => void mainWindow.push(words),
        notification: (words) => void notification.push(words),
        mainWindowFocused: () => false,
        screenReader: () => new Promise((resolve) => asks.push(resolve)),
      });
      expect(asks).toHaveLength(1);
      asks[0]?.(true);
      await vi.advanceTimersByTimeAsync(0);

      announce("Listening");
      await vi.advanceTimersByTimeAsync(0);
      expect(asks).toHaveLength(1);
      expect(notification).toEqual(["Listening"]);

      await vi.advanceTimersByTimeAsync(10_000);
      expect(asks).toHaveLength(2);
      announce("Your microphone is silent.");
      await vi.advanceTimersByTimeAsync(0);
      expect(notification).toEqual(BOTH);

      asks[1]?.(false);
      await vi.advanceTimersByTimeAsync(0);
      announce("Atlas can't be reached.");
      await vi.advanceTimersByTimeAsync(0);
      expect({ mainWindow, notification }).toEqual({
        mainWindow: ["Atlas can't be reached."],
        notification: BOTH,
      });
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("a Windows notification that says an announcement", () => {
  it("shows the words alone, silently, and leaves none behind in Notification Center", () => {
    vi.useFakeTimers();
    try {
      spokenNotification("Your microphone is silent.");
      expect(native.shown).toEqual([
        {
          options: { title: "Your microphone is silent.", silent: true },
          closed: false,
        },
      ]);
      vi.advanceTimersByTime(4_999);
      expect(native.shown[0]?.closed).toBe(false);
      vi.advanceTimersByTime(1);
      expect(native.shown[0]?.closed).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});
