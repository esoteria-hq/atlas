import { describe, expect, it } from "vitest";
import { screenOf } from "../../src/main/compose/context";
import { HelperClient } from "../../src/main/helper/client";
import { Helper } from "../../src/main/helper/commands";
import { FakeHelperChild } from "./fake-helper";

describe("a native refusal wins over context in the same reply", () => {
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
  for (const reason of ["private_window", "unchecked_browser", "blocked_app"]) {
    it(reason, async () => {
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
      expect(capture).toEqual({ app: "Safari", noImage: reason });
      expect(screenOf(capture)).toEqual({
        app: "Safari",
        title: null,
        url: null,
        selection: null,
        image: null,
        unseen: reason === "blocked_app" ? "never_look" : "private",
      });
    });
  }
});
