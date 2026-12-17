// Pure DSP and frame-driver tests for the capsule's 14-bar voice waveform.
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
} from "../../src/renderer/app/capsule/wave";

function mean(values: readonly number[]): number {
  let sum = 0;
  for (const v of values) sum += v;
  return values.length > 0 ? sum / values.length : 0;
}

function centerOuterMeans(heights: readonly number[]): { center: number; outer: number } {
  return {
    center: mean(heights.slice(5, 9)),
    outer: mean([...heights.slice(0, 2), ...heights.slice(12)]),
  };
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

  const meter = new WaveMeter();
  const block = new Float32Array(blockLen);
  const barSums = new Float64Array(BAR_COUNT);
  let voicedFrames = 0;
  let flatVoicedFrames = 0;
  let activeBarsSum = 0;

  for (let b = 0; b < blockCount; b++) {
    const base = b * blockLen;
    for (let i = 0; i < blockLen; i++) block[i] = (raw[base + i] ?? 0) * scale;
    meter.push(block);
    meter.advance(8);
    if ((blockRms[b] ?? 0) > fileRms * 0.25) {
      voicedFrames += 1;
      let activeBars = 0;
      for (let bar = 0; bar < BAR_COUNT; bar++) {
        const h = meter.heights[bar] ?? BAR_MIN_PX;
        barSums[bar] = (barSums[bar] ?? 0) + h;
        if (h > BAR_MIN_PX + 0.2) activeBars += 1;
      }
      if (activeBars === 0) flatVoicedFrames += 1;
      activeBarsSum += activeBars;
    }
  }
  const barMeans = Array.from(barSums, (sum) => sum / Math.max(1, voicedFrames));
  return {
    voicedFrames,
    flatPct: (flatVoicedFrames / Math.max(1, voicedFrames)) * 100,
    meanActiveBars: activeBarsSum / Math.max(1, voicedFrames),
    barMeans,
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
  return { container, bars, stepFrame };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("barHeights", () => {
  it("maps all-zero and all-one band vectors to rest and lane ceiling", () => {
    expect(barHeights(Array.from({ length: BAR_COUNT }, () => 0))).toEqual(
      Array.from({ length: BAR_COUNT }, () => BAR_MIN_PX),
    );
    expect(barHeights(Array.from({ length: BAR_COUNT }, () => 1))).toEqual(
      Array.from({ length: BAR_COUNT }, () => BAR_MAX_PX),
    );
  });

  it("places lower bands toward the center and higher bands toward the outer edges", () => {
    const lowHeavy = Array.from({ length: BAR_COUNT }, (_, i) => 1 - (i / (BAR_COUNT - 1)) * 0.8);
    const highHeavy = Array.from(
      { length: BAR_COUNT },
      (_, i) => 0.2 + (i / (BAR_COUNT - 1)) * 0.8,
    );

    const lowBars = barHeights(lowHeavy);
    const highBars = barHeights(highHeavy);

    const lowTilt = centerOuterMeans(lowBars);
    const highTilt = centerOuterMeans(highBars);
    expect(lowTilt.center).toBeGreaterThan(lowTilt.outer);
    expect(highTilt.outer).toBeGreaterThan(highTilt.center);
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
});

describe("WaveMeter", () => {
  it("starts settled at rest and ignores empty or non-finite samples", () => {
    const meter = new WaveMeter();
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
    const dcMeter = new WaveMeter();
    dcMeter.push(new Float32Array(256).fill(0.5));
    dcMeter.advance(32);
    expect(Math.max(...dcMeter.heights)).toBe(BAR_MIN_PX);
    expect(dcMeter.voiceLevel).toBe(0);

    const humMeter = new WaveMeter();
    humMeter.push(sineBlock(62.5, 0.02, 256));
    humMeter.advance(32);
    expect(Math.max(...humMeter.heights)).toBe(BAR_MIN_PX);

    const whiteMeter = new WaveMeter();
    for (let block = 0; block < 20; block++) {
      whiteMeter.push(noiseBlock(0.04, 128, 0x1000 + block * 97));
      whiteMeter.advance(8);
    }
    expect(Math.max(...whiteMeter.heights)).toBe(BAR_MIN_PX);
    expect(whiteMeter.voiceLevel).toBe(0);

    const pinkMeter = new WaveMeter();
    const pink = pinkNoiseStream(0.04, 128 * 30);
    for (let block = 0; block < 30; block++) {
      pinkMeter.push(pink.subarray(block * 128, (block + 1) * 128));
      pinkMeter.advance(8);
    }
    expect(Math.max(...pinkMeter.heights)).toBe(BAR_MIN_PX);
    expect(pinkMeter.voiceLevel).toBe(0);
  });

  it("expands all 14 bars across vowels and broadband sibilants while tilting center vs outer", () => {
    const vowelMeter = new WaveMeter();
    const vowel = harmonicBlock([220, 440, 660], 0.15, 128 * 20);
    for (let i = 0; i < 20; i++) {
      vowelMeter.push(vowel.subarray(i * 128, (i + 1) * 128));
      vowelMeter.advance(8);
    }
    const vowelHeights = [...vowelMeter.heights];
    const vowelTilt = centerOuterMeans(vowelHeights);
    expect(Math.min(...vowelHeights)).toBeGreaterThan(BAR_MIN_PX + 1.5);
    expect(vowelTilt.center).toBeGreaterThan(vowelTilt.outer);
    expect(vowelMeter.voiceLevel).toBeGreaterThan(0.4);

    const sibilantMeter = new WaveMeter();
    const sibilant = sibilantBlock(rmsFromDb(-22), 128 * 24);
    for (let i = 0; i < 24; i++) {
      sibilantMeter.push(sibilant.subarray(i * 128, (i + 1) * 128));
      sibilantMeter.advance(8);
    }
    const sibilantHeights = [...sibilantMeter.heights];
    const sibilantTilt = centerOuterMeans(sibilantHeights);
    expect(Math.min(...sibilantHeights)).toBeGreaterThan(BAR_MIN_PX + 1);
    expect(sibilantTilt.outer).toBeGreaterThan(sibilantTilt.center);
  });

  it("activates all 14 bars across real speech at normal and soft levels without a center hole", () => {
    const speech = loadAskNotSpeech();

    const normal = measureRealSpeech(speech, -26);
    expect(normal.voicedFrames).toBeGreaterThan(100);
    expect(normal.flatPct).toBe(0);
    expect(normal.meanActiveBars).toBeGreaterThanOrEqual(13);
    const overallMean = mean(normal.barMeans);
    const centerMean = mean([normal.barMeans[6] ?? 0, normal.barMeans[7] ?? 0]);
    expect(centerMean).toBeGreaterThan(overallMean * 0.75);
    expect(Math.min(...normal.barMeans)).toBeGreaterThan(BAR_MIN_PX + 2);

    const soft = measureRealSpeech(speech, -35);
    expect(soft.meanActiveBars).toBeGreaterThanOrEqual(10);
    expect(soft.flatPct).toBeLessThan(10);
  });

  it("tracks loudness monotonically in one take and recovers immediately after loud speech", () => {
    const meter = new WaveMeter();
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

    const softMean = feedLevel(-32, 25);
    const normalMean = feedLevel(-24, 25);
    const loudMean = feedLevel(-16, 25);
    const recoveredMean = feedLevel(-32, 35);

    expect(softMean).toBeGreaterThan(BAR_MIN_PX + 1);
    expect(normalMean).toBeGreaterThan(softMean + 1);
    expect(loudMean).toBeGreaterThan(normalMean + 1);
    expect(Math.abs(recoveredMean - softMean)).toBeLessThan(0.5);
  });

  it("decays an elevated noise floor during digital silence so soft speech still expands", () => {
    const meter = new WaveMeter();
    for (let i = 0; i < 20; i++) {
      meter.push(noiseBlock(0.04, 128, 0x2000 + i * 31));
      meter.advance(8);
    }
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);

    for (let i = 0; i < 50; i++) {
      meter.push(new Float32Array(128));
      meter.advance(8);
    }

    const soft = harmonicBlock([220, 440, 660, 1200], rmsFromDb(-32), 128 * 25);
    for (let i = 0; i < 25; i++) {
      meter.push(soft.subarray(i * 128, (i + 1) * 128));
      meter.advance(8);
    }
    expect(Math.min(...meter.heights)).toBeGreaterThan(BAR_MIN_PX + 1);
  });

  it("preserves an 8 ms burst across a 16 ms frame even when followed by silence", () => {
    const meter = new WaveMeter();
    const burst = harmonicBlock([220, 440, 660], 0.2, 256);
    meter.push(burst.subarray(0, 128));
    meter.push(burst.subarray(128, 256));
    meter.push(new Float32Array(128));
    meter.push(new Float32Array(128));

    meter.advance(16);
    expect(Math.max(...meter.heights)).toBeGreaterThan(BAR_MIN_PX + 2);
    expect(meter.voiceLevel).toBeGreaterThan(0.15);

    meter.push(new Float32Array(128));
    meter.push(new Float32Array(128));
    for (let i = 0; i < 40; i++) meter.advance(16);
    expect(meter.settled).toBe(true);
  });

  it("soft-knees loud peaks without clipping below BAR_MAX_PX", () => {
    const meter = new WaveMeter();
    for (let i = 0; i < 20; i++) {
      meter.push(sineBlock(250, 0.7, 128, i * 128));
      meter.advance(8);
    }
    const peak = Math.max(...meter.heights);
    expect(peak).toBeGreaterThan(13);
    expect(peak).toBeLessThanOrEqual(BAR_MAX_PX);
  });

  it("decays smoothly after release, clamps huge dt spikes and snaps on reset", () => {
    const meter = new WaveMeter();
    for (let i = 0; i < 16; i++) {
      meter.push(sineBlock(250, 0.25, 128, i * 128));
      meter.advance(8);
    }
    const activePeak = Math.max(...meter.heights);
    expect(activePeak).toBeGreaterThan(10);

    meter.release();
    expect(meter.advance(0)).toBe(true);
    expect(meter.advance(-10)).toBe(true);
    expect(meter.advance(Number.NaN)).toBe(true);

    // Clamping dtMs to 100 ms keeps a 5000 ms jump decaying smoothly instead of snapping.
    const stillMoving = meter.advance(5_000);
    expect(stillMoving).toBe(true);
    expect(Math.max(...meter.heights)).toBeGreaterThan(BAR_MIN_PX);
    expect(Math.max(...meter.heights)).toBeLessThan(activePeak);

    for (let i = 0; i < 40; i++) meter.advance(16);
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

    for (let i = 0; i < 12; i++) {
      driver.push(sineBlock(250, 0.2, 128, i * 128));
      stepFrame(8);
    }

    const heights = bars.map((bar) => parseFloat(bar.style.height));
    expect(Math.max(...heights)).toBeGreaterThan(9);
    expect(driver.voice.level).toBeGreaterThan(0.5);

    driver.release();
    for (let i = 0; i < 30; i++) stepFrame(16);
    expect(bars.every((bar) => bar.style.height === "3.0px")).toBe(true);
    expect(driver.voice.level).toBe(0);

    driver.dispose();
  });

  it("freezes live heights for closing animation and resets cleanly for the next take", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame } = stubDomEnvironment();
    const driver = new WaveDriver();
    driver.bind(container);

    for (let i = 0; i < 12; i++) {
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

    for (let i = 0; i < 12; i++) {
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

    for (let i = 0; i < 12; i++) {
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

    for (let i = 0; i < 12; i++) {
      driver.push(sineBlock(250, 0.25, 128, i * 128));
      stepFrame(8);
    }
    expect(Math.max(...bars.map((bar) => parseFloat(bar.style.height)))).toBeGreaterThan(10);

    driver.dispose();
  });

  it("throttles DOM writes under prefers-reduced-motion while still painting final rest", () => {
    vi.useFakeTimers();
    const { container, bars, stepFrame } = stubDomEnvironment(true);
    const driver = new WaveDriver();
    driver.bind(container);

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
    for (let i = 0; i < 40; i++) stepFrame(16);
    expect(current).toBe("3.0px");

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
