// The capsule window (main/capsule.ts) over a fake Electron.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EXTERNAL, made, screens, WORK_AREA } from "./fake-capsule-electron";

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

describe("the capsule during computer use", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
  });

  it("anchors Compose near the pointer without putting the answer under it", async () => {
    const { capsule, window } = await openWindow();
    capsule.pressOpen("compose");
    capsule.show({ kind: "listening", bead: true });
    const bead = window.bounds;
    expect(Math.abs(bead.x + bead.width / 2 - 700)).toBeLessThan(68);
    expect(Math.abs(bead.y + bead.height - 56 - 400)).toBeLessThan(64);
    capsule.show({ kind: "answer", text: "Thursday works.", insertable: false, line: null });
    capsule.fitHeight(300);
    expect(window.bounds.y + 300 - 38).toBeLessThan(400);
    expect(window.bounds.x).toBe(bead.x);
    expect(window.bounds.y + 300).toBe(bead.y + bead.height);
    expect(window.focusable).toBe(false);
    capsule.pressOver();
    capsule.show({ kind: "hidden" });
    capsule.pressOpen();
    capsule.show({ kind: "listening" });
    capsule.fitHeight(114);
    expect(window.bounds.y + 114).toBe(foot);
  });

  it("docks the in-Atlas reply after listening so the chat stays readable", async () => {
    const { capsule, window } = await openWindow();
    capsule.pressOpen("compose");
    capsule.show({ kind: "listening", bead: true });
    expect(window.bounds.y + 114).toBeLessThan(foot);
    capsule.dockReply();
    capsule.show({ kind: "answer", text: "Thursday.", insertable: false, line: null });
    capsule.fitHeight(230);
    expect(window.bounds.y + 230).toBe(foot);
  });

  it("keeps Compose on the active app's display if the pointer is elsewhere", async () => {
    screens.areas = [WORK_AREA, EXTERNAL];
    try {
      const { capsule, window } = await openWindow();
      capsule.pressOpen("compose");
      capsule.show({ kind: "listening", bead: true });
      capsule.frontWindow(EXTERNAL);
      expect(window.bounds.x).toBe(EXTERNAL.x + (EXTERNAL.width - 600) / 2);
      expect(window.bounds.y + 114).toBe(EXTERNAL.y + EXTERNAL.height);
    } finally {
      screens.areas = [];
    }
  });

  it("keeps Stop in front of progress and restores the answer as control ends", async () => {
    const { capsule } = await openWindow();
    capsule.show({ kind: "working", going: true, line: null });
    capsule.control({ kind: "screen-control", suspended: false, shortcut: "Cmd+Shift+Esc" });
    expect(capsule.inspect().view).toBe("screen-control");
    capsule.show({ kind: "answer", text: "Done.", insertable: false, line: null });
    expect(capsule.inspect().view).toBe("screen-control");
    capsule.rest(null);
    expect(capsule.inspect().view).toBe("screen-control");
    capsule.control(null);
    expect(capsule.inspect().view).toBe("answer");
  });

  it("shows a writing card once control ends, long after its press", async () => {
    const { capsule } = await openWindow();
    capsule.control({ kind: "screen-control", suspended: false, shortcut: "Cmd+Shift+Esc" });
    const card = {
      kind: "writing",
      id: "1",
      app: "Notes",
      stage: "held",
      text: "My words",
    } as const;
    capsule.show(card);
    capsule.pressOver();
    vi.advanceTimersByTime(30_000);
    capsule.control(null);
    expect(capsule.inspect().view).toBe("writing");
    capsule.show({ kind: "hidden" });
    capsule.control({ kind: "screen-control", suspended: false, shortcut: "Cmd+Shift+Esc" });
    capsule.show(card);
    // Its minute ran out behind the Stop button.
    capsule.show({ kind: "hidden" });
    capsule.control(null);
    expect(capsule.inspect().view).toBe("hidden");
  });

  it("gives back a writing card that control or a meeting's notice covered", async () => {
    const { capsule } = await openWindow();
    const card = { kind: "writing", id: "1", app: "Notes", stage: "held", text: "Mine" } as const;
    const control = { kind: "screen-control", suspended: false, shortcut: "x" } as const;
    capsule.show(card);
    capsule.pressOver();
    capsule.control(control);
    expect(capsule.inspect().view).toBe("screen-control");
    capsule.show({ kind: "notice", text: "Recording saved." }, "meeting");
    capsule.show({ kind: "hidden" }, "meeting");
    capsule.control(null);
    expect(capsule.inspect().view).toBe("writing");
  });

  it("tells VoiceOver what a writing card says", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const said: string[] = [];
    const capsule = new CapsuleWindow({ announce: (words) => void said.push(words) });
    capsule.open();
    capsule.rendererReady();
    capsule.pressOpen();
    const card = { kind: "writing", id: "1", app: "Notes", text: "Mine" } as const;
    capsule.show({ ...card, stage: "working", notice: "Inserting…" });
    capsule.show({ ...card, stage: "review", replace: true });
    capsule.show({ ...card, stage: "undo", text: "" });
    expect(said).toEqual([
      "Replace selection in Notes? Press Tab to replace.",
      "Inserted in Notes",
    ]);
  });

  it("says when it is free only once no press, card or control needs it", async () => {
    const { capsule } = await openWindow();
    let free = 0;
    const settled = async () => {
      await Promise.resolve();
      const was = free;
      free = 0;
      return was;
    };
    capsule.onFree = () => {
      free += 1;
    };
    capsule.show({ kind: "listening" });
    capsule.show({ kind: "hidden" });
    expect(await settled()).toBe(0);
    capsule.pressOver();
    expect(await settled()).toBe(1);
    capsule.pressOpen();
    capsule.show({ kind: "answer", text: "Yes.", insertable: false, line: null });
    capsule.pressOver();
    expect(await settled()).toBe(0);
    capsule.control({ kind: "screen-control", suspended: false, shortcut: "x" });
    expect(await settled()).toBe(0);
    capsule.control(null);
    expect(await settled()).toBeGreaterThan(0);
    // Long after its press, the user's own words may still come back.
    vi.advanceTimersByTime(60_000);
    const card = { kind: "writing", id: "1", app: "Notes", stage: "held", text: "Mine" } as const;
    capsule.show(card);
    expect(capsule.inspect().view).toBe("hidden");
    capsule.show(card, "meeting");
    expect(capsule.inspect().view).toBe("writing");
  });
});
