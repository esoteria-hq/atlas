// Atlas's own window as main reaches it over IPC
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md).
import { describe, expect, it } from "vitest";
import type { HeardOutcome } from "../../src/preload/bridge";
import { AtlasWindow, type WindowPage } from "../../src/main/compose/atlas-window";

class FakePage implements WindowPage {
  loading = false;
  crashed = false;
  readonly sent: [string, ...unknown[]][] = [];
  send = (channel: string, ...args: unknown[]): void => {
    this.sent.push([channel, ...args]);
  };
  isLoading = (): boolean => this.loading;
  isCrashed = (): boolean => this.crashed;
}

function atlasWindow() {
  const main = new FakePage();
  let focused = true;
  let ids = 0;
  const window = new AtlasWindow({
    page: () => main,
    focused: () => focused,
    newId: () => `words-${++ids}`,
    now: () => 1_000_000,
  });
  return {
    window,
    main,
    focus: (now: boolean) => {
      focused = now;
    },
  };
}

const settled = async <T>(promise: Promise<T>): Promise<T | "pending"> =>
  Promise.race([promise, new Promise<"pending">((done) => setTimeout(() => done("pending"), 0))]);

describe("whether Atlas's window is in front for a press", () => {
  it("is, focused with a screen that takes the key", () => {
    const { window, main } = atlasWindow();
    window.saidTakesKey(main, true);

    expect(window.inFront()).toBe(true);
  });

  it("isn't with a takeover on screen (onboarding, permissions, signed out), even focused", () => {
    const { window, main } = atlasWindow();
    window.saidTakesKey(main, true);
    window.saidTakesKey(main, false);

    expect(window.inFront()).toBe(false);
  });

  it("isn't before its page has said, nor while it reloads or after it crashed", () => {
    const { window, main } = atlasWindow();
    expect(window.inFront()).toBe(false);

    window.saidTakesKey(main, true);
    main.loading = true;
    expect(window.inFront()).toBe(false);
    main.loading = false;
    main.crashed = true;
    expect(window.inFront()).toBe(false);
  });

  it("isn't when another window has the focus", () => {
    const { window, main, focus } = atlasWindow();
    window.saidTakesKey(main, true);
    focus(false);

    expect(window.inFront()).toBe(false);
  });

  it("says its screen takes the key whether or not it has the focus, as verify-atlas's say asks", () => {
    const { window, main, focus } = atlasWindow();
    focus(false);
    window.saidTakesKey(main, true);
    expect(window.takesKey()).toBe(true);

    window.saidTakesKey(main, false);
    expect(window.takesKey()).toBe(false);
  });

  it("hears only the main window's page say it", () => {
    const { window } = atlasWindow();
    window.saidTakesKey(new FakePage(), true);

    expect(window.inFront()).toBe(false);
  });
});

describe("words handed to Atlas's window", () => {
  it("go to its page with when they must be taken by, then are taken and answered", async () => {
    const { window, main } = atlasWindow();

    const handOver = window.hand("send it", 1_500);

    expect(main.sent).toEqual([
      ["compose:heard", { id: "words-1", words: "send it", takeBy: 1_001_250 }],
    ]);
    expect(await settled(handOver.taken)).toBe("pending");
    window.took(main, "words-1");
    expect(await settled(handOver.taken)).toBeUndefined();
    const acted: HeardOutcome = {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    };
    window.answered(main, "words-1", acted);
    expect(await settled(handOver.outcome)).toEqual(acted);
  });

  it("dropped, the page is told, and an answer after that is never heard", async () => {
    const { window, main } = atlasWindow();
    const handOver = window.hand("send it", 1_500);

    handOver.drop();
    window.answered(main, "words-1", {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    });

    expect(main.sent.at(-1)).toEqual(["compose:drop", "words-1"]);
    expect(await settled(handOver.outcome)).toBe("pending");
  });

  it("another page can't take or answer them", async () => {
    const { window } = atlasWindow();
    const handOver = window.hand("send it", 1_500);
    const other = new FakePage();

    window.took(other, "words-1");
    window.answered(other, "words-1", {
      kind: "acted",
      notice: "Sending it in 5 seconds.",
      short: "Sending it.",
    });

    expect(await settled(handOver.taken)).toBe("pending");
    expect(await settled(handOver.outcome)).toBe("pending");
  });
});

it("only the same page and press can deliver a pending answer", async () => {
  const { window, main } = atlasWindow();
  const hand = window.hand("What changed?", 1500);
  window.took(main, "words-1");
  window.answered(main, "words-1", { kind: "following", sent: { kind: "sent", to: "page" } });
  const outcome = await hand.outcome;
  if (outcome.kind !== "following") throw new Error("No answer expected");
  const reply = { kind: "reply" as const, reply: { kind: "answer" as const, text: "A new date." } };
  window.answered(new FakePage(), "words-1", reply);
  window.answered(main, "words-2", reply);
  expect(await settled(outcome.reply)).toBe("pending");
  window.answered(main, "words-1", reply);
  expect(await settled(outcome.reply)).toEqual(reply.reply);
});
