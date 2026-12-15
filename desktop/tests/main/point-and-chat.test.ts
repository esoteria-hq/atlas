// Point and Chat: screen picker geometry/signals, Compose controller flow (Option+Space -> Point ->
// pick -> type or speak -> answer above capsule), privacy refusal, and capsule focusability.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CLICK_BOX_HEIGHT,
  CLICK_BOX_WIDTH,
  parsePickerTitle,
  type PickedRegion,
  type PointPickerPort,
  resolvePickedRect,
} from "../../src/main/compose/point-picker";
import { composeHarness } from "./compose-harness";
import { made } from "./fake-capsule-electron";

vi.mock("electron", async () => (await import("./fake-capsule-electron")).electron);

const settle = () => vi.advanceTimersByTimeAsync(0);

const SAMPLE_PICK: PickedRegion = {
  image: {
    data: "/9j/picked-crop",
    media_type: "image/jpeg",
  },
  thumbnail: "data:image/jpeg;base64,/9j/thumb",
  bounds: { x: 180, y: 220, width: 420, height: 260 },
  label: "Google Chrome · 420 × 260",
  app: "Google Chrome",
};

function fakePicker(initial: PickedRegion | null = SAMPLE_PICK) {
  let next: PickedRegion | null = initial;
  let picks = 0;
  let cancels = 0;
  let pending: ((value: PickedRegion | null) => void) | null = null;
  const port: PointPickerPort = {
    pick: () => {
      picks += 1;
      if (pending)
        return new Promise<PickedRegion | null>((resolve) => {
          pending = resolve;
        });
      return Promise.resolve(next);
    },
    cancel: () => {
      cancels += 1;
      pending?.(null);
      pending = null;
    },
  };
  return {
    port,
    picks: () => picks,
    cancels: () => cancels,
    setNext: (value: PickedRegion | null) => {
      next = value;
    },
    hold: () => {
      port.pick = () => {
        picks += 1;
        return new Promise<PickedRegion | null>((resolve) => {
          pending = resolve;
        });
      };
    },
    resolve: (value: PickedRegion | null) => {
      pending?.(value);
      pending = null;
    },
  };
}

describe("point-picker geometry and title signals", () => {
  it("turns a click into a centered focus box clamped inside the display", () => {
    expect(
      resolvePickedRect({ x: 700, y: 400, width: 0, height: 0 }, { width: 1440, height: 900 }),
    ).toEqual({
      x: 700 - CLICK_BOX_WIDTH / 2,
      y: 400 - CLICK_BOX_HEIGHT / 2,
      width: CLICK_BOX_WIDTH,
      height: CLICK_BOX_HEIGHT,
    });
    expect(
      resolvePickedRect({ x: 20, y: 10, width: 0, height: 0 }, { width: 1440, height: 900 }),
    ).toEqual({
      x: 0,
      y: 0,
      width: CLICK_BOX_WIDTH,
      height: CLICK_BOX_HEIGHT,
    });
  });

  it("preserves a dragged selection rectangle and clamps it to the display", () => {
    expect(
      resolvePickedRect({ x: 100, y: 150, width: 320, height: 180 }, { width: 1440, height: 900 }),
    ).toEqual({ x: 100, y: 150, width: 320, height: 180 });
  });

  it("parses picker signals cleanly and ignores ordinary window titles", () => {
    expect(parsePickerTitle("__ATLAS_CANCEL__")).toEqual({ kind: "cancel" });
    expect(parsePickerTitle('__ATLAS_PICK__:{"x":10,"y":20,"width":300,"height":150}')).toEqual({
      kind: "pick",
      rect: { x: 10, y: 20, width: 300, height: 150 },
    });
    expect(parsePickerTitle("Atlas")).toBeNull();
    expect(parsePickerTitle("__ATLAS_PICK__:not-json")).toBeNull();
    expect(parsePickerTitle('__ATLAS_PICK__:{"x":1,"y":2,"width":-5,"height":10}')).toBeNull();
  });
});

describe("Point and Chat through ComposeController", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows Point on the Option+Space capsule, picks a region, and submits a typed ask", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: true });
    await settle();

    expect(compose.capsule.view).toMatchObject({ kind: "listening", canPoint: true });

    await compose.controller.pointStartPressed();
    expect(picker.picks()).toBe(1);
    expect(compose.rings).toEqual([SAMPLE_PICK.bounds]);
    expect(compose.controller.state).toBe("point-ask");
    expect(compose.capsule.view).toEqual({
      kind: "point-ask",
      label: SAMPLE_PICK.label,
      thumbnail: SAMPLE_PICK.thumbnail,
      width: 420,
      height: 260,
    });

    compose.controller.pointSubmitted("Summarize this invoice row");
    await settle();

    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.instruction).toBe("Summarize this invoice row");
    expect(compose.engine.presses[0]?.screen.image).toEqual(SAMPLE_PICK.image);
    expect(compose.engine.presses[0]?.screen.app).toBe("Google Chrome");

    compose.engine.answer("Invoice #4021 is for $4,800 due Friday.");
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Invoice #4021 is for $4,800 due Friday.",
      seen: { mark: "eye", words: "Google Chrome" },
    });
  });

  it("keeps the picked screenshot when the user speaks with Option+Space over point-ask", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    expect(compose.controller.state).toBe("point-ask");
    const capturesBefore = compose.helper.captures;

    compose.voice.final = async () => "What is the due date here?";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.helper.captures).toBe(capturesBefore);
    expect(compose.engine.presses[0]?.instruction).toBe("What is the due date here?");
    expect(compose.engine.presses[0]?.screen.image).toEqual(SAMPLE_PICK.image);
  });

  it("falls back to Selected area when frontmost app is blank so the engine keeps the picture", async () => {
    const picker = fakePicker({ ...SAMPLE_PICK, app: "   " });
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    compose.controller.pointSubmitted("What does this show?");
    await settle();

    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.screen.app).toBe("Selected area");
    expect(compose.engine.presses[0]?.screen.image).toEqual(SAMPLE_PICK.image);
  });

  it("returns cleanly to idle when picking is cancelled and blocks never-look apps", async () => {
    const picker = fakePicker(null);
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    expect(compose.controller.state).toBe("idle");
    expect(compose.capsule.view).toMatchObject({ kind: "hidden" });

    picker.setNext({ ...SAMPLE_PICK, app: "1Password", label: "1Password · 420 × 260" });
    await compose.controller.pointStartPressed();
    expect(compose.controller.state).toBe("idle");
    expect(compose.capsule.view).toMatchObject({
      kind: "notice",
      text: expect.stringContaining("never looks at 1Password"),
    });
    expect(compose.engine.presses).toHaveLength(0);
  });

  it("cancels an in-progress pick when Escape is pressed", async () => {
    const picker = fakePicker();
    picker.hold();
    const compose = composeHarness({ pointPicker: picker.port });

    const pending = compose.controller.pointStartPressed();
    expect(compose.controller.state).toBe("picking");

    compose.escape.press();
    await pending;
    expect(picker.cancels()).toBe(1);
    expect(compose.controller.state).toBe("idle");
  });
});

describe("CapsuleWindow point-ask focus and mouse policy", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("makes listening with canPoint pressable and toggles focusability only for point-ask", async () => {
    const { CapsuleWindow, capsuleMouseMode } = await import("../../src/main/capsule");
    expect(capsuleMouseMode({ kind: "listening", canPoint: true }, true, "linux")).toBe("accept");
    expect(capsuleMouseMode({ kind: "listening", canPoint: true }, true, "darwin")).toBe("forward");
    expect(capsuleMouseMode({ kind: "listening", bead: true, canPoint: true }, true, "linux")).toBe(
      "ignore",
    );
    expect(
      capsuleMouseMode(
        {
          kind: "point-ask",
          label: "Chrome",
          thumbnail: "data:image/jpeg;base64,x",
          width: 10,
          height: 10,
        },
        true,
        "linux",
      ),
    ).toBe("accept");

    const capsule = new CapsuleWindow({ platform: "darwin" });
    capsule.open();
    capsule.rendererReady();
    capsule.pressOpen();
    const window = made.at(-1);
    if (!window) throw new Error("no window");

    capsule.show({
      kind: "point-ask",
      label: SAMPLE_PICK.label,
      thumbnail: SAMPLE_PICK.thumbnail,
      width: 420,
      height: 260,
    });
    capsule.fitHeight(240);
    vi.advanceTimersByTime(50);

    expect(window.focusable).toBe(true);
    expect(window.focused).toBe(true);

    capsule.show({ kind: "answer", text: "Done.", insertable: false, line: null });
    expect(window.focusable).toBe(false);
  });
});
