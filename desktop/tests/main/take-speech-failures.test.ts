// What a Dictate take says when the engine's speech model can't hear it: a cloud service refusing
// the user's key, a local model still downloading or broken, speech down, or a bad take.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("a Dictate take's speech failures", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("if the server can't finish, the words it already heard are still typed", async () => {
    const take = harness();
    take.voice.final = () => Promise.reject(new Error("no final in 4 s"));
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.voice.handlers?.onPartial("Running ten minutes late");
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.helper.inserted).toEqual(["Running ten minutes late"]);
  });

  it("a cloud service that refused the user's key says so with Settings' key, never 'Didn't catch that'", async () => {
    const take = harness();
    take.voice.final = () => Promise.reject(new Error("stt_key_refused"));
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.handle({ kind: "finish" });
    await settle();

    expect(take.helper.inserted).toEqual([]);
    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "Your speech key didn't work.",
      act: { label: "Open Settings", does: "speech-settings" },
    });
    expect(take.takesEnded()).toBe(1);
  });

  it.each([
    ["stt_unavailable", "Speech is down. Try again in a moment."],
    ["stt_preparing", "Speech is still downloading. Try again soon."],
    ["stt_download_broken", "The speech download broke. Atlas retries later."],
    ["stt_download_failed", "The speech download stopped. Check the connection."],
  ])("the speech service failing mid-take (%s) drains audio and says why", async (code, says) => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    take.voice.handlers?.onFailure(code);
    await settle();

    expect(take.capsule.mic).toEqual(["open take-1", "close take-1"]);
    expect(take.capsule.views.at(-1)).toEqual({ kind: "notice", text: says });
    expect(take.takesEnded()).toBe(1);
  });

  it("a take the server couldn't read says so, never to check the connection", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: false });

    take.voice.handlers?.onFailure("bad_request");
    await settle();

    expect(take.capsule.views.at(-1)).toEqual({
      kind: "notice",
      text: "That recording didn't take. Try again.",
    });
  });
});
