// Live voice waveform behavior through the real Capsule and AudioWorklet boundary.
import { act } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { openCapsule } from "./capsule-harness";

const SAMPLE_RATE = 16_000;
const BLOCK_SAMPLES = 128;
const BLOCK_MS = (BLOCK_SAMPLES / SAMPLE_RATE) * 1000;

interface WorkletStub {
  push: (takeId: string, pcm: Float32Array) => void;
}

function stubMic(): WorkletStub {
  const worklet: { port: { onmessage: ((event: { data: unknown }) => void) | null } } = {
    port: { onmessage: null },
  };
  vi.stubGlobal(
    "AudioContext",
    class {
      audioWorklet = { addModule: async () => undefined };
      createMediaStreamSource() {
        return { connect: () => undefined, disconnect: () => undefined };
      }
    },
  );
  vi.stubGlobal(
    "AudioWorkletNode",
    class {
      port = { onmessage: null, postMessage: () => undefined };
      constructor() {
        worklet.port = this.port;
      }
    },
  );
  vi.stubGlobal("navigator", {
    ...navigator,
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [] }) },
  });
  return {
    push: (takeId, pcm) =>
      act(() => {
        worklet.port.onmessage?.({ data: { kind: "audio", takeId, pcm } });
      }),
  };
}

function barHeights(): number[] {
  const bars = [...document.querySelectorAll<HTMLElement>(".capsule-bar")];
  expect(bars).toHaveLength(11);
  return bars.map((bar) => parseFloat(bar.style.height));
}

function advance(ms: number): void {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

function feed(
  worklet: WorkletStub,
  takeId: string,
  durationMs: number,
  sampleAt: (index: number) => number,
  startSample = 0,
): number {
  const blocks = Math.ceil(durationMs / BLOCK_MS);
  let cursor = startSample;
  for (let b = 0; b < blocks; b++) {
    const pcm = new Float32Array(BLOCK_SAMPLES);
    for (let i = 0; i < BLOCK_SAMPLES; i++) pcm[i] = sampleAt(cursor++);
    worklet.push(takeId, pcm);
    advance(BLOCK_MS);
  }
  return cursor;
}

function harmonics(
  freqs: readonly number[],
  rms: number,
  weights?: readonly number[],
): (index: number) => number {
  const w = weights ?? freqs.map(() => 1);
  const power = w.reduce((sum, each) => sum + each * each * 0.5, 0);
  const scale = rms / Math.sqrt(power);
  return (index) => {
    const t = index / SAMPLE_RATE;
    let sum = 0;
    for (let i = 0; i < freqs.length; i++) {
      const freq = freqs[i] ?? 0;
      const weight = w[i] ?? 1;
      sum += weight * Math.sin(2 * Math.PI * freq * t);
    }
    return sum * scale;
  };
}

function whiteNoise(rms: number, seed = 0x51a7_c0de): (index: number) => number {
  let state = seed >>> 0;
  const gain = rms * Math.sqrt(3);
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return ((state / 0x1_0000_0000) * 2 - 1) * gain;
  };
}

function sibilant(rms: number): (index: number) => number {
  const freqs: number[] = [];
  for (let i = 0; i < 25; i++) freqs.push(3000 + i * 125);
  return harmonics(freqs, rms);
}

async function openListeningCapsule() {
  const worklet = stubMic();
  const capsule = openCapsule();
  capsule.view({ kind: "listening" });
  await capsule.mic({ kind: "open", takeId: "take-1" });
  vi.useFakeTimers();
  worklet.push("take-1", new Float32Array(BLOCK_SAMPLES));
  advance(BLOCK_MS);
  return { capsule, worklet };
}

describe("capsule live voice waveform", () => {
  it("keeps all 11 bars in the subtle idle shimmer range during quiet broadband room noise", async () => {
    const { worklet } = await openListeningCapsule();
    const noise = whiteNoise(0.04);
    let maxSeen = 0;
    let shimmerSpread = 0;
    for (let step = 0; step < 38; step++) {
      const pcm = new Float32Array(BLOCK_SAMPLES);
      for (let i = 0; i < BLOCK_SAMPLES; i++) pcm[i] = noise(step * BLOCK_SAMPLES + i);
      worklet.push("take-1", pcm);
      advance(BLOCK_MS);
      const heights = barHeights();
      maxSeen = Math.max(maxSeen, ...heights);
      shimmerSpread = Math.max(shimmerSpread, Math.max(...heights) - Math.min(...heights));
    }
    expect(maxSeen).toBeLessThanOrEqual(4.2);
    expect(shimmerSpread).toBeGreaterThan(0.2);
  });

  it("moves the 11 scrambled bars independently for vowels vs sibilants instead of expanding uniformly", async () => {
    const { worklet } = await openListeningCapsule();

    feed(worklet, "take-1", 220, harmonics([220, 440, 660], 0.18));
    const vowelHeights = barHeights();

    feed(worklet, "take-1", 360, () => 0);

    feed(worklet, "take-1", 220, sibilant(0.08));
    const sibilantHeights = barHeights();

    // Vowel peaks on bars 3 & 5 (low bands 2 & 1) while bar 4 (high band 10) stays short.
    expect(vowelHeights[3]).toBeGreaterThan((vowelHeights[4] ?? 0) + 3.5);
    expect(vowelHeights[5]).toBeGreaterThan((vowelHeights[4] ?? 0) + 3.5);

    // Sibilant peaks on bar 4 (high band 10) while bar 1 (low band 0) stays short.
    expect(sibilantHeights[4]).toBeGreaterThan((sibilantHeights[1] ?? 0) + 3.5);
  });

  it("still animates speech when a closing view races between mic open and listening", async () => {
    const worklet = stubMic();
    const capsule = openCapsule();
    capsule.view({ kind: "done", words: "Copied" });
    await capsule.mic({ kind: "open", takeId: "take-2" });
    capsule.view({ kind: "hidden", closing: true });
    capsule.view({ kind: "listening" });
    vi.useFakeTimers();

    feed(worklet, "take-2", 220, harmonics([220, 440, 660], 0.18));
    const heights = barHeights();
    expect(Math.max(...heights)).toBeGreaterThanOrEqual(9);
    expect(Math.max(...heights) - Math.min(...heights)).toBeGreaterThan(3.5);
  });

  it("drops all bars into the quiet rest band across a 250 ms pause between words", async () => {
    const { worklet } = await openListeningCapsule();

    feed(worklet, "take-1", 200, harmonics([220, 550, 1200], 0.22));
    expect(Math.max(...barHeights())).toBeGreaterThanOrEqual(9);

    feed(worklet, "take-1", 280, () => 0);
    expect(Math.max(...barHeights())).toBeLessThan(4.5);

    feed(worklet, "take-1", 160, harmonics([300, 800, 1800], 0.22));
    expect(Math.max(...barHeights())).toBeGreaterThanOrEqual(9);
  });

  it("animates conversational speech dynamically with genuine bar-to-bar contrast", async () => {
    const { worklet } = await openListeningCapsule();
    const base = harmonics([180, 520, 1350, 2600], 0.22, [1, 0.85, 0.55, 0.35]);
    const speech = (index: number) => {
      const env = 1 + 0.25 * Math.sin((2 * Math.PI * 6 * index) / SAMPLE_RATE);
      return base(index) * env;
    };

    let peakBar = 0;
    let maxSpread = 0;
    let cursor = 0;
    for (let step = 0; step < 30; step++) {
      cursor = feed(worklet, "take-1", BLOCK_MS, speech, cursor);
      const heights = barHeights();
      peakBar = Math.max(peakBar, ...heights);
      maxSpread = Math.max(maxSpread, Math.max(...heights) - Math.min(...heights));
    }

    expect(peakBar).toBeGreaterThanOrEqual(9);
    expect(maxSpread).toBeGreaterThan(3);
  });
});
