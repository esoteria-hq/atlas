// The keys the rep chooses on a Mac, applied: refused chords change nothing, a chord another app
// holds keeps the current keys, and a good one is held, saved, armed in the helper and told to
// every window (old Atlas door-keys.ts, ADR-1074, ADR-1349, ADR-2153).
import { describe, expect, it, vi } from "vitest";
import { KeyShortcut } from "../../src/main/key-shortcut";
import { KeyGesture } from "../../src/main/hotkeys";
import { KeyChoicesRunner } from "../../src/main/key-choices";
import {
  type Chord,
  DEFAULT_KEYS,
  type KeyChoices,
  type KeyName,
  defaultKeys,
} from "../../src/shared/keys";

class FakeShortcuts {
  readonly registered = new Set<string>();
  readonly taken = new Set<string>();
  register = (accelerator: string): boolean => {
    if (this.taken.has(accelerator)) return false;
    this.registered.add(accelerator);
    return true;
  };
  unregister = (accelerator: string): void => {
    this.registered.delete(accelerator);
  };
}

const optionShiftD: Chord = { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] };
const optionCommandK: Chord = { code: "KeyK", keycode: 40, modifiers: ["option", "command"] };

function runner(saved: KeyChoices = DEFAULT_KEYS, platform = "darwin", { held = false } = {}) {
  const shortcuts = new FakeShortcuts();
  const shortcut = (key: "compose" | "dictate", accelerator: string) =>
    new KeyShortcut({
      key,
      shortcuts,
      accelerator,
      tapArmed: () => true,
      now: () => 0,
      onKeyEvent: () => undefined,
    });
  let kept = saved;
  let armOk = true;
  let writable = true;
  let retireOnSave = false;
  let ready = true;
  const armed: KeyChoices[] = [];
  const told: KeyChoices[] = [];
  const capturing: boolean[] = [];
  const takenSaid: KeyName[][] = [];
  const actions: { key: string; kind: string }[] = [];
  const gestures = {
    compose: new KeyGesture("compose", (action) =>
      actions.push({ key: "compose", kind: action.kind }),
    ),
    dictate: new KeyGesture("dictate", (action) =>
      actions.push({ key: "dictate", kind: action.kind }),
    ),
  };
  const keys = new KeyChoicesRunner({
    platform,
    read: () => (held ? null : kept),
    write: (choices) => {
      if (!writable) {
        if (retireOnSave) ready = false;
        throw new Error("disk full");
      }
      kept = choices;
    },
    compose: { shortcut: shortcut("compose", "Alt+Space"), gesture: gestures.compose },
    dictate: { shortcut: shortcut("dictate", "Alt+Space"), gesture: gestures.dictate },
    arm: async (choices) => {
      armed.push(choices);
      return armOk ? { ok: true } : { ok: false, error: "tap_refused" };
    },
    tapArmed: () => ready,
    changed: (choices) => told.push(choices),
    capturing: (on) => capturing.push(on),
    taken: (keys) => takenSaid.push(keys),
  });
  return {
    keys,
    shortcuts,
    armed,
    told,
    gestures,
    actions,
    capturing,
    takenSaid,
    saved: () => kept,
    failArm: () => {
      armOk = false;
    },
    failSave: (retire = false) => {
      writable = false;
      retireOnSave = retire;
    },
    loseHelper: () => {
      ready = false;
    },
    letGo: () => {
      held = false;
    },
  };
}

describe("the keys the rep chooses", () => {
  it("are held from other apps once onboarding finished, with each key's press mode", () => {
    const { keys, shortcuts, gestures } = runner({
      ...DEFAULT_KEYS,
      dictate: optionShiftD,
      dictateMode: "tap",
    });
    expect(gestures.dictate.mode).toBe("tap");
    expect(shortcuts.registered.size).toBe(0);
    expect(keys.hold()).toEqual([]);
    expect([...shortcuts.registered]).toEqual(["Alt+Space", "Alt+Shift+D"]);
  });

  it("a good chord is held, saved, armed in the helper and told to every window", async () => {
    const { keys, shortcuts, armed, told, saved, gestures } = runner();
    keys.hold();
    const next = {
      ...DEFAULT_KEYS,
      dictate: optionShiftD,
      compose: optionCommandK,
      composeMode: "tap" as const,
    };
    await expect(keys.choose(next)).resolves.toBeNull();
    expect([...shortcuts.registered].sort()).toEqual(["Alt+Command+K", "Alt+Shift+D"]);
    expect(saved()).toEqual(next);
    expect(armed).toEqual([next]);
    expect(told).toEqual([next]);
    expect(gestures.compose.mode).toBe("tap");

    await expect(keys.choose({ ...next, dictate: "fn" })).resolves.toBeNull();
    expect([...shortcuts.registered]).toEqual(["Alt+Command+K"]);
  });

  it("a refused chord, or one another app holds, keeps the current keys and says why", async () => {
    const { keys, shortcuts, saved, armed } = runner();
    keys.hold();
    const spotlight: Chord = { code: "Space", keycode: 49, modifiers: ["command"] };
    await expect(keys.choose({ ...DEFAULT_KEYS, compose: spotlight })).resolves.toBe(
      "macOS keeps that combo for itself.",
    );
    shortcuts.taken.add("Alt+Shift+D");
    await expect(
      keys.choose({ ...DEFAULT_KEYS, compose: optionCommandK, dictate: optionShiftD }),
    ).resolves.toBe("Another app holds ⌥⇧D. Kept the current keys.");
    expect([...shortcuts.registered]).toEqual(["Alt+Space"]);
    expect(saved()).toEqual(DEFAULT_KEYS);
    expect(armed).toEqual([]);
  });

  it("while the rep presses a new chord, the keys start nothing and other apps get them back", () => {
    const { keys, shortcuts, capturing } = runner();
    keys.hold();
    keys.capture(true);
    expect(keys.capturing).toBe(true);
    expect(shortcuts.registered.size).toBe(0);
    keys.capture(false);
    expect([...shortcuts.registered]).toEqual(["Alt+Space"]);
    // Dictate's backup is told, so it lets go of its chord meanwhile too.
    expect(capturing).toEqual([true, false]);
  });

  it("a chord pressed in Settings is checked against other apps, the picker listening on if taken", async () => {
    const { keys, shortcuts, saved } = runner();
    keys.hold();
    keys.capture(true);
    shortcuts.taken.add("Alt+Shift+D");
    await expect(keys.choose({ ...DEFAULT_KEYS, dictate: optionShiftD })).resolves.toBe(
      "Another app holds ⌥⇧D. Kept the current keys.",
    );
    expect(keys.capturing).toBe(true);
    expect(saved()).toEqual(DEFAULT_KEYS);
    shortcuts.taken.clear();
    await expect(keys.choose({ ...DEFAULT_KEYS, dictate: optionShiftD })).resolves.toBeNull();
    expect(keys.capturing).toBe(false);
    expect([...shortcuts.registered].sort()).toEqual(["Alt+Shift+D", "Alt+Space"]);
  });

  it("a key another app held stops being said once the user chooses one that is free", async () => {
    const { keys, shortcuts, takenSaid } = runner(defaultKeys("linux"), "linux");
    shortcuts.taken.add("Alt+Space");
    expect(keys.hold()).toEqual(["compose"]);
    expect(takenSaid.at(-1)).toEqual(["compose"]);
    keys.capture(true);
    await expect(
      keys.choose({ ...defaultKeys("linux"), compose: optionShiftD }),
    ).resolves.toBeNull();
    expect(takenSaid.at(-1)).toEqual([]);
  });

  it("on Linux and Windows a chord another app holds is named as their keyboards print it", async () => {
    for (const platform of ["linux", "win32"]) {
      const { keys, shortcuts } = runner(defaultKeys(platform), platform);
      keys.hold();
      shortcuts.taken.add("Alt+Shift+D");
      await expect(keys.choose({ ...defaultKeys(platform), dictate: optionShiftD })).resolves.toBe(
        "Another app holds Alt+Shift+D. Kept the current keys.",
      );
    }
  });

  it("Dictate can be changed while another app still holds Talk to Atlas's key", async () => {
    const { keys, shortcuts, takenSaid, saved } = runner(defaultKeys("linux"), "linux");
    shortcuts.taken.add("Alt+Space");
    keys.hold();
    const next = { ...defaultKeys("linux"), dictate: optionShiftD };
    await expect(keys.choose(next)).resolves.toBeNull();
    expect(saved()).toEqual(next);
    expect([...shortcuts.registered]).toEqual(["Alt+Shift+D"]);
    expect(takenSaid.at(-1)).toEqual(["compose"]);
  });

  it("can be changed on Windows", async () => {
    const { keys } = runner(DEFAULT_KEYS, "win32");
    await expect(keys.choose({ ...DEFAULT_KEYS, dictate: optionShiftD })).resolves.toBeNull();
    expect(keys.choices.dictate).toEqual(optionShiftD);
  });
});

it("restores the old system shortcut when the helper refuses a new one", async () => {
  const { keys, shortcuts, failArm, saved } = runner();
  keys.hold();
  failArm();
  expect(await keys.choose({ ...DEFAULT_KEYS, compose: optionCommandK })).toContain(
    "Couldn't apply",
  );
  expect([...shortcuts.registered]).toEqual(["Alt+Space"]);
  expect(saved()).toEqual(DEFAULT_KEYS);
});

it("restores both native and system bindings when saving fails", async () => {
  const { keys, shortcuts, failSave, saved, armed } = runner();
  keys.hold();
  failSave();
  expect(
    await keys.choose({
      ...DEFAULT_KEYS,
      compose: { kind: "modifiers", modifiers: ["option", "shift"] },
    }),
  ).toContain("Couldn't save");
  expect([...shortcuts.registered]).toEqual(["Alt+Space"]);
  expect(armed.at(-1)).toEqual(DEFAULT_KEYS);
  expect(saved()).toEqual(DEFAULT_KEYS);
});

it("refuses native-only shortcuts while the helper is unavailable", async () => {
  const { keys, loseHelper, saved } = runner();
  loseHelper();
  expect(
    await keys.choose({ ...DEFAULT_KEYS, compose: { kind: "mouse", button: 2, modifiers: [] } }),
  ).toContain("keyboard helper");
  expect(saved()).toEqual(DEFAULT_KEYS);
});

// Live on Linux (run 2026-12-04-10-25-46-35): Alt+Shift alone, or a chord another app grabs
// (which reaches Atlas as its modifiers alone), was refused for a keyboard helper and its
// permissions, which Linux has none of.
it("on Linux asks for a key with the modifiers, never for a helper it has none of", async () => {
  const { keys, loseHelper, saved } = runner(DEFAULT_KEYS, "linux");
  loseHelper();
  for (const compose of [
    { kind: "modifiers" as const, modifiers: ["option" as const, "shift" as const] },
    { kind: "mouse" as const, button: 2 as const, modifiers: [] },
  ]) {
    expect(await keys.choose({ ...DEFAULT_KEYS, compose })).toBe(
      "Linux hears a shortcut only with a letter, number, F-key or Space in it. If you pressed" +
        " one, another app holds that shortcut: pick another.",
    );
  }
  expect(saved()).toEqual(DEFAULT_KEYS);
});

it("opening the picker cancels a prepared press before its hold timer can begin recording", () => {
  vi.useFakeTimers();
  try {
    const { keys, gestures, actions } = runner();
    gestures.compose.handle({ event: "compose.down" });
    keys.capture(true);
    vi.advanceTimersByTime(200);
    expect(actions).toEqual([
      { key: "compose", kind: "prepare" },
      { key: "compose", kind: "abandon" },
    ]);
    keys.capture(false);
    gestures.compose.handle({ event: "compose.down" });
    gestures.compose.handle({ event: "compose.up", clean: true });
    expect(actions.at(-1)).toEqual({ key: "compose", kind: "begin" });
  } finally {
    vi.useRealTimers();
  }
});

it("requests the old native keys even when the helper retires during a failed save", async () => {
  const { keys, failSave, armed } = runner();
  keys.hold();
  failSave(true);
  expect(
    await keys.choose({
      ...DEFAULT_KEYS,
      compose: { kind: "modifiers", modifiers: ["option", "shift"] },
    }),
  ).toContain("Couldn't save");
  expect(armed.at(-1)).toEqual(DEFAULT_KEYS);
});

// Live on the Windows dev VM 2026-12-05: Atlas relaunched while another program held
// desktop-state.json, read the default keys and kept them all launch. Settings showed Hold for
// Talk to Atlas though the user had chosen Tap, and a change to Dictate then saved Hold over it.
describe("keys the file couldn't give at launch", () => {
  const chosen: KeyChoices = { ...DEFAULT_KEYS, dictate: optionShiftD, composeMode: "tap" };

  it("are read again once the file can be read, before they are held, shown or pressed", () => {
    const { keys, shortcuts, gestures, told, letGo } = runner(chosen, "darwin", { held: true });
    expect(keys.choices).toEqual(DEFAULT_KEYS);
    letGo();
    expect(keys.hold()).toEqual([]);
    expect(keys.choices).toEqual(chosen);
    expect([...shortcuts.registered].sort()).toEqual(["Alt+Shift+D", "Alt+Space"]);
    expect(gestures.compose.mode).toBe("tap");
    expect(told).toEqual([chosen]);
  });

  it("a change made on the defaults they showed saves only what the user changed", async () => {
    const { keys, saved, letGo } = runner(chosen, "darwin", { held: true });
    keys.hold();
    const shown = keys.choices;
    letGo();
    await expect(keys.choose({ ...shown, dictateMode: "tap" })).resolves.toBeNull();
    expect(saved()).toEqual({ ...chosen, dictateMode: "tap" });
    expect(keys.choices).toEqual({ ...chosen, dictateMode: "tap" });
  });
});
