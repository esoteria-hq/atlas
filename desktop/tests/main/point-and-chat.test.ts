// Point and Chat: screen picker geometry/cursor/signals, Option B voice-first flow (Option+Space ->
// Point -> pick -> docked thumbnail auto-listening -> tap Option+Space -> working/answer with
// pointed chip), repick/Esc/silence/mic-failure fallbacks, privacy refusal, and capsule policy.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CLICK_BOX_HEIGHT,
  CLICK_BOX_WIDTH,
  parsePickerTitle,
  PICKER_PAGE,
  type PickedRegion,
  type PointPickerPort,
  resolvePickedRect,
} from "../../src/main/compose/point-picker";
import { KeyGesture } from "../../src/main/hotkeys";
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

  it("uses a custom Atlas precision reticle cursor with crosshair fallback on the picker overlay", () => {
    expect(PICKER_PAGE).toContain('cursor: url("data:image/svg+xml,');
    expect(PICKER_PAGE).toContain(", crosshair;");
  });
});

describe("Point and Chat through ComposeController", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const EXPECTED_POINTED = {
    label: SAMPLE_PICK.label,
    sizeLabel: "420 × 260",
    thumbnail: SAMPLE_PICK.thumbnail,
    width: 420,
    height: 260,
  };

  it("docks the picked region in the capsule and auto-listens hands-free until the user finishes", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    const submit = vi.spyOn(compose.engine, "submit");
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: true });
    await settle();
    expect(compose.capsule.view).toMatchObject({ kind: "listening", canPoint: true });

    const capturesBefore = compose.helper.captures;
    await compose.controller.pointStartPressed();
    await settle();

    expect(picker.picks()).toBe(1);
    expect(compose.rings).toEqual([SAMPLE_PICK.bounds]);
    expect(compose.helper.captures).toBe(capturesBefore);
    expect(compose.controller.state).toBe("listening");
    expect(compose.capsule.view).toMatchObject({
      kind: "listening",
      pointed: EXPECTED_POINTED,
    });
    expect(compose.capsule.view).not.toHaveProperty("canPoint");
    // No typing box flashed while transitioning from pick to auto-listening.
    expect(compose.capsule.views.some((v) => v.kind === "point-ask")).toBe(false);

    compose.voice.final = async () => "Summarize this invoice row";
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.capsule.views).toContainEqual(
      expect.objectContaining({
        kind: "working",
        pointed: EXPECTED_POINTED,
      }),
    );
    expect(compose.engine.presses).toHaveLength(1);
    expect(submit.mock.calls[0]?.at(2)).toBe(false);
    expect(submit.mock.calls[0]?.at(3)).toBeUndefined();
    expect(compose.engine.presses[0]?.instruction).toBe("Summarize this invoice row");
    expect(compose.engine.presses[0]?.screen.image).toEqual(SAMPLE_PICK.image);
    expect(compose.engine.presses[0]?.screen.app).toBe("Google Chrome");

    compose.engine.answer("Invoice #4021 is for $4,800 due Friday.");
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Invoice #4021 is for $4,800 due Friday.",
      seen: { mark: "eye", words: "Google Chrome" },
      pointed: EXPECTED_POINTED,
    });
  });

  it("cancels cleanly to idle on Escape during auto-listening without opening the typing box", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    await settle();
    expect(compose.controller.state).toBe("listening");

    compose.escape.press();
    await settle();

    expect(compose.controller.state).toBe("idle");
    expect(compose.capsule.view).toMatchObject({ kind: "hidden" });
    expect(compose.capsule.views.some((v) => v.kind === "point-ask")).toBe(false);
  });

  it("re-picks cleanly when the docked thumbnail is clicked during auto-listening", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    await settle();
    expect(compose.controller.state).toBe("listening");

    const nextPick: PickedRegion = {
      ...SAMPLE_PICK,
      bounds: { x: 40, y: 80, width: 300, height: 120 },
      label: "Stripe · 300 × 120",
      app: "Stripe",
    };
    picker.setNext(nextPick);

    await compose.controller.pointStartPressed();
    await settle();

    expect(picker.picks()).toBe(2);
    expect(compose.controller.state).toBe("listening");
    expect(compose.capsule.views.some((v) => v.kind === "point-ask")).toBe(false);
    expect(compose.capsule.view).toMatchObject({
      kind: "listening",
      pointed: {
        label: "Stripe · 300 × 120",
        sizeLabel: "300 × 120",
        width: 300,
        height: 120,
      },
    });
  });

  it("falls back to point-ask without losing the crop when 0 words are caught, and supports typing or speaking again", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    await settle();
    expect(compose.controller.state).toBe("listening");

    compose.voice.final = async () => "";
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(compose.controller.state).toBe("point-ask");
    expect(compose.capsule.view).toMatchObject({
      kind: "point-ask",
      label: SAMPLE_PICK.label,
      thumbnail: SAMPLE_PICK.thumbnail,
      width: 420,
      height: 260,
    });

    // User can speak again with Option+Space over the fallback sheet and keep the cropped image.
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

  it("falls back to point-ask with a note when the microphone fails during auto-listening", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    await settle();
    expect(compose.controller.state).toBe("listening");

    compose.controller.micEvent({ takeId: "press-1", kind: "failed", reason: "NotAllowedError" });
    await settle();

    expect(compose.controller.state).toBe("point-ask");
    expect(compose.capsule.view).toMatchObject({
      kind: "point-ask",
      label: SAMPLE_PICK.label,
      thumbnail: SAMPLE_PICK.thumbnail,
      line: "Atlas needs the microphone.",
    });

    compose.controller.pointSubmitted("Explain this status note");
    await settle();
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.instruction).toBe("Explain this status note");
    expect(compose.engine.presses[0]?.screen.image).toEqual(SAMPLE_PICK.image);
    expect(compose.capsule.views).toContainEqual(
      expect.objectContaining({ kind: "working", pointed: EXPECTED_POINTED }),
    );
  });

  it("falls back to Selected area when frontmost app is blank so the engine keeps the picture", async () => {
    const picker = fakePicker({ ...SAMPLE_PICK, app: "   " });
    const compose = composeHarness({ pointPicker: picker.port });

    await compose.controller.pointStartPressed();
    await settle();
    compose.voice.final = async () => "What does this show?";
    compose.controller.handle({ kind: "finish" });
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

  it("latches KeyGesture after picking so tapping Option+Space finishes and submits the pointed crop", async () => {
    const picker = fakePicker(SAMPLE_PICK);
    const holder: { gesture?: KeyGesture } = {};
    const compose = composeHarness({
      pointPicker: picker.port,
      startLatched: () => holder.gesture?.startFromMenu(),
    });
    const gesture = new KeyGesture("compose", (action) => compose.controller.handle(action));
    holder.gesture = gesture;

    await compose.controller.pointStartPressed();
    await settle();
    expect(compose.controller.state).toBe("listening");
    expect(compose.capsule.view).toMatchObject({ kind: "listening", pointed: EXPECTED_POINTED });

    compose.voice.final = async () => "What is the balance due?";
    gesture.handle({ event: "compose.down" });
    gesture.handle({ event: "compose.up", clean: true });
    await settle();

    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.instruction).toBe("What is the balance due?");
    expect(compose.engine.presses[0]?.screen.image).toEqual(SAMPLE_PICK.image);
  });
});

describe("CapsuleWindow point-ask focus and mouse policy", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("makes listening with canPoint or pointed pressable and keeps focusability off during pointed listening", async () => {
    const { CapsuleWindow, capsuleMouseMode } = await import("../../src/main/capsule");
    const pointed = {
      label: SAMPLE_PICK.label,
      sizeLabel: "420 × 260",
      thumbnail: SAMPLE_PICK.thumbnail,
      width: 420,
      height: 260,
    };
    expect(capsuleMouseMode({ kind: "listening", canPoint: true }, true, "linux")).toBe("accept");
    expect(capsuleMouseMode({ kind: "listening", canPoint: true }, true, "darwin")).toBe("forward");
    expect(capsuleMouseMode({ kind: "listening", pointed }, true, "linux")).toBe("accept");
    expect(capsuleMouseMode({ kind: "listening", pointed }, true, "darwin")).toBe("forward");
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

    capsule.show({ kind: "listening", pointed });
    expect(window.focusable).toBe(false);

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

describe("Type instead of speaking to Atlas", () => {
  it("describes a typed question over Atlas without implying a failed capture", async () => {
    const c = composeHarness({ pointPicker: fakePicker().port });
    c.atlasInFront(true);
    const id = await begin(c);
    c.controller.typePressed(id);
    c.controller.pointSubmitted("Which draft?", id);
    await settle();
    expect(c.helper.captures).toBe(0);
    expect(c.engine.presses[0]?.screen).toMatchObject({ app: null, image: null, selection: null });
    c.engine.answer("Your last draft.");
    expect(c.capsule.view).toMatchObject({
      kind: "answer",
      insertable: false,
      seen: { words: "No screenshot" },
    });
  });
  it("never sends a prompt after the sign-in changes during a slow context read", async () => {
    let owner = "one";
    const c = composeHarness({ pointPicker: fakePicker().port, typingOwner: () => owner });
    let release!: () => void;
    const pending = new Promise<void>((done) => {
      release = done;
    });
    c.helper.captureScreen = async () => {
      await pending;
      return c.helper.capture;
    };
    const id = await begin(c);
    c.controller.typePressed(id);
    c.controller.pointSubmitted("What does this say?", id);
    owner = "two";
    release();
    await settle();
    expect(c.engine.presses).toHaveLength(0);
    expect(c.controller.state).toBe("idle");
  });
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  async function begin(compose: ReturnType<typeof composeHarness>) {
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: true });
    await settle();
    const view = compose.capsule.view;
    if (view?.kind !== "listening" || !view.typeId) throw new Error("Missing Type action");
    return view.typeId;
  }

  it("drops speech and types only into the current Ask prompt with no new look or insertion", async () => {
    const c = composeHarness({ pointPicker: fakePicker().port });
    const id = await begin(c);
    c.voice.handlers?.onPartial("partial speech");
    c.controller.typePressed(id);
    expect(c.voice.cancelled).toBe(true);
    c.voice.handlers?.onPartial("late words");
    expect(c.capsule.view).toMatchObject({ kind: "point-ask", typeId: id });
    expect(c.capsule.view).not.toHaveProperty("thumbnail");
    expect(c.capsule.mic).toContain("drop press-1");
    c.controller.handle({ kind: "finish" });
    c.controller.pointSubmitted("stale");
    c.controller.pointSubmitted("   ", id);
    expect(c.engine.presses).toEqual([]);
    c.controller.pointSubmitted("  Explain this page ", id);
    c.controller.pointSubmitted("duplicate", id);
    await settle();
    expect(c.engine.presses).toHaveLength(1);
    expect(c.engine.presses[0]).toMatchObject({
      instruction: "Explain this page",
      screen: { app: "Google Chrome", image: null, title: c.helper.capture.page?.title },
    });
    expect(c.helper.captures).toBe(1);
    c.engine.answer("This is a draft.");
    expect(JSON.stringify(c.capsule.view)).toMatch(/No screenshot/);
    expect(c.capsule.view).toMatchObject({ kind: "answer", insertable: false });
    expect(c.helper.inserted).toEqual([]);
  });

  it("holds a draft when offline and refuses to send it under another sign-in", async () => {
    let owner = "first";
    const c = composeHarness({ pointPicker: fakePicker().port, typingOwner: () => owner });
    const id = await begin(c);
    c.controller.typePressed(id);
    c.refuse("Offline");
    c.controller.pointSubmitted("keep the draft", id);
    expect(c.capsule.view).toMatchObject({ kind: "point-ask", typeId: id, line: "Offline" });
    c.refuse(null);
    owner = "second";
    c.controller.pointSubmitted("do not send", id);
    await settle();
    expect(c.engine.presses).toEqual([]);
    expect(c.controller.state).toBe("idle");
  });

  it("does not expose Type on other platforms", async () => {
    const c = composeHarness({ pointPicker: fakePicker().port, platform: "win32" });
    c.controller.handle({ kind: "prepare" });
    c.controller.handle({ kind: "begin", latched: true });
    await settle();
    expect(c.capsule.view).toMatchObject({ kind: "listening", canPoint: true });
    expect(c.capsule.view).not.toHaveProperty("typeId");
    c.controller.cancel();
  });

  it("ignores a cancelled request and a click after the microphone has started finishing", async () => {
    const c = composeHarness({ pointPicker: fakePicker().port });
    const old = await begin(c);
    c.controller.typePressed(old);
    c.controller.typeCancelled(old);
    const id = await begin(c);
    c.controller.typePressed(old);
    expect(c.controller.state).toBe("listening");
    c.controller.typePressed(id);
    c.controller.typeCancelled(old);
    c.controller.pointSubmitted("old words", old);
    expect(c.controller.state).toBe("point-ask");
    c.controller.cancel();
    c.controller.pointSubmitted("late", id);
    expect(c.engine.presses).toEqual([]);
    const next = await begin(c);
    c.controller.handle({ kind: "finish" });
    c.controller.typePressed(next);
    expect(c.controller.state).not.toBe("point-ask");
    c.controller.cancel();
  });
});
