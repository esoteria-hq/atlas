import { describe, expect, it } from "vitest";
import { screenOf } from "../../src/main/compose/context";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import { FakeHelperChild } from "./fake-helper";

describe("a native refusal wins over context in the same reply", () => {
  it("requires a positive secure-input answer before listening in writing mode", async () => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    const helper = new Helper(client);
    for (const [reply, on] of [
      [{ ok: false, error: "helper_missing" }, null],
      [{ ok: true }, null],
      [{ ok: true, enabled: "false" }, null],
      [{ ok: true, enabled: true }, true],
    ] as const) {
      const check = helper.secureInputOn(true);
      child.reply(reply);
      expect(await check).toBe(on);
    }
    const open = helper.secureInputOn(true);
    child.reply({ ok: true, enabled: false });
    expect(await open).toBe(false);
  });
  it("observes permission from the existing secure-input and capture replies only", async () => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    const helper = new Helper(client);
    const observations: unknown[] = [];
    const unsubscribe = helper.onScreenRecording((read) => observations.push(read));
    const probe = helper.secureInputOn();
    child.reply({ ok: true, enabled: false, screen_recording: false });
    expect(await probe).toBe(false);
    const capture = helper.captureScreen();
    child.reply({ ok: true, app: "Safari", no_image: "screen_recording_denied" });
    await capture;
    expect(observations).toEqual([
      { allowed: false, source: "preflight" },
      { allowed: false, source: "capture" },
    ]);
    expect(child.requests.map((request) => request.cmd)).toEqual(["secure-input", "capture"]);
    unsubscribe();
  });
  it.each(["private_window", "unchecked_browser", "blocked_app"])("%s", async (reason) => {
    const child = new FakeHelperChild();
    const client = new HelperClient({ spawn: () => child, onKeyEvent: () => undefined });
    client.start();
    const pending = new Helper(client).captureScreen();
    child.reply({
      ok: true,
      app: "Safari",
      no_image: reason,
      title: "V12_SECRET_TITLE",
      url: "https://example.com/V12_SECRET_PATH",
      selection: "V12_SECRET_SELECTION",
      target: "V12_SECRET_TARGET",
      selection_target: "V12_SECRET_LAZY",
      image: { media_type: "image/jpeg", data: "/9j/V12_SECRET_IMAGE" },
    });
    const capture = await pending;
    expect(capture).toEqual({ app: "Safari", picture: { kind: "none", reason } });
    expect(screenOf(capture)).toEqual({
      app: "Safari",
      title: null,
      url: null,
      selection: null,
      image: null,
      unseen: reason === "blocked_app" ? "never_look" : "private",
    });
  });
});
