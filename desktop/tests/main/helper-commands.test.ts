import { describe, expect, it, vi } from "vitest";
import { composeBlocked } from "../../src/main/compose/never-look";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import { FakeHelperChild } from "./fake-helper";

function helper() {
  const child = new FakeHelperChild();
  const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
  client.start();
  return { helper: new Helper(client), child };
}

function clockedHelper() {
  const child = new FakeHelperChild();
  const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
  client.start();
  const clock = { now: 1_000 };
  return { commands: new Helper(client, null, () => clock.now), child, clock };
}

async function answerClock(
  child: FakeHelperChild,
  clock: { now: number },
  answered: number,
  returnMs: number[],
) {
  for (const [trip, late] of returnMs.entries()) {
    await vi.waitFor(() => expect(child.requests.length).toBe(answered + trip + 1));
    expect(child.requests.at(-1)).toEqual({ cmd: "clock" });
    const nowNs = (clock.now - 1_000) * 1e6;
    clock.now += late;
    child.reply({ ok: true, now_ns: nowNs });
  }
}

describe("the helper's commands", () => {
  it("keeps the native target on capture and sends it on every insertion path", async () => {
    const { helper: commands, child } = helper();
    const seen = commands.captureScreen("Google Chrome");
    child.reply({
      ok: true,
      app: "Google Chrome",
      target: "captured-field",
      selection_target: "captured-context",
      no_image: "screen_recording_denied",
    });
    await expect(seen).resolves.toMatchObject({
      targets: { insert: "captured-field", selection: "captured-context" },
    });
    const inserted = commands.insertText({ text: "Synthetic text", target: "captured-field" });
    child.reply({ ok: false, error: "target_changed" });
    await expect(inserted).resolves.toBe("target_changed");
    const pasted = commands.paste("captured-field");
    child.reply({ ok: false, error: "target_changed" });
    await expect(pasted).resolves.toBe("target_changed");
    expect(child.requests).toMatchObject([
      { cmd: "capture", expected_app: "Google Chrome" },
      { cmd: "insert-text", target: "captured-field" },
      { cmd: "paste", target: "captured-field" },
    ]);
  });

  it("preserves paste refusal codes instead of collapsing them to false", async () => {
    const { helper: commands, child } = helper();
    const ok = commands.paste();
    child.reply({ ok: true });
    await expect(ok).resolves.toBe("pasted");

    const denied = commands.paste();
    child.reply({ ok: false, error: "accessibility_denied" });
    await expect(denied).resolves.toBe("accessibility_denied");

    const elevated = commands.paste();
    child.reply({ ok: false, error: "elevated_window" });
    await expect(elevated).resolves.toBe("elevated_window");

    const failed = commands.paste();
    child.reply({ ok: false, error: "helper_exited" });
    await expect(failed).resolves.toBe("failed");
  });

  it("notifies accessibility-denied listeners when insert-text or paste is refused by TCC", async () => {
    const { helper: commands, child } = helper();
    const denied = vi.fn();
    const unsubscribe = commands.onAccessibilityDenied(denied);

    const inserted = commands.insertText({ text: "Hi" });
    child.reply({ ok: false, error: "accessibility_denied" });
    await inserted;
    expect(denied).toHaveBeenCalledTimes(1);

    const pasted = commands.paste();
    child.reply({ ok: false, error: "accessibility_denied" });
    await pasted;
    expect(denied).toHaveBeenCalledTimes(2);

    const okPaste = commands.paste();
    child.reply({ ok: true });
    await okPaste;
    expect(denied).toHaveBeenCalledTimes(2);

    unsubscribe();
    const afterUnsub = commands.paste();
    child.reply({ ok: false, error: "accessibility_denied" });
    await afterUnsub;
    expect(denied).toHaveBeenCalledTimes(2);
  });

  it.each(["app-state", "app-click", "app-action"])(
    "reports a raw %s Accessibility denial once without a prompt or replay",
    async (cmd) => {
      const { helper: commands, child } = helper();
      const denied = vi.fn();
      commands.onAccessibilityDenied(denied);
      const request = { cmd, pid: 412 };
      const result = commands.request(request);
      const refusal = { ok: false, error: "accessibility_denied" };
      child.reply(refusal);
      await expect(result).resolves.toEqual(refusal);
      expect(denied).toHaveBeenCalledOnce();
      expect(child.requests).toEqual([request]);
    },
  );

  it("keeps other raw replies out of the app Accessibility check", async () => {
    const { helper: commands, child } = helper();
    const denied = vi.fn();
    commands.onAccessibilityDenied(denied);
    const replies = [
      { cmd: "app-click", reply: { ok: true, via: "ax_press" } },
      { cmd: "app-state", reply: { ok: false, error: "screen_recording_denied" } },
      { cmd: "app-click", reply: { ok: false, error: "target_changed" } },
      { cmd: "watch-focus", reply: { ok: false, error: "accessibility_denied" } },
    ];
    for (const { cmd, reply } of replies) {
      const result = commands.request({ cmd });
      child.reply(reply);
      await expect(result).resolves.toEqual(reply);
    }
    expect(denied).not.toHaveBeenCalled();
    expect(child.requests).toHaveLength(replies.length);
  });

  it("capture sends the press's never-look list and reads back what it saw", async () => {
    const { helper: commands, child } = helper();

    const seen = commands.captureScreen();
    child.reply({
      ok: true,
      app: "Google Chrome",
      pid: 7,
      bundle_id: "com.google.Chrome",
      title: "Pricing for Q4 - Gmail",
      url: "https://mail.google.com/mail/u/0/#inbox",
      selection: "Any time Thursday?",
      image: { media_type: "image/jpeg", data: "/9j/picture" },
      bounds: { x: 120, y: 80, width: 1200, height: 760 },
    });

    expect(child.requests).toEqual([
      {
        cmd: "capture",
        blocked: composeBlocked(),
      },
    ]);
    await expect(seen).resolves.toEqual({
      app: "Google Chrome",
      bundleId: "com.google.Chrome",
      page: {
        title: "Pricing for Q4 - Gmail",
        url: "https://mail.google.com/mail/u/0/#inbox",
        selection: "Any time Thursday?",
      },
      picture: {
        kind: "image",
        image: { media_type: "image/jpeg", data: "/9j/picture" },
        bounds: { x: 120, y: 80, width: 1200, height: 760 },
      },
    });
  });

  it("a capture without a picture says why, and a failed one knows nothing", async () => {
    const { helper: commands, child } = helper();

    const blocked = commands.captureScreen();
    child.reply({ ok: true, app: "1Password 8", pid: 9, no_image: "blocked_app" });
    const failed = commands.captureScreen();
    child.reply({ ok: false, error: "no_frontmost_app" });

    await expect(blocked).resolves.toEqual({
      app: "1Password 8",
      picture: { kind: "none", reason: "blocked_app" },
    });
    await expect(failed).resolves.toEqual({});
  });

  it("reads Screen Recording with the other grants; an older helper's missing fields are unknown", async () => {
    const { helper: commands, child } = helper();

    const grants = commands.grants();
    child.reply({ ok: true, accessibility: true, input_monitoring: true, screen_recording: false });

    await expect(grants).resolves.toEqual({
      accessibility: true,
      input_monitoring: true,
      screen_recording: false,
      meeting_audio: "unknown",
      automation: {},
    });
    expect(child.requests).toEqual([{ cmd: "permissions" }]);
  });

  it("reads meeting audio, and Automation for the apps named, keeping only answers it knows", async () => {
    const { helper: commands, child } = helper();

    const grants = commands.grants("meeting_audio", ["com.apple.systemevents"]);
    child.reply({
      ok: true,
      accessibility: true,
      input_monitoring: true,
      screen_recording: true,
      meeting_audio: "denied",
      automation: { "com.apple.systemevents": "granted", mail: "maybe" },
    });

    await expect(grants).resolves.toMatchObject({
      meeting_audio: "denied",
      automation: { "com.apple.systemevents": "granted" },
    });
    expect(child.requests).toEqual([
      { cmd: "permissions", request: "meeting_audio", automation: ["com.apple.systemevents"] },
    ]);
  });

  it("frontmost reads the front app and where its window is, and nothing from a failure", async () => {
    const { helper: commands, child } = helper();
    const front = commands.frontmost();
    child.reply({
      ok: true,
      app: "Mail",
      pid: 9,
      window_bounds: { x: 1600, y: 120, width: 900, height: 700 },
    });
    await expect(front).resolves.toEqual({
      app: "Mail",
      window: { x: 1600, y: 120, width: 900, height: 700 },
    });
    const windowless = commands.frontmost();
    child.reply({ ok: true, app: "Finder", window_bounds: { x: "left" } });
    await expect(windowless).resolves.toEqual({ app: "Finder" });
    const none = commands.frontmost();
    child.reply({ ok: false, error: "no_frontmost_app" });
    await expect(none).resolves.toEqual({ app: null });
    expect(child.requests).toEqual([
      { cmd: "frontmost" },
      { cmd: "frontmost" },
      { cmd: "frontmost" },
    ]);
  });

  it("asks the helper to announce words for VoiceOver, without waiting on its answer", () => {
    const { helper: commands, child } = helper();
    commands.announce("Listening");
    expect(child.requests).toEqual([{ cmd: "announce", text: "Listening", priority: "high" }]);
    child.reply({ ok: false, error: "unknown_command" });
  });

  it("asks the helper whether a screen reader runs, no on any refusal", async () => {
    const { helper: commands, child } = helper();
    const on = commands.screenReader();
    child.reply({ ok: true, on: true });
    await expect(on).resolves.toBe(true);
    const off = commands.screenReader();
    child.reply({ ok: true, on: false });
    await expect(off).resolves.toBe(false);
    const unknown = commands.screenReader();
    child.reply({ ok: false, error: "unknown_command" });
    await expect(unknown).resolves.toBe(false);
    expect(child.requests).toEqual([
      { cmd: "screen-reader" },
      { cmd: "screen-reader" },
      { cmd: "screen-reader" },
    ]);
  });

  it("places a key's time on main's clock by the shortest of three clock round trips", async () => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    const reads = [1000, 1002, 1010, 1011, 1020, 1024, 1105];
    const commands = new Helper(client, null, () => reads.shift() ?? 1105);
    expect(commands.keyTime(600_000_000)).toBeUndefined();

    const synced = commands.syncClock();
    for (const nowNs of [500_000_000, 509_600_000, 519_000_000]) {
      await vi.waitFor(() => expect(child.requests.at(-1)).toEqual({ cmd: "clock" }));
      child.reply({ ok: true, now_ns: nowNs });
      await Promise.resolve();
    }
    await synced;
    expect(child.requests).toEqual([{ cmd: "clock" }, { cmd: "clock" }, { cmd: "clock" }]);
    expect(commands.keyTime(600_000_000)).toBeCloseTo(1100.9, 6);
  });

  it("keeps no key time it can't trust: one from the future, or one long gone", async () => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    let now = 1000;
    const commands = new Helper(client, null, () => now);
    const synced = commands.syncClock();
    for (let trip = 0; trip < 3; trip += 1) {
      await vi.waitFor(() => expect(child.requests.length).toBe(trip + 1));
      child.reply({ ok: true, now_ns: 1_000_000_000 });
    }
    await synced;
    now = 5_000;
    expect(commands.keyTime(4_999_000_000)).toBeCloseTo(4_999, 6);
    expect(commands.keyTime(5_010_000_000)).toBeUndefined();
    expect(commands.keyTime(1_000_000_000)).toBeUndefined();
  });

  it("keeps a key's time though main read every startup clock reply late", async () => {
    const { commands, child, clock } = clockedHelper();
    void commands.syncClock();
    await answerClock(child, clock, 0, [30, 30, 30]);
    clock.now = 2_000;
    await vi.waitFor(() => expect(commands.keyTime(995_000_000)).toBeDefined());
    expect(commands.keyTime(995_000_000)).toBeLessThanOrEqual(2_000);
  });

  it("measures the clock again after a slow startup, and times a later key by it", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const { commands, child, clock } = clockedHelper();
      void commands.syncClock();
      await answerClock(child, clock, 0, [30, 30, 30]);
      await vi.advanceTimersByTimeAsync(1_000);
      await answerClock(child, clock, 3, [0.1, 0.1, 0.1]);
      clock.now = 2_000;
      expect(commands.keyTime(995_000_000)).toBeCloseTo(1_995, 0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("measures the clock again when the helper didn't answer at startup", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const { commands, child, clock } = clockedHelper();
      void commands.syncClock();
      await vi.waitFor(() => expect(child.requests).toEqual([{ cmd: "clock" }]));
      child.reply({ ok: false, error: "helper_exited" });
      await vi.advanceTimersByTimeAsync(1_000);
      await answerClock(child, clock, 1, [0.1, 0.1, 0.1]);
      clock.now = 2_000;
      expect(commands.keyTime(995_000_000)).toBeCloseTo(1_995, 0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("turns a Windows helper's front window from physical pixels into Electron's points", async () => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    const halve = <T extends Record<string, number>>(value: T) =>
      Object.fromEntries(Object.entries(value).map(([k, v]) => [k, v / 2])) as T;
    const commands = new Helper(client, { point: halve, rect: halve });
    const front = commands.frontmost();
    child.reply({
      ok: true,
      app: "Excel",
      window_bounds: { x: 3840, y: 0, width: 2400, height: 1600 },
    });
    await expect(front).resolves.toEqual({
      app: "Excel",
      window: { x: 1920, y: 0, width: 1200, height: 800 },
    });
  });

  it("turns a Windows helper's physical pixels into Electron's points", async () => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    const halve = <T extends Record<string, number>>(value: T) =>
      Object.fromEntries(Object.entries(value).map(([k, v]) => [k, v / 2])) as T;
    const commands = new Helper(client, { point: halve, rect: halve });
    const seen = commands.captureScreen();
    child.reply({
      ok: true,
      app: "Excel",
      image: { media_type: "image/jpeg", data: "/9j/picture" },
      bounds: { x: 240, y: 160, width: 2400, height: 1520 },
    });
    await expect(seen).resolves.toMatchObject({
      picture: { bounds: { x: 120, y: 80, width: 1200, height: 760 } },
    });
  });
});
