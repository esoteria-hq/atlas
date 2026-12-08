// The press's sounds in the capsule: one context built once, every cue a buffer played at once,
// never thrown.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CuePlayer } from "../../src/renderer/app/capsule/cue-player";
import { CUE_TONES, renderCue } from "../../src/renderer/app/capsule/cue-spec";
import { START_TONE_HZ } from "../../src/shared/start-tone";

class FakeAudioContext {
  state: "running" | "suspended" | "closed" = "running";
  readonly sampleRate = 48_000;
  readonly destination = {};
  readonly buffers: { channel: Float32Array }[] = [];
  readonly started: Float32Array[] = [];
  suspended = 0;

  createBuffer(_channels: number, length: number) {
    const buffer = { channel: new Float32Array(length), getChannelData: () => buffer.channel };
    this.buffers.push(buffer);
    return buffer;
  }
  createBufferSource() {
    const source = {
      buffer: null as { channel: Float32Array } | null,
      connect: () => undefined,
      start: () => {
        if (source.buffer) this.started.push(source.buffer.channel);
      },
    };
    return source;
  }
  resume = async () => {
    this.state = "running";
  };
  suspend = async () => {
    this.suspended += 1;
    this.state = "suspended";
  };
}

function player() {
  const contexts: FakeAudioContext[] = [];
  const cues = new CuePlayer(() => {
    const context = new FakeAudioContext();
    contexts.push(context);
    return context as unknown as AudioContext;
  });
  return { cues, contexts };
}

describe("the capsule's sounds", () => {
  it("the start tone is the two notes a press takes back out of what the mic hears", () => {
    expect(CUE_TONES.start.map((note) => note.freq)).toEqual([...START_TONE_HZ]);
  });

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("plays each cue from one context, every cue built once at its rate", () => {
    const { cues, contexts } = player();

    cues.play("start");
    cues.play("success");

    expect(contexts).toHaveLength(1);
    expect(contexts[0]?.buffers).toHaveLength(Object.keys(CUE_TONES).length);
    expect(contexts[0]?.started).toEqual([
      renderCue(CUE_TONES.start, 48_000),
      renderCue(CUE_TONES.success, 48_000),
    ]);
  });

  it("opens on a rising fifth from 528 Hz and closes on the same notes falling", () => {
    expect(CUE_TONES.start.map((partial) => partial.freq)).toEqual([528, 792]);
    expect(CUE_TONES.success.map((partial) => partial.freq)).toEqual([792, 528]);
    expect(CUE_TONES.cancel.map((partial) => partial.freq)).toEqual([396, 264]);
  });

  it("lets the device go after a minute without a cue", async () => {
    const { cues, contexts } = player();

    cues.play("start");
    await vi.advanceTimersByTimeAsync(59_999);
    const before = contexts[0]?.suspended;
    await vi.advanceTimersByTimeAsync(1);

    expect(before).toBe(0);
    expect(contexts[0]?.suspended).toBe(1);
  });

  it("a computer that can't make sound plays nothing and goes on", () => {
    const cues = new CuePlayer(() => {
      throw new Error("no audio device");
    });

    expect(() => cues.play("start")).not.toThrow();
  });
});
