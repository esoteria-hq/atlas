// Microphone health failures keep Dictate words and make the next recording usable.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { harness } from "./take-harness";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

it.each(["no_audio", "audio_stalled", "track_ended"])(
  "explains %s and preserves words without incomplete replay",
  async (reason) => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    take.controller.handle({ kind: "begin", latched: false });
    take.audio(1);
    take.voice.handlers?.onPartial("Keep these words");
    take.controller.micEvent({ takeId: "take-1", kind: "failed", reason });
    await vi.advanceTimersByTimeAsync(0);
    expect(take.capsule.views.at(-1)).toMatchObject({
      text: "Keep these words",
      insertable: false,
      // The recovery sheet's one line (FIX-SPEC-PILL P8): the words, not the reason.
      line: "Some words may be missing.",
    });
    expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
    expect(take.controller.busy).toBe(false);
    take.voice.final = async () => "The next words";
    take.controller.handle({ kind: "prepare" });
    await vi.advanceTimersByTimeAsync(0);
    take.controller.handle({ kind: "begin", latched: false });
    take.controller.handle({ kind: "finish" });
    await vi.advanceTimersByTimeAsync(0);
    expect(take.helper.inserted).toEqual(["The next words"]);
  },
);
