// Pure DSP and frame-driver tests for the capsule's 11-bar fine organic voice waveform.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  BAR_COUNT,
  BAR_MAX_PX,
  BAR_MIN_PX,
  SAMPLE_RATE,
  WaveDriver,
  WaveMeter,
  barHeights,
  idleShimmer,
} from "../../src/renderer/app/capsule/wave";

function mean(values: readonly number[]): number {
  let sum = 0;
  for (const v of values) sum += v;
  return values.length > 0 ? sum / values.length : 0;
}

function rmsFromDb(db: number): number {
  return 10 ** (db / 20);
}

function sineBlock(freqHz: number, rms: number, length = 256, offset = 0): Float32Array {
  const amp = rms * Math.SQRT2;
  const pcm = new Float32Array(length);
  for (let i = 0; i < length; i++) {
    pcm[i] = amp * Math.sin((2 * Math.PI * freqHz * (offset + i)) / SAMPLE_RATE);
  }
  return pcm;
}

function harmonicBlock(
  freqs: readonly number[],
  rms: number,
  length: number,
  offset = 0,
): Float32Array {
  const pcm = new Float32Array(length);
  let sumSq = 0;
  for (let i = 0; i < length; i++) {
    const t = (offset + i) / SAMPLE_RATE;
    let sum = 0;
    for (let f = 0; f < freqs.length; f++) {
      const freq = freqs[f] ?? 0;
      sum += Math.sin(2 * Math.PI * freq * t + f * 0.7);
    }
    pcm[i] = sum;
    sumSq += sum * sum;
  }
  const actualRms = Math.sqrt(sumSq / length) || 1;
  const scale = rms / actualRms;
  for (let i = 0; i < length; i++) pcm[i] = (pcm[i] ?? 0) * scale;
  return pcm;
}

function sibilantBlock(rms: number, length: number, offset = 0): Float32Array {
  const freqs: number[] = [];
  for (let i = 0; i < 25; i++) freqs.push(3000 + i * 125);
  return harmonicBlock(freqs, rms, length, offset);
}

function noiseBlock(rms: number, length = 256, seed = 0x1234_5678): Float32Array {
  let state = seed >>> 0;
  const gain = rms * Math.sqrt(3);
  const pcm = new Float32Array(length);
  for (let i = 0; i < length; i++) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    pcm[i] = ((state / 0x1_0000_0000) * 2 - 1) * gain;
  }
  return pcm;
}

function pinkNoiseStream(rms: number, length: number, seed = 0x2468_ace0): Float32Array {
  let state = seed >>> 0;
  let b0 = 0;
  let b1 = 0;
  let b2 = 0;
  let b3 = 0;
  let b4 = 0;
  let b5 = 0;
  let b6 = 0;
  const pcm = new Float32Array(length);
  let sumSq = 0;
  for (let i = 0; i < length; i++) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const white = (state / 0x1_0000_0000) * 2 - 1;
    b0 = 0.99886 * b0 + white * 0.0555179;
    b1 = 0.99332 * b1 + white * 0.0750759;
    b2 = 0.969 * b2 + white * 0.153852;
    b3 = 0.8665 * b3 + white * 0.3104856;
    b4 = 0.55 * b4 + white * 0.5329522;
    b5 = -0.7616 * b5 - white * 0.016898;
    const pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362;
    b6 = white * 0.115926;
    pcm[i] = pink;
    sumSq += pink * pink;
  }
  const actualRms = Math.sqrt(sumSq / length) || 1;
  const scale = rms / actualRms;
  for (let i = 0; i < length; i++) pcm[i] = (pcm[i] ?? 0) * scale;
  return pcm;
}

function loadAskNotSpeech(): Float32Array {
  const wav = readFileSync(resolve(__dirname, "../../../atlas/voice/ask-not.wav"));
  let offset = 12;
  let dataStart = 44;
  let dataSize = wav.length - 44;
  while (offset + 8 <= wav.length) {
    const id = wav.toString("ascii", offset, offset + 4);
    const size = wav.readUInt32LE(offset + 4);
    if (id === "data") {
      dataStart = offset + 8;
      dataSize = size;
      break;
    }
    offset += 8 + size + (size % 2);
  }
  const count = Math.floor(dataSize / 2);
  const samples = new Float32Array(count);
  for (let i = 0; i < count; i++) {
    samples[i] = wav.readInt16LE(dataStart + i * 2) / 32768;
  }
  return samples;
}

function measureRealSpeech(raw: Float32Array, targetDb: number) {
  const blockLen = 128;
  const blockCount = Math.floor(raw.length / blockLen);
  let totalSq = 0;
  for (const s of raw) totalSq += s * s;
  const fileRms = Math.sqrt(totalSq / raw.length);
  const blockRms = new Float64Array(blockCount);
  let activeSq = 0;
  let activeSamples = 0;
  for (let b = 0; b < blockCount; b++) {
    let s2 = 0;
    const base = b * blockLen;
    for (let i = 0; i < blockLen; i++) {
      const s = raw[base + i] ?? 0;
      s2 += s * s;
    }
    const rms = Math.sqrt(s2 / blockLen);
    blockRms[b] = rms;
    if (rms > fileRms * 0.25) {
      activeSq += s2;
      activeSamples += blockLen;
    }
  }
  const activeRms = Math.sqrt(activeSq / Math.max(1, activeSamples));
  const scale = rmsFromDb(targetDb) / activeRms;

  let seed = 0x1357_9bdf;
  const rng = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 0x1_0000_0000;
  };
  const meter = new WaveMeter(rng);
  const block = new Float32Array(blockLen);
  const barSums = new Float64Array(BAR_COUNT);
  const barPeaks = new Float64Array(BAR_COUNT);
  let voicedFrames = 0;
  let flatVoicedFrames = 0;
  let spreadSum = 0;

  for (let b = 0; b < blockCount; b++) {
    const base = b * blockLen;
    for (let i = 0; i < blockLen; i++) block[i] = (raw[base + i] ?? 0) * scale;
    meter.push(block);
    meter.advance(8);
    if ((blockRms[b] ?? 0) > fileRms * 0.25) {
      voicedFrames += 1;
      let lo = Infinity;
      let hi = 0;
      for (let bar = 0; bar < BAR_COUNT; bar++) {
        const h = meter.heights[bar] ?? BAR_MIN_PX;
        barSums[bar] = (barSums[bar] ?? 0) + h;
        if (h > (barPeaks[bar] ?? 0)) barPeaks[bar] = h;
        if (h < lo) lo = h;
        if (h > hi) hi = h;
      }
      if (hi <= BAR_MIN_PX + 0.2) flatVoicedFrames += 1;
      spreadSum += hi - lo;
    }
  }
  const barMeans = Array.from(barSums, (sum) => sum / Math.max(1, voicedFrames));
  return {
    voicedFrames,
    flatPct: (flatVoicedFrames / Math.max(1, voicedFrames)) * 100,
    meanSpreadPx: spreadSum / Math.max(1, voicedFrames),
    barMeans,
    barPeaks: [...barPeaks],
  };
}

function stubDomEnvironment(reducedMotion = false) {
  const frames = new Map<number, FrameRequestCallback>();
  let nextId = 1;
  vi.stubGlobal("window", {
    matchMedia: (query: string) => ({
      matches: reducedMotion && query.includes("reduce"),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }),
  });
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
    const id = nextId++;
    frames.set(id, cb);
    return id;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => {
    frames.delete(id);
  });
  const stepFrame = (ms = 16) => {
    vi.advanceTimersByTime(ms);
    const pending = [...frames.entries()];
    frames.clear();
    for (const [, cb] of pending) cb(performance.now());
  };
  const bars = Array.from({ length: BAR_COUNT }, () => ({ style: { height: "" } }));
  const container = {
    querySelectorAll: () => bars,
  } as unknown as HTMLElement;
  return { container, bars, stepFrame, pendingFrames: () => frames.size };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("11-bar fine geometry and idle shimmer", () => {
  it("uses 11 bars in a 3..16 px lane mapped in scrambled [4, 0, 8, 2, 10, 1, 6, 9, 3, 7, 5] order", () => {
    expect(BAR_COUNT).toBe(11);
    expect(BAR_MIN_PX).toBe(3);
    expect(BAR_MAX_PX).toBe(16);

    expect(barHeights(Array.from({ length: 11 }, () => 0))).toEqual(
      Array.from({ length: 11 }, () => 3),
    );
    expect(barHeights(Array.from({ length: 11 }, () => 1))).toEqual(
      Array.from({ length: 11 }, () => 16),
    );

    const bands = Array.from({ length: 11 }, (_, i) => (i + 1) / 11);
    const heights = barHeights(bands);
    const order = [4, 0, 8, 2, 10, 1, 6, 9, 3, 7, 5];
    for (let bar = 0; bar < 11; bar++) {
      const band = order[bar] ?? 0;
      expect(heights[bar]).toBeCloseTo(3 + ((band + 1) / 11) * 13, 5);
    }
  });

  it("clamps non-finite and out-of-range inputs safely", () => {
    const heights = barHeights([Number.NaN, Number.POSITIVE_INFINITY, -2, 5]);
    expect(heights).toHaveLength(BAR_COUNT);
    for (const h of heights) {
      expect(Number.isFinite(h)).toBe(true);
      expect(h).toBeGreaterThanOrEqual(BAR_MIN_PX);
      expect(h).toBeLessThanOrEqual(BAR_MAX_PX);
    }
  });

  it("computes subtle phase-offset idle shimmer in [0, 0.08] matching sin(t/300 + i*1.2)*0.04 + 0.04", () => {
    const samples = Array.from({ length: BAR_COUNT }, (_, i) => idleShimmer(600, i));
    for (let i = 0; i < BAR_COUNT; i++) {
      expect(samples[i]).toBeCloseTo(Math.sin(600 / 300 + i * 1.2) * 0.04 + 0.04, 6);
      expect(samples[i]).toBeGreaterThanOrEqual(0);
      expect(samples[i]).toBeLessThanOrEqual(0.08 + 1e-9);
    }
    expect(Math.max(...samples) - Math.min(...samples)).toBeGreaterThan(0.03);
  });
});

describe("WaveMeter", () => {
  it("starts settled at rest and ignores empty or non-finite samples", () => {
    const meter = new WaveMeter(() => 0);
    expect(meter.settled).toBe(true);
    expect(meter.voiceLevel).toBe(0);
    expect([...meter.heights]).toEqual(Array.from({ length: BAR_COUNT }, () => BAR_MIN_PX));

    meter.push(new Float32Array(0));
    expect(meter.settled).toBe(true);

    meter.push(new Float32Array([Number.NaN, Number.POSITIVE_INFINITY, -5, 5]));
    meter.advance(16);
    for (const h of meter.heights) {
      expect(Number.isFinite(h)).toBe(true);
      expect(h).toBeGreaterThanOrEqual(BAR_MIN_PX);
      expect(h).toBeLessThanOrEqual(BAR_MAX_PX);
    }
  });

  it("rejects DC offset, 62.5 Hz hum, white noise and pink noise up to 0.04 RMS", () => {
    const dcMeter = new WaveMeter(() => 1);
    dcMeter.push(new Float32Array(256).fill(0.5));
    dcMeter.advance(32);
    expect(Math.max(...dcMeter.heights)).toBe(BAR_MIN_PX);
    expect(dcMeter.voiceLevel).toBe(0);

    const humMeter = new WaveMeter(() => 1);
    humMeter.push(sineBlock(62.5, 0.02, 256));
    humMeter.advance(32);
    expect(Math.max(...humMeter.heights)).toBe(BAR_MIN_PX);

    const whiteMeter = new WaveMeter(() => 1);
    for (let block = 0; block < 20; block++) {
      whiteMeter.push(noiseBlock(0.04, 128, 0x1000 + block * 97));
      whiteMeter.advance(8);
    }
    expect(Math.max(...whiteMeter.heights)).toBe(BAR_MIN_PX);
    expect(whiteMeter.voiceLevel).toBe(0);

    const pinkMeter = new WaveMeter(() => 1);
    const pink = pinkNoiseStream(0.04, 128 * 30);
    for (let block = 0; block < 30; block++) {
      pinkMeter.push(pink.subarray(block * 128, (block + 1) * 128));
      pinkMeter.advance(8);
    }
    expect(Math.max(...pinkMeter.heights)).toBe(BAR_MIN_PX);
    expect(pinkMeter.voiceLevel).toBe(0);
  });

  it("moves bars independently across scrambled frequency bands for vowels vs sibilants", () => {
    const vowelMeter = new WaveMeter(() => 0);
    const vowel = harmonicBlock([220, 440, 660], 0.15, 128 * 24);
    for (let i = 0; i < 24; i++) {
      vowelMeter.push(vowel.subarray(i * 128, (i + 1) * 128));
      vowelMeter.advance(8);
    }
    const vowelHeights = [...vowelMeter.heights];
    // Low vowel formants drive bands 1 & 2 (bars 5 & 3), leaving high band 10 (bar 4) short.
    expect(vowelHeights[5]).toBeGreaterThan((vowelHeights[4] ?? 0) + 4);
    expect(vowelHeights[3]).toBeGreaterThan((vowelHeights[4] ?? 0) + 4);
    expect(Math.max(...vowelHeights) - Math.min(...vowelHeights)).toBeGreaterThan(5);
    expect(vowelMeter.voiceLevel).toBeGreaterThan(0.4);

    const sibilantMeter = new WaveMeter(() => 0);
    const sibilant = sibilantBlock(rmsFromDb(-22), 128 * 24);
    for (let i = 0; i < 24; i++) {
      sibilantMeter.push(sibilant.subarray(i * 128, (i + 1) * 128));
      sibilantMeter.advance(8);
    }
    const sibilantHeights = [...sibilantMeter.heights];
    // High sibilants drive band 10 (bar 4), leaving low band 0 (bar 1) short.
    expect(sibilantHeights[4]).toBeGreaterThan((sibilantHeights[1] ?? 0) + 4);
    expect(Math.max(...sibilantHeights) - Math.min(...sibilantHeights)).toBeGreaterThan(5);
  });

  it("adds voice-proportional organic jitter during speech and zero jitter in silence", () => {
    const quietZero = new WaveMeter(() => 0);
    const quietMax = new WaveMeter(() => 1);
    const silence = new Float32Array(128);
    for (let i = 0; i < 10; i++) {
      quietZero.push(silence);
      quietZero.advance(8);
      quietMax.push(silence);
      quietMax.advance(8);
    }
    expect([...quietZero.heights]).toEqual([...quietMax.heights]);

    const speechZero = new WaveMeter(() => 0);
    const speechMax = new WaveMeter(() => 1);
    const vowel = harmonicBlock([220, 440, 660], 0.12, 128 * 20);
    for (let i = 0; i < 20; i++) {
      const slice = vowel.subarray(i * 128, (i + 1) * 128);
      speechZero.push(slice);
      speechZero.advance(8);
      speechMax.push(slice);
      speechMax.advance(8);
    }
    // Non-dominant band 10 (bar 4) gets bounded organic lift (~0.15 * env) when rng() === 1.
    expect(speechMax.heights[4]).toBeGreaterThan((speechZero.heights[4] ?? 0) + 0.5);
    expect((speechMax.heights[4] ?? 0) - (speechZero.heights[4] ?? 0)).toBeLessThan(2.5);
  });

  it("animates all 11 bars independently across real speech without expanding as a uniform block", () => {
    const speech = loadAskNotSpeech();

    const normal = measureRealSpeech(speech, -26);
    expect(normal.voicedFrames).toBeGreaterThan(100);
    expect(normal.flatPct).toBe(0);
    // Every bar participates over the sentence, and per-frame spread stays genuinely varied.
    expect(Math.min(...normal.barPeaks)).toBeGreaterThan(8);
    expect(normal.meanSpreadPx).toBeGreaterThan(3.5);

    const soft = measureRealSpeech(speech, -35);
    expect(soft.flatPct).toBeLessThan(10);
    expect(Math.max(...soft.barPeaks)).toBeGreaterThan(6.5);
  });

  it("tracks loudness monotonically in one take and recovers immediately after loud speech", () => {
    const meter = new WaveMeter(() => 0.5);
    let sampleOffset = 0;
    const feedLevel = (db: number, blocks: number) => {
      const pcm = harmonicBlock([220, 440, 660, 1200], rmsFromDb(db), 128 * blocks, sampleOffset);
      sampleOffset += 128 * blocks;
      for (let i = 0; i < blocks; i++) {
        meter.push(pcm.subarray(i * 128, (i + 1) * 128));
        meter.advance(8);
      }
      return mean([...meter.heights]);
    };

    const softMean = feedLevel(-32, 30);
    const normalMean = feedLevel(-24, 30);
    const loudMean = feedLevel(-16, 30);
    const recoveredMean = feedLevel(-32, 45);

    expect(softMean).toBeGreaterThan(BAR_MIN_PX + 1);
    expect(normalMean).toBeGreaterThan(softMean + 1);
    expect(loudMean).toBeGreaterThan(normalMean + 1);
    expect(Math.abs(recoveredMean - softMean)).toBeLessThan(0.8);
  });

  it("decays an elevated noise floor during digital silence so soft speech still expands", () => {
    const meter = new WaveMeter(() => 0);
    for (let i = 0; i < 20; i++) {
      meter.push(noiseBlock(0.04, 128, 0x2000 + i * 31));
      meter.advance(8);
    }
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);

    for (let i = 0; i < 50; i++) {
      meter.push(new Float32Array(128));
      meter.advance(8);
    }

    const soft = harmonicBlock([220, 440, 900, 1800], rmsFromDb(-32), 128 * 25);
    for (let i = 0; i < 25; i++) {
      meter.push(soft.subarray(i * 128, (i + 1) * 128));
      meter.advance(8);
    }
    expect(Math.max(...meter.heights)).toBeGreaterThan(BAR_MIN_PX + 2.5);
  });

  it("preserves an 8 ms burst across a 16 ms frame even when followed by silence", () => {
    const meter = new WaveMeter(() => 0);
    const burst = harmonicBlock([220, 440, 660], 0.2, 256);
    meter.push(burst.subarray(0, 128));
    meter.push(burst.subarray(128, 256));
    meter.push(new Float32Array(128));
    meter.push(new Float32Array(128));

    meter.advance(16);
    expect(Math.max(...meter.heights)).toBeGreaterThan(BAR_MIN_PX + 2.5);
    expect(meter.voiceLevel).toBeGreaterThan(0.15);

    meter.push(new Float32Array(128));
    meter.push(new Float32Array(128));
    for (let i = 0; i < 45; i++) meter.advance(16);
    expect(meter.settled).toBe(true);
  });

  it("soft-knees loud peaks without clipping above BAR_MAX_PX", () => {
    const meter = new WaveMeter(() => 0.5);
    for (let i = 0; i < 24; i++) {
      meter.push(sineBlock(250, 0.7, 128, i * 128));
      meter.advance(8);
    }
    const peak = Math.max(...meter.heights);
    expect(peak).toBeGreaterThan(14);
    expect(peak).toBeLessThanOrEqual(BAR_MAX_PX);
  });

  it("decays smoothly after release, clamps huge dt spikes and snaps on reset", () => {
    const meter = new WaveMeter(() => 0);
    for (let i = 0; i < 20; i++) {
      meter.push(sineBlock(250, 0.25, 128, i * 128));
      meter.advance(8);
    }
    const activePeak = Math.max(...meter.heights);
    expect(activePeak).toBeGreaterThan(10);

    meter.release();
    expect(meter.advance(0)).toBe(true);
    expect(meter.advance(-10)).toBe(true);
    expect(meter.advance(Number.NaN)).toBe(true);

    const stillMoving = meter.advance(5_000);
    expect(stillMoving).toBe(true);
    expect(Math.max(...meter.heights)).toBeGreaterThan(BAR_MIN_PX);
    expect(Math.max(...meter.heights)).toBeLessThan(activePeak);

    for (let i = 0; i < 45; i++) meter.advance(16);
    expect(meter.settled).toBe(true);
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);
    expect(meter.voiceLevel).toBe(0);

    meter.push(sineBlock(250, 0.25, 256));
    meter.advance(32);
    expect(meter.settled).toBe(false);
    meter.reset();
    expect(meter.settled).toBe(true);
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);
    expect(meter.voiceLevel).toBe(0);
  });
});

describe("WaveDriver", () => {
  it("paints bar heights directly on animation frames and exposes live voice level", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame } = stubDomEnvironment();
    const driver = new WaveDriver();
    driver.bind(container);

    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);
    expect(driver.voice.level).toBe(0);

    for (let i = 0; i < 16; i++) {
      driver.push(sineBlock(250, 0.2, 128, i * 128));
      stepFrame(8);
    }

    const heights = bars.map((bar) => parseFloat(bar.style.height));
    expect(Math.max(...heights)).toBeGreaterThan(9);
    expect(driver.voice.level).toBeGreaterThan(0.5);

    driver.release();
    for (let i = 0; i < 40; i++) stepFrame(16);
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);
    expect(driver.voice.level).toBe(0);

    driver.dispose();
  });

  it("shimmers gently while listening in silence and stops rAF once listening ends", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame, pendingFrames } = stubDomEnvironment();
    const driver = new WaveDriver();
    driver.bind(container);

    driver.setListening(true);
    stepFrame(16);
    const heightsA = bars.map((bar) => parseFloat(bar.style.height));
    expect(Math.max(...heightsA)).toBeGreaterThan(BAR_MIN_PX + 0.3);
    expect(Math.max(...heightsA)).toBeLessThanOrEqual(4.1);
    expect(Math.max(...heightsA) - Math.min(...heightsA)).toBeGreaterThan(0.2);

    stepFrame(240);
    const heightsB = bars.map((bar) => parseFloat(bar.style.height));
    expect(heightsB).not.toEqual(heightsA);

    driver.setListening(false);
    stepFrame(16);
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);
    expect(pendingFrames()).toBe(0);

    driver.dispose();
  });

  it("disables idle shimmer and throttles DOM writes under prefers-reduced-motion", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame, pendingFrames } = stubDomEnvironment(true);
    const driver = new WaveDriver();
    driver.bind(container);

    driver.setListening(true);
    expect(pendingFrames()).toBe(0);
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);

    let writes = 0;
    const targetBar = bars[5];
    if (!targetBar) throw new Error("missing bar");
    let current = targetBar.style.height;
    Object.defineProperty(targetBar.style, "height", {
      configurable: true,
      get: () => current,
      set: (value: string) => {
        writes += 1;
        current = value;
      },
    });

    for (let i = 0; i < 40; i++) {
      driver.push(sineBlock(250, 0.2, 128, i * 128));
      stepFrame(8);
    }
    expect(writes).toBeLessThanOrEqual(4);
    expect(parseFloat(current)).toBeGreaterThan(8);

    driver.release();
    for (let i = 0; i < 45; i++) stepFrame(16);
    expect(current).toBe("3.0px");

    driver.dispose();
  });

  it("freezes live heights for closing animation and resets cleanly for the next take", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame } = stubDomEnvironment();
    const driver = new WaveDriver();
    driver.bind(container);

    for (let i = 0; i < 16; i++) {
      driver.push(sineBlock(250, 0.25, 128, i * 128));
      stepFrame(8);
    }
    const beforeFreeze = bars.map((bar) => bar.style.height);
    expect(Math.max(...beforeFreeze.map(parseFloat))).toBeGreaterThan(10);

    driver.freeze();
    driver.push(new Float32Array(256));
    for (let i = 0; i < 20; i++) stepFrame(16);
    expect(bars.map((bar) => bar.style.height)).toEqual(beforeFreeze);

    driver.reset();
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);

    for (let i = 0; i < 16; i++) {
      driver.push(sineBlock(250, 0.25, 128, i * 128));
      stepFrame(8);
    }
    expect(Math.max(...bars.map((bar) => parseFloat(bar.style.height)))).toBeGreaterThan(10);

    driver.dispose();
  });

  it("unfreezes after a closing freeze without interrupting an active take", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame } = stubDomEnvironment();
    const driver = new WaveDriver();
    driver.bind(container);

    for (let i = 0; i < 16; i++) {
      driver.push(sineBlock(250, 0.25, 128, i * 128));
      stepFrame(8);
    }
    const activeHeights = bars.map((bar) => bar.style.height);
    driver.unfreeze();
    expect(bars.map((bar) => bar.style.height)).toEqual(activeHeights);

    driver.freeze();
    driver.push(sineBlock(250, 0.25, 256));
    stepFrame(16);
    expect(bars.map((bar) => bar.style.height)).toEqual(activeHeights);

    driver.unfreeze();
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);

    for (let i = 0; i < 16; i++) {
      driver.push(sineBlock(250, 0.25, 128, i * 128));
      stepFrame(8);
    }
    expect(Math.max(...bars.map((bar) => parseFloat(bar.style.height)))).toBeGreaterThan(10);

    driver.dispose();
  });

  it("ignores audio after dispose", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame } = stubDomEnvironment();
    const driver = new WaveDriver();
    driver.bind(container);
    driver.dispose();

    driver.push(sineBlock(250, 0.3, 256));
    for (let i = 0; i < 6; i++) stepFrame(16);
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);
    expect(driver.voice.level).toBe(0);
  });
});
