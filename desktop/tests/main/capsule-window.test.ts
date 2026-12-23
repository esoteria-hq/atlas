// The capsule window (main/capsule.ts) over a fake Electron.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { EXTERNAL, type FakeWindow, made, screens, WORK_AREA } from "./fake-capsule-electron";

vi.mock("electron", async () => (await import("./fake-capsule-electron")).electron);

async function openWindow() {
  const { CapsuleWindow } = await import("../../src/main/capsule");
  const capsule = new CapsuleWindow({ platform: "darwin" });
  capsule.open();
  capsule.rendererReady();
  capsule.pressOpen();
  const window = made.at(-1);
  if (!window) throw new Error("no window");
  return { capsule, window };
}

const foot = WORK_AREA.y + WORK_AREA.height;

describe("the capsule window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it("loads the packaged page as a packaged Atlas, whatever ELECTRON_RENDERER_URL says", async () => {
    vi.stubEnv("ELECTRON_RENDERER_URL", "http://127.0.0.1:18977/");
    const { window } = await openWindow();

    expect(window.loaded).toMatch(/^file:.*\/renderer\/index\.html#capsule$/);
  });

  it("opens no developer tools on a user's install", async () => {
    const { window } = await openWindow();

    expect(window.options.webPreferences?.devTools).toBe(false);
  });

  it("sits centred on the work area's foot, as tall as what its renderer shows", async () => {
    const { capsule, window } = await openWindow();

    capsule.show({ kind: "listening" });
    capsule.fitHeight(114);

    expect(window.bounds).toEqual({ x: 420, y: foot - 114, width: 600, height: 114 });
  });

  it("grows upward for an answer, its foot staying put, never closer than 24px to the top", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "answer", text: "Thursday works.", insertable: true, line: null });

    capsule.fitHeight(320);
    const answer = { ...window.bounds };
    capsule.fitHeight(5_000);

    expect(answer).toEqual({ x: 420, y: foot - 320, width: 600, height: 320 });
    expect(window.bounds.y).toBe(WORK_AREA.y + 24);
    expect(window.bounds.y + window.bounds.height).toBe(foot);
  });

  it("tells a verify run where it stands, how opaque, what it shows and its display, changing nothing", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
    capsule.fitHeight(200);
    vi.advanceTimersByTime(50);
    const shown = capsule.inspect();
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);

    expect(shown).toEqual({
      bounds: { x: 420, y: foot - 200, width: 600, height: 200 },
      opacity: 1,
      view: "answer",
      display: WORK_AREA,
      press: null,
    });
    expect(shown.bounds.y + shown.bounds.height).toBe(shown.display.y + shown.display.height);
    expect(capsule.inspect()).toMatchObject({ opacity: 0, view: "hidden" });
    expect(window.sent.at(-1)).toEqual({ kind: "hidden", closing: true });
  });

  it("shows a bead out of parked once its renderer reports its size, and times it on a verify run", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow({ marks: true });
    capsule.open();
    capsule.rendererReady();
    capsule.pressOpen();
    const window = made.at(-1);
    if (!window) throw new Error("no window");
    capsule.pressed();
    capsule.show({ kind: "listening", bead: true });
    const beforeItsSize = window.opacity;
    capsule.fitHeight(114);
    capsule.painted();

    expect(beforeItsSize).toBe(0);
    expect(window.opacity).toBe(1);
    const press = capsule.inspect().press;
    expect(press?.sentAfterPressMs).toBeGreaterThanOrEqual(0);
    expect(press?.paintedAfterSentMs).toBeGreaterThanOrEqual(0);
  });

  it("times a bead from the key itself when the helper said when it went down", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow({ marks: true });
    capsule.open();
    capsule.rendererReady();
    capsule.pressOpen();
    const keyWentDown = performance.now() - 30;
    capsule.pressed(keyWentDown);
    capsule.show({ kind: "listening", bead: true });
    const press = capsule.inspect().press;
    expect(press?.fromKey).toBe(true);
    expect(press?.sentAfterPressMs).toBeGreaterThanOrEqual(30);

    capsule.pressed();
    capsule.show({ kind: "listening", bead: true });
    expect(capsule.inspect().press?.fromKey).toBe(false);
  });

  it("keeps no timings off a verify run", async () => {
    const { capsule } = await openWindow();
    capsule.pressed();
    capsule.show({ kind: "listening", bead: true });
    capsule.painted();
    expect(capsule.inspect().press).toBeNull();
  });

  it("fades a spoiled press's bead with no exit, and parks once the fade is done", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "listening", bead: true });
    capsule.fitHeight(114);
    capsule.show({ kind: "hidden", closing: false });
    expect(window.sent.at(-1)).toEqual({ kind: "hidden", closing: false });
    vi.advanceTimersByTime(139);
    expect(window.opacity).toBe(1);
    vi.advanceTimersByTime(2);
    expect(window.opacity).toBe(0);
  });

  it("tells a view with a sheet the room its display gives it: 480 wide from 1440, 60% tall", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "answer", text: "Thursday works.", insertable: false, line: null });
    capsule.show({ kind: "notice", text: "Done." });
    expect(window.sent.at(-2)).toMatchObject({
      kind: "answer",
      sheetWidest: 480,
      sheetTallest: 525,
    });
    expect(window.sent.at(-1)).toEqual({ kind: "notice", text: "Done." });
    const { sheetRoom } = await import("../../src/shared/capsule-place");
    expect(sheetRoom({ width: 1280, height: 775 })).toEqual({
      sheetWidest: 420,
      sheetTallest: 465,
    });
    expect(sheetRoom({ width: 2560, height: 1415 })).toEqual({
      sheetWidest: 480,
      sheetTallest: 560,
    });
  });

  it("sizes the writing sheet, accepts a decision and lets clicks through while writing", async () => {
    const { capsule, window } = await openWindow();
    const take = { kind: "writing", id: "1", app: "Mail", text: "Thursday works." } as const;
    capsule.show({ ...take, stage: "working" });
    expect(window.forwards).toBe(false);
    for (const stage of ["review", "held", "uncertain"] as const) {
      capsule.show({ ...take, stage });
      expect(window.sent.at(-1)).toMatchObject({ sheetWidest: 480, sheetTallest: 525 });
      expect(window.forwards).toBe(true);
    }
    capsule.show({ ...take, stage: "undo" });
    expect(window.forwards).toBe(true);
    expect(window.focusable).toBe(false);
  });

  it("takes a click on a notice with a key, carries it out once, and goes; holds it at least 6 s", async () => {
    const { capsule, window } = await openWindow();
    const act = { label: "Open Settings", does: "mic-settings" } as const;
    capsule.show({ kind: "notice", text: "Atlas needs the microphone.", act });
    capsule.fitHeight(114);
    const clickable = window.forwards;
    vi.advanceTimersByTime(5_999);
    const stillUp = window.sent.at(-1)?.kind;
    const taken = capsule.takeNoticeAct();
    const again = capsule.takeNoticeAct();

    expect(clickable).toBe(true);
    expect(stillUp).toBe("notice");
    expect(taken).toEqual(act);
    expect(again).toBeNull();
    expect(window.sent.at(-1)).toEqual({ kind: "hidden", closing: "fast" });

    capsule.show({ kind: "notice", text: "Didn't catch that." });
    expect(window).toMatchObject({ ignoresMouse: true, forwards: false });
  });

  it("says each notice it shows for VoiceOver in its live region's words, as it never takes focus", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const said: string[] = [];
    const capsule = new CapsuleWindow({ announce: (words) => void said.push(words) });
    capsule.open();
    capsule.rendererReady();
    capsule.pressOpen();
    capsule.show({ kind: "listening" });
    capsule.show({ kind: "notice", text: "and speak", how: "Hold", caps: ["⌥", "Space"] });
    capsule.show({
      kind: "notice",
      text: "Atlas needs the microphone.",
      act: { label: "Open Settings", does: "mic-settings" },
    });
    capsule.show({ kind: "notice", text: "Copied. Press ⌘V." });
    expect(said).toEqual([
      "Hold ⌥ Space and speak",
      "Atlas needs the microphone. Open Settings.",
      "Copied. Press ⌘V.",
    ]);
  });

  it("says nothing of a notice it drops for want of a press", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const said: string[] = [];
    const capsule = new CapsuleWindow({ announce: (words) => void said.push(words) });
    capsule.open();
    capsule.rendererReady();
    capsule.show({ kind: "notice", text: "Didn't catch that." });
    expect(said).toEqual([]);
  });

  it("never shrinks below the capsule alone", async () => {
    const { capsule, window } = await openWindow();

    capsule.show({ kind: "notice", text: "Done." });
    capsule.fitHeight(10);

    expect(window.bounds.height).toBe(114);
  });

  it.each(["darwin", "win32"])(
    "on %s parks transparent and click-through, never hidden, and stays out of screenshots",
    async (platform) => {
      const { CapsuleWindow } = await import("../../src/main/capsule");
      const capsule = new CapsuleWindow({ platform });
      capsule.open();
      const window = made.at(-1);
      if (!window) throw new Error("no window");
      window.readyToShow();
      capsule.rendererReady();
      capsule.pressOpen();
      capsule.show({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
      capsule.fitHeight(114);
      const answering = { opacity: window.opacity, forwards: window.forwards };

      capsule.show({ kind: "hidden" });
      vi.advanceTimersByTime(1_000);

      expect(answering).toEqual({ opacity: 1, forwards: true });
      expect(window).toMatchObject({
        opacity: 0,
        ignoresMouse: true,
        forwards: false,
        shown: true,
      });
      expect(window.protectedFromCapture).toBe(true);
    },
  );

  // A Linux desktop with no compositor draws a transparent window black.
  it("on Linux is on the screen only while a view shows: never parked, never before it is drawn", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow({ platform: "linux" });
    capsule.open();
    const window = made.at(-1);
    if (!window) throw new Error("no window");
    window.readyToShow();
    capsule.rendererReady();
    const parked = window.shown;
    capsule.pressOpen();
    capsule.show({ kind: "notice", text: "Your microphone stopped. Reconnect it." });
    const beforeItsSize = window.shown;
    capsule.fitHeight(114);
    const showing = { shown: window.shown, opacity: window.opacity };
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);
    const parkedAgain = window.shown;
    capsule.show({ kind: "listening" });
    capsule.fitHeight(114);

    expect([parked, beforeItsSize]).toEqual([false, false]);
    expect(showing).toEqual({ shown: true, opacity: 1 });
    expect(parkedAgain).toBe(false);
    expect(window.shown).toBe(true);
  });

  it("plays the exit before it parks: 180 ms and a frame, sheet or not; Esc's fast fade 120 ms", async () => {
    const { capsule, window } = await openWindow();
    const parksAfter = (hidden: { kind: "hidden"; closing?: "fast" }, shown: () => void) => {
      shown();
      capsule.fitHeight(114);
      vi.advanceTimersByTime(50);
      capsule.show(hidden);
      let ms = 0;
      while (window.opacity !== 0 && ms < 2_000) {
        vi.advanceTimersByTime(1);
        ms += 1;
      }
      return ms;
    };
    const answer = () =>
      capsule.show({ kind: "answer", text: "Thursday works.", insertable: true, line: null });
    const listening = () => capsule.show({ kind: "listening" });

    expect(parksAfter({ kind: "hidden" }, answer)).toBe(220);
    expect(parksAfter({ kind: "hidden" }, listening)).toBe(220);
    expect(parksAfter({ kind: "hidden", closing: "fast" }, answer)).toBe(160);
    expect(window.sent.filter((view) => view.kind === "hidden")).toEqual([
      { kind: "hidden", closing: true },
      { kind: "hidden", closing: true },
      { kind: "hidden", closing: "fast" },
    ]);
  });

  it("holds the done beat 1.2 s with words and 400 ms with the check alone, then plays the exit", async () => {
    const { capsule, window } = await openWindow();
    const heldFor = (words: string | null) => {
      capsule.show({ kind: "done", words });
      capsule.fitHeight(114);
      const from = window.sent.length;
      let ms = 0;
      while (!window.sent.slice(from).some((view) => view.kind === "hidden") && ms < 5_000) {
        vi.advanceTimersByTime(1);
        ms += 1;
      }
      vi.advanceTimersByTime(1_000);
      return ms;
    };
    expect(heldFor("Sending it.")).toBe(1_200);
    expect(heldFor(null)).toBe(400);
  });

  it("a view out of nothing shows only once its renderer has drawn it at its size", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({
      kind: "meeting-offer",
      title: "Buyer call",
      scheduled: true,
      closesAt: 60_000,
      waitMs: 60_000,
      meeting: null,
    });
    const before = window.opacity;
    capsule.fitHeight(240);
    const grown = { opacity: window.opacity, height: window.bounds.height };
    vi.advanceTimersByTime(34);

    expect([before, grown]).toEqual([0, { opacity: 0, height: 240 }]);
    expect(window.opacity).toBe(1);
  });

  it("shows at once when the renderer's size is the one it has, and anyway if it never says", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "listening" });
    capsule.fitHeight(114);
    const sameSize = window.opacity;
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);

    capsule.show({ kind: "listening" });
    vi.advanceTimersByTime(999);
    const silent = window.opacity;
    vi.advanceTimersByTime(1);

    expect([sameSize, silent, window.opacity]).toEqual([1, 0, 1]);
  });

  it("a view replacing one on screen shows at once", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "listening" });
    capsule.fitHeight(114);
    capsule.show({ kind: "notice", text: "Done." });

    expect(window.opacity).toBe(1);
  });

  it("a press that starts during the exit cancels the parking", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "listening" });
    capsule.show({ kind: "hidden" });

    capsule.show({ kind: "listening" });
    vi.advanceTimersByTime(1_000);

    expect(window.opacity).toBe(1);
  });

  it("keeps a notice up long enough to read it: 300 ms a word, from 2.6 s to 9 s", async () => {
    const { capsule, window } = await openWindow();
    const twentyWords = Array.from({ length: 20 }, (_, i) => `word${i}`).join(" ");

    capsule.show({ kind: "notice", text: twentyWords });
    vi.advanceTimersByTime(5_900);
    const read = window.opacity;
    vi.advanceTimersByTime(100);
    const closing = window.sent.at(-1);
    vi.advanceTimersByTime(490);

    expect(read).toBe(1);
    expect(closing).toEqual({ kind: "hidden", closing: true });
    expect(window.opacity).toBe(0);
  });

  describe("while a recording's check-in waits for its answer", () => {
    const recording = {
      kind: "meeting-check-in",
      title: "Buyer call",
      startedAt: 0,
      stopsAt: 7_260_000,
      waitMs: 60_000,
    } as const;

    it("comes back to the check-in, keys and all, when a Dictate press over it ends", async () => {
      const { capsule, window } = await openWindow();
      capsule.rest(recording);
      capsule.fitHeight(114);
      expect(window.sent.at(-1)).toEqual(recording);

      capsule.show({ kind: "listening" });
      capsule.show({ kind: "hidden" });

      expect(window.sent.at(-1)).toEqual(recording);
      expect(window.opacity).toBe(1);
      expect(window.forwards).toBe(true);
    });

    it("comes back to the check-in when a notice over it has been read", async () => {
      const { capsule, window } = await openWindow();
      capsule.rest(recording);
      capsule.show({ kind: "notice", text: "Copied." });

      vi.advanceTimersByTime(9_000);

      expect(window.sent.at(-1)).toEqual(recording);
    });

    it("waits under a press already showing, and closes once it is answered", async () => {
      const { capsule, window } = await openWindow();
      capsule.show({ kind: "working", going: false, line: null });
      capsule.rest(recording);
      expect(window.sent.at(-1)).toEqual({ kind: "working", going: false, line: null });

      capsule.show({ kind: "hidden" });
      expect(window.sent.at(-1)).toEqual(recording);
      capsule.rest(null);

      expect(window.sent.at(-1)).toEqual({ kind: "hidden", closing: true });
    });
  });
});

describe("the capsule window on two displays", () => {
  const OVER_THE_EXTERNAL = { x: 1600, y: 120, width: 900, height: 700 };
  const externalFoot = EXTERNAL.y + EXTERNAL.height;
  beforeEach(() => {
    vi.useFakeTimers();
    screens.areas = [WORK_AREA, EXTERNAL];
  });
  afterEach(() => {
    vi.useRealTimers();
    screens.areas = [];
  });

  it("a press's bead moves to the display of the window the user works in", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "listening", bead: true });
    expect(window.bounds.x).toBe(420);
    capsule.frontWindow(OVER_THE_EXTERNAL);
    capsule.fitHeight(114);
    expect(window.bounds).toEqual({
      x: EXTERNAL.x + (EXTERNAL.width - 600) / 2,
      y: externalFoot - 114,
      width: 600,
      height: 114,
    });
    capsule.show({ kind: "listening" });
    expect(window.bounds.x).toBe(EXTERNAL.x + 660);
  });

  it("a press told where the window is before it shows opens there, its sheet sized there", async () => {
    const { capsule, window } = await openWindow();
    capsule.frontWindow(OVER_THE_EXTERNAL);
    capsule.show({ kind: "answer", text: "Thursday works.", insertable: false, line: null });
    expect(window.bounds.x).toBe(EXTERNAL.x + 660);
    expect(window.sent.at(-1)).toMatchObject({ sheetWidest: 480, sheetTallest: 560 });
  });

  it("opens under the pointer when the helper can't say, and the next press forgets the last window", async () => {
    const { capsule, window } = await openWindow();
    capsule.frontWindow(OVER_THE_EXTERNAL);
    capsule.show({ kind: "listening", bead: true });
    expect(window.bounds.x).toBe(EXTERNAL.x + 660);
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);
    capsule.pressOver();
    capsule.pressOpen();
    capsule.show({ kind: "listening", bead: true });
    expect(window.bounds.x).toBe(420);
  });

  it("the first press, before the window is made, opens on the front window's display", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow();
    capsule.pressOpen();
    capsule.frontWindow(OVER_THE_EXTERNAL);
    capsule.show({ kind: "listening" });
    expect(made.at(-1)?.bounds.x).toBe(EXTERNAL.x + 660);
  });

  it("a view already standing stays where it is when a press over it is told of another display", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "listening" });
    capsule.pressOpen();
    capsule.frontWindow(OVER_THE_EXTERNAL);
    expect(window.bounds.x).toBe(420);
  });
});

describe("the capsule window at launch", () => {
  it("is made only when opened or first needed, never by Atlas starting", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const before = made.length;
    const capsule = new CapsuleWindow();
    expect(made.length).toBe(before);
    capsule.pressOpen();
    capsule.show({ kind: "listening" });
    expect(made.length).toBe(before + 1);
    expect(made.at(-1)?.protectedFromCapture).toBe(true);
  });

  it("takes the Sounds switch at launch without being made, and tells its renderer first", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const before = made.length;
    const capsule = new CapsuleWindow();
    capsule.setSounds(false);
    expect(made.length).toBe(before);

    const window = capsule.open() as unknown as FakeWindow;
    capsule.pressOpen();
    capsule.show({ kind: "listening" });
    capsule.rendererReady();
    expect(window.channels[0]).toBe("capsule:sounds");
  });

  it("hides from recordings until the user's switch shows it there, and hides again once it's off", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow();
    const window = capsule.open() as unknown as FakeWindow;
    expect(window.protectedFromCapture).toBe(true);
    capsule.setInRecordings(true);
    expect(window.protectedFromCapture).toBe(false);
    capsule.setInRecordings(false);
    expect(window.protectedFromCapture).toBe(true);
  });

  it("takes the recordings switch at launch without being made, and is made showing in them", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const before = made.length;
    const capsule = new CapsuleWindow();
    capsule.setInRecordings(true);
    expect(made.length).toBe(before);
    capsule.pressOpen();
    capsule.show({ kind: "listening" });
    expect(made.at(-1)?.protectedFromCapture).toBe(false);
  });

  it("holds what main says until its renderer listens, then says it in order", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow();
    const window = capsule.open() as unknown as FakeWindow;
    capsule.pressOpen();
    capsule.show({ kind: "listening" });
    capsule.show({ kind: "notice", text: "Words" });
    expect(window.sent).toEqual([]);
    capsule.rendererReady();
    expect(window.sent.map((view) => view.kind)).toEqual(["listening", "notice"]);
  });
});

describe("the capsule window when its renderer dies", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("reloads it, and tells the new renderer what shows, then what main said meanwhile", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const { capsule, window } = await openWindow();
    let gone = 0;
    capsule.onRendererGone = () => {
      gone += 1;
    };
    capsule.show({ kind: "listening" });
    const before = window.sent.length;

    window.rendererDies();
    capsule.show({ kind: "notice", text: "Dictate stopped." });

    expect(window.reloads).toBe(1);
    expect(gone).toBe(1);
    expect(window.sent).toHaveLength(before);
    capsule.rendererReady();
    expect(window.sent.slice(before).map((view) => view.kind)).toEqual(["listening", "notice"]);
    warn.mockRestore();
  });
});

describe("only a press opens the capsule", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const VIEWS = [
    { kind: "writing", id: "1", app: "Mail", text: "Thursday works.", stage: "review" },
    { kind: "notice", text: "Atlas's keys aren't armed." },
    { kind: "answer", text: "Thursday works.", insertable: false, line: null },
    { kind: "working", going: true, line: "Checking your calendar" },
    { kind: "listening" },
    { kind: "questions", lead: "", questions: [], line: null },
    { kind: "done", words: null },
  ] satisfies CapsuleView[];

  async function unprompted() {
    const { CapsuleWindow, UNPROMPTED_D1_EXEMPT } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow();
    const window = capsule.open() as unknown as FakeWindow;
    capsule.rendererReady();
    return { capsule, window, UNPROMPTED_D1_EXEMPT };
  }

  it("drops every view out of hidden with no press: parked, nothing sent", async () => {
    const { capsule, window } = await unprompted();
    for (const view of VIEWS) capsule.show(view);
    expect(window.sent).toEqual([]);
    expect(window.opacity).toBe(0);
  });

  it("shows each inside a press, and its aftermath 10 s after; not at 11 s", async () => {
    const { capsule, window } = await unprompted();
    for (const view of VIEWS) {
      capsule.pressOpen();
      capsule.show(view);
      capsule.show({ kind: "hidden" });
      capsule.pressOver();
      vi.advanceTimersByTime(1_000);
    }
    expect(window.sent.filter((view) => view.kind !== "hidden").map((view) => view.kind)).toEqual(
      VIEWS.map((view) => view.kind),
    );
    const before = window.sent.length;
    capsule.pressOpen();
    capsule.pressOver();
    vi.advanceTimersByTime(9_000);
    capsule.show({ kind: "notice", text: "Copied. Press ⌘V." });
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(2_000);
    capsule.show({ kind: "notice", text: "Copied. Press ⌘V." });
    expect(window.sent.slice(before).map((view) => view.kind)).toEqual(["notice", "hidden"]);
  });

  it("lets only a meeting's offer, its check-in and its notices open it by themselves", async () => {
    const { capsule, window, UNPROMPTED_D1_EXEMPT } = await unprompted();
    expect(UNPROMPTED_D1_EXEMPT).toEqual(["meeting-offer", "meeting-check-in"]);
    capsule.show(
      {
        kind: "meeting-offer",
        title: "Zoom meeting",
        scheduled: false,
        closesAt: Date.now() + 60_000,
        waitMs: 60_000,
        meeting: null,
      },
      "meeting",
    );
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);
    capsule.show({ kind: "notice", text: "Recording stopped." }, "meeting");
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);
    capsule.show({ kind: "answer", text: "Hi", insertable: false, line: null }, "meeting");
    capsule.show({
      kind: "meeting-check-in",
      title: "Acme",
      startedAt: 0,
      stopsAt: Date.now() + 60_000,
      waitMs: 60_000,
    });
    expect(window.sent.filter((view) => view.kind !== "hidden").map((view) => view.kind)).toEqual([
      "meeting-offer",
      "notice",
    ]);
  });

  it("is opened by no launch line: keys.ts and index.ts call show only inside a press", () => {
    const read = (path: string) =>
      readFileSync(join(__dirname, "../../src/main", path), "utf8").replace(/^\s*\/\/.*$/gm, "");
    expect(read("keys.ts")).not.toMatch(/capsule\.show/);
    const index = read("index.ts");
    for (const at of [...index.matchAll(/capsule\.show\(/g)].map((m) => m.index ?? 0))
      expect(index.slice(Math.max(0, at - 80), at)).toContain("capsule.pressOpen();");
  });
});

describe("the capsule's empty glass is not there", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const answer: CapsuleView = {
    kind: "answer",
    text: "Thursday works.",
    insertable: false,
    line: null,
  };

  it("passes the mouse through its glass and takes it over the sheet or the bar", async () => {
    const { capsule, window } = await openWindow();
    capsule.show(answer);
    const atFirst = { ignores: window.ignoresMouse, forwards: window.forwards };
    capsule.glass(false);
    const onTheSheet = { ignores: window.ignoresMouse, forwards: window.forwards };
    capsule.glass(true);

    expect(atFirst).toEqual({ ignores: true, forwards: true });
    expect(onTheSheet).toEqual({ ignores: false, forwards: false });
    expect(window).toMatchObject({ ignoresMouse: true, forwards: true });
  });

  it("a view with nothing to press ignores the mouse whatever the pointer does", async () => {
    const { capsule, window } = await openWindow();
    capsule.show({ kind: "working", going: true, line: "Reading the email" });
    capsule.glass(false);
    expect(window).toMatchObject({ ignoresMouse: true, forwards: false });
  });

  it("a view out of hidden starts over glass; one sent again under a still pointer keeps it", async () => {
    const { capsule, window } = await openWindow();
    capsule.show(answer);
    capsule.glass(false);
    capsule.show({ ...answer, closesAt: Date.now() + 5_000 });
    const resent = window.ignoresMouse;
    capsule.show({ kind: "hidden" });
    vi.advanceTimersByTime(1_000);
    capsule.show(answer);
    expect(resent).toBe(false);
    expect(window).toMatchObject({ ignoresMouse: true, forwards: true });
  });

  it("measures a click outside against the sheet's and the bar's boxes, not the window", async () => {
    const { capsule, window } = await openWindow();
    capsule.show(answer);
    capsule.fitHeight(300, [
      { x: 100, y: 40, width: 400, height: 200 },
      { x: 276, y: 250, width: 48, height: 36 },
    ]);
    const { x, y } = window.bounds;

    expect(capsule.contains(x + 20, y + 100)).toBe(false);
    expect(capsule.contains(x + 150, y + 100)).toBe(true);
    expect(capsule.contains(x + 290, y + 260)).toBe(true);
    expect(capsule.contains(x + 150, y + 245)).toBe(false);
  });
});

describe("the answer's paint timing, verify runs only", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("keeps when the whole answer was first on the sheet after its view was sent", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const capsule = new CapsuleWindow({ marks: true });
    capsule.open();
    capsule.rendererReady();
    capsule.pressOpen();
    capsule.pressed();
    capsule.show({ kind: "answer", text: "Thursday works.", insertable: false, line: null });
    capsule.painted("answer");
    expect(capsule.inspect().answer?.paintedAfterSentMs).toBeGreaterThanOrEqual(0);
  });

  it("exposes soundsOn reflecting the Sounds switch", async () => {
    const { capsule } = await openWindow();
    expect(capsule.soundsOn).toBe(true);
    capsule.setSounds(false);
    expect(capsule.soundsOn).toBe(false);
    capsule.setSounds(true);
    expect(capsule.soundsOn).toBe(true);
  });
});
