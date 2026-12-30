// The keys watched: a tap that can't arm says why, and Dictate moves to a backup chord meanwhile.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { KeyWatch } from "../../src/main/keys";
import type { HelperReply } from "../../src/main/helper/protocol";
import type { CapsuleView } from "../../src/preload/bridge";
import type { KeysHealth } from "../../src/shared/key-health";
import { DEFAULT_KEYS, type KeyChoices } from "../../src/shared/keys";

const optionShiftD = { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] } as const;

function watch(
  options: {
    replies?: HelperReply[];
    taken?: string[];
    compose?: string;
    globe?: number | null;
    composeAlso?: string;
    keys?: KeyChoices;
    platform?: string;
    refreshPermissions?: (error: string) => void;
  } = {},
) {
  const replies = [...(options.replies ?? [])];
  const held: string[] = [];
  const taken = new Set(options.taken ?? []);
  const shown: CapsuleView[] = [];
  const told: KeysHealth[] = [];
  const logged: string[] = [];
  const helper = {
    keysArmed: false,
    armKeys: vi.fn(async (): Promise<HelperReply> => {
      const reply = replies.shift() ?? { ok: false, error: "helper_exited" };
      if (reply.ok) helper.keysArmed = true;
      return reply;
    }),
  };
  let keys = options.keys ?? DEFAULT_KEYS;
  const keyWatch = new KeyWatch({
    helper,
    keys: () => keys,
    backup: {
      rebind: (accelerator) => {
        if (taken.has(accelerator)) return false;
        held.splice(0, held.length, accelerator);
        return true;
      },
      unregister: () => held.splice(0, held.length),
    },
    composeAccelerator: () => options.compose ?? "Alt+Space",
    globeKeyAlso: async () => (options.globe === undefined ? 0 : options.globe),
    composeAlso: async () => options.composeAlso ?? null,
    app: "Atlas",
    words: () => ({ dictate: "fn", compose: "⌥Space", platform: options.platform ?? "darwin" }),
    changed: (health) => told.push(health),
    log: (line) => logged.push(line),
    refreshPermissions: options.refreshPermissions,
  });
  const choose = (next: KeyChoices) => {
    keys = next;
  };
  return { keyWatch, helper, held, shown, told, logged, choose, taken };
}

describe("the keys watched", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("names a running app that also opens on Talk to Atlas's key (live-test-fixes 24)", async () => {
    const { keyWatch } = watch({ replies: [{ ok: true }], composeAlso: "ChatGPT" });
    await keyWatch.start();
    expect(keyWatch.now.composeAlso).toBe("ChatGPT");
    keyWatch.stop();
  });

  it("armed at once says nothing and holds no backup", async () => {
    const { keyWatch, held, shown, logged } = watch({ replies: [{ ok: true }] });
    await keyWatch.start();
    expect(keyWatch.now.trouble).toBeNull();
    expect(held).toEqual([]);
    expect(shown).toEqual([]);
    expect(logged).toEqual([]);
    keyWatch.stop();
  });

  it("a missing permission is named at once, logged, and Dictate moves to ⌥⇧Space", async () => {
    const { keyWatch, held, shown, told, logged } = watch({
      replies: [{ ok: false, error: "accessibility_denied" }],
    });
    await keyWatch.start();
    expect(keyWatch.now).toMatchObject({
      trouble: "accessibility_denied",
      backup: { code: "Space", modifiers: ["option", "shift"] },
    });
    expect(held).toEqual(["Alt+Shift+Space"]);
    expect(told.at(-1)?.trouble).toBe("accessibility_denied");
    expect(shown).toEqual([]);
    expect(logged).toEqual([
      "Atlas's keys aren't armed: accessibility_denied",
      "Dictate is on its backup key while fn can't be heard.",
      "fn can't start Dictate yet: Atlas needs Accessibility, so Dictate is on ⌥⇧Space for now. See Settings, Voice and keys",
    ]);
    keyWatch.stop();
  });

  it("the backup skips a chord another app holds and the Compose key's", async () => {
    const { keyWatch, held } = watch({
      replies: [{ ok: false, error: "tap_refused" }],
      taken: ["Control+Shift+Space"],
      compose: "Alt+Shift+Space",
    });
    await keyWatch.start();
    expect(held).toEqual(["Alt+Shift+D"]);
    expect(keyWatch.now.trouble).toBe("helper_failed");
    keyWatch.stop();
  });

  it("goes back to fn by itself once the tap arms, and logs that it did", async () => {
    const { keyWatch, held, logged } = watch({
      replies: [{ ok: false, error: "input_monitoring_denied" }, { ok: true }],
    });
    await keyWatch.start();
    expect(held).toEqual(["Alt+Shift+Space"]);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(keyWatch.now.trouble).toBeNull();
    expect(keyWatch.now.backup).toBeNull();
    expect(held).toEqual([]);
    expect(logged.at(-1)).toBe("Atlas's keys are armed again.");
    keyWatch.stop();
  });

  it("a helper that fails is told only once it fails twice, once a launch, never on the capsule", async () => {
    const { keyWatch, shown, logged } = watch({
      replies: [
        { ok: false, error: "helper_exited" },
        { ok: false, error: "helper_exited" },
        { ok: false, error: "helper_timeout" },
      ],
    });
    await keyWatch.start();
    const atFirst = logged.length;
    await vi.advanceTimersByTimeAsync(5_000);
    const afterTwo = logged.length;
    await vi.advanceTimersByTimeAsync(5_000);
    expect(shown).toEqual([]);
    expect(afterTwo).toBeGreaterThan(atFirst);
    expect(logged.filter((line) => line.startsWith("Atlas's keys aren't armed"))).toEqual([
      "Atlas's keys aren't armed: helper_exited",
      "Atlas's keys aren't armed: helper_timeout",
    ]);
    keyWatch.stop();
  });

  it("a missing helper is its own trouble", async () => {
    const { keyWatch } = watch({ replies: [{ ok: false, error: "helper_missing" }] });
    await keyWatch.start();
    expect(keyWatch.now.trouble).toBe("helper_missing");
    keyWatch.stop();
  });

  it("Dictate on a chord of its own needs no backup: its chord already works as a tap", async () => {
    const { keyWatch, held } = watch({
      replies: [{ ok: false, error: "accessibility_denied" }],
      keys: { ...DEFAULT_KEYS, dictate: { ...optionShiftD, modifiers: ["option", "shift"] } },
    });
    await keyWatch.start();
    expect(keyWatch.now.trouble).toBe("accessibility_denied");
    expect(held).toEqual([]);
    keyWatch.stop();
  });

  it("lets the backup go while Settings listens for a new chord, and takes it back after", async () => {
    const { keyWatch, held } = watch({
      replies: [
        { ok: false, error: "accessibility_denied" },
        { ok: false, error: "accessibility_denied" },
      ],
    });
    await keyWatch.start();
    keyWatch.capturing(true);
    expect(held).toEqual([]);
    expect(keyWatch.now.backup).toBeNull();
    keyWatch.capturing(false);
    await vi.waitFor(() => expect(held).toEqual(["Alt+Shift+Space"]));
    keyWatch.stop();
  });

  it("names the globe key's other job while Dictate is on fn, and not on a chord", async () => {
    const { keyWatch, choose, shown, logged } = watch({ replies: [{ ok: true }], globe: 2 });
    await keyWatch.start();
    expect(keyWatch.now.globeKeyAlso).toBe("opens the emoji picker");
    expect(shown).toEqual([]);
    expect(logged).toContain(
      "macOS also opens the emoji picker on every fn press. Settings, Voice and keys can set the globe key to Do Nothing",
    );
    choose({ ...DEFAULT_KEYS, dictate: { ...optionShiftD, modifiers: ["option", "shift"] } });
    await keyWatch.check();
    expect(keyWatch.now.globeKeyAlso).toBeNull();
    keyWatch.stop();
  });
  const everyBackup = ["Alt+Shift+Space", "Control+Shift+Space", "Alt+Shift+D"];

  it("on Linux, where the backup is Dictate's only key, another app holding every one takes Dictate", async () => {
    const { keyWatch, held, logged } = watch({ taken: everyBackup, platform: "linux" });
    await keyWatch.start();
    expect(held).toEqual([]);
    expect(keyWatch.now).toMatchObject({ backup: null, taken: ["dictate"] });
    expect(logged).toContain(
      "Dictate has no key: another app holds each of Alt+Shift+Space, Ctrl+Shift+Space, Alt+Shift+D.",
    );
    keyWatch.setTaken(["compose"]);
    expect(keyWatch.now.taken).toEqual(["compose", "dictate"]);
    keyWatch.stop();
  });

  it("on Linux, Dictate is given back once the other app lets one go", async () => {
    const { keyWatch, held, taken } = watch({ taken: everyBackup, platform: "linux" });
    await keyWatch.start();
    taken.delete("Alt+Shift+D");
    await vi.advanceTimersByTimeAsync(5_000);
    expect(held).toEqual(["Alt+Shift+D"]);
    expect(keyWatch.now.taken).toEqual([]);
    keyWatch.stop();
  });

  it("on Linux, the notice steps aside while Settings listens for Dictate's new key", async () => {
    const { keyWatch } = watch({ taken: everyBackup, platform: "linux" });
    await keyWatch.start();
    keyWatch.capturing(true);
    expect(keyWatch.now.taken).toEqual([]);
    keyWatch.stop();
  });

  it("on Linux, a key of its own chosen for Dictate in Settings is never said to be taken", async () => {
    const { keyWatch, choose, told } = watch({ taken: everyBackup, platform: "linux" });
    await keyWatch.start();
    keyWatch.capturing(true);
    keyWatch.capturing(false);
    choose({ ...DEFAULT_KEYS, dictate: { ...optionShiftD, modifiers: ["option", "shift"] } });
    await keyWatch.check();
    expect(keyWatch.now.taken).toEqual([]);
    expect(told.at(-1)?.taken).toEqual([]);
    keyWatch.stop();
  });

  it("on a Mac, every backup taken leaves fn's own trouble to say it, as before", async () => {
    const { keyWatch } = watch({ taken: everyBackup });
    await keyWatch.start();
    expect(keyWatch.now).toMatchObject({ trouble: "helper_failed", backup: null, taken: [] });
    keyWatch.stop();
  });

  it("triggers a throttled fresh permission refresh when arming hits a permission denial", async () => {
    const refreshPermissions = vi.fn();
    const { keyWatch } = watch({
      replies: [
        { ok: false, error: "accessibility_denied" },
        { ok: false, error: "accessibility_denied" },
        { ok: false, error: "accessibility_denied" },
        { ok: false, error: "input_monitoring_denied" },
      ],
      refreshPermissions,
    });
    await keyWatch.start();
    expect(refreshPermissions).toHaveBeenCalledTimes(1);
    expect(refreshPermissions).toHaveBeenLastCalledWith("accessibility_denied");

    // 5 seconds later: throttled so it doesn't spam fresh helper spawns.
    await vi.advanceTimersByTimeAsync(5_000);
    expect(refreshPermissions).toHaveBeenCalledTimes(1);

    // 10 more seconds later (15 s total): probes again so a stale boot helper recovers.
    await vi.advanceTimersByTimeAsync(10_000);
    expect(refreshPermissions).toHaveBeenCalledTimes(2);
    expect(refreshPermissions).toHaveBeenLastCalledWith("input_monitoring_denied");
    keyWatch.stop();
  });

  it("does not reschedule polling or re-hold a backup when stop() runs during an in-flight check", async () => {
    let resolveInFlight: ((reply: HelperReply) => void) | undefined;
    let calls = 0;
    const held: string[] = [];
    const helper = {
      keysArmed: false,
      armKeys: vi.fn((): Promise<HelperReply> => {
        calls += 1;
        if (calls === 1) return Promise.resolve({ ok: false, error: "tap_refused" });
        return new Promise<HelperReply>((resolve) => {
          resolveInFlight = resolve;
        });
      }),
    };
    const keyWatch = new KeyWatch({
      helper,
      keys: () => DEFAULT_KEYS,
      backup: {
        rebind: (accelerator) => {
          held.splice(0, held.length, accelerator);
          return true;
        },
        unregister: () => held.splice(0, held.length),
      },
      composeAccelerator: () => "Alt+Space",
      globeKeyAlso: async () => 0,
      composeAlso: async () => null,
      app: "Atlas",
      words: () => ({ dictate: "fn", compose: "⌥Space", platform: "darwin" }),
      changed: () => undefined,
      log: () => undefined,
    });

    await keyWatch.start();
    expect(held).toEqual(["Alt+Shift+Space"]);

    // Fire the 5s timer so a second check() is awaiting helper.armKeys().
    vi.advanceTimersByTime(5_000);
    expect(helper.armKeys).toHaveBeenCalledTimes(2);
    expect(resolveInFlight).toBeDefined();

    // Stop while that second check() is still in flight, then settle it.
    keyWatch.stop();
    expect(held).toEqual([]);
    resolveInFlight?.({ ok: false, error: "tap_refused" });
    await Promise.resolve();
    await Promise.resolve();

    // Neither another poll nor a re-held backup shortcut may occur after stop().
    await vi.advanceTimersByTimeAsync(15_000);
    expect(helper.armKeys).toHaveBeenCalledTimes(2);
    expect(held).toEqual([]);
  });

  it("does not start polling when stop() runs while start() is awaiting armKeys", async () => {
    let resolveStart: ((reply: HelperReply) => void) | undefined;
    let notifyCalled: (() => void) | undefined;
    const armKeysCalled = new Promise<void>((resolve) => {
      notifyCalled = resolve;
    });
    const helper = {
      keysArmed: false,
      armKeys: vi.fn(() => {
        notifyCalled?.();
        return new Promise<HelperReply>((resolve) => {
          resolveStart = resolve;
        });
      }),
    };
    const keyWatch = new KeyWatch({
      helper,
      keys: () => DEFAULT_KEYS,
      backup: { rebind: () => true, unregister: () => undefined },
      composeAccelerator: () => "Alt+Space",
      globeKeyAlso: async () => 0,
      composeAlso: async () => null,
      app: "Atlas",
      words: () => ({ dictate: "fn", compose: "⌥Space", platform: "darwin" }),
      changed: () => undefined,
      log: () => undefined,
    });

    const starting = keyWatch.start();
    await armKeysCalled;
    expect(helper.armKeys).toHaveBeenCalledTimes(1);

    keyWatch.stop();
    resolveStart?.({ ok: false, error: "tap_refused" });
    await starting;

    await vi.advanceTimersByTimeAsync(15_000);
    expect(helper.armKeys).toHaveBeenCalledTimes(1);
  });
});
