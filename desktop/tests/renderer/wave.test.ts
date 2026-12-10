// Pure DSP and frame-driver tests for the capsule's 14-bar voice waveform.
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

function sineBlock(freqHz: number, rms: number, length = 256, offset = 0): Float32Array {
  const amp = rms * Math.SQRT2;
  const pcm = new Float32Array(length);
  for (let i = 0; i < length; i++) {
    pcm[i] = amp * Math.sin((2 * Math.PI * freqHz * (offset + i)) / SAMPLE_RATE);
  }
  return pcm;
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

  it("places low bands at the center and high bands on the outer edges", () => {
    const low = Array.from({ length: BAR_COUNT }, (_, i) => (i === 0 ? 1 : 0));
    const high = Array.from({ length: BAR_COUNT }, (_, i) => (i === BAR_COUNT - 1 ? 1 : 0));

    const lowBars = barHeights(low);
    const highBars = barHeights(high);

    expect(lowBars[6]).toBe(BAR_MAX_PX);
    expect(lowBars[0]).toBe(BAR_MIN_PX);
    expect(lowBars[13]).toBe(BAR_MIN_PX);

    expect(highBars[13]).toBe(BAR_MAX_PX);
    expect(highBars[6]).toBe(BAR_MIN_PX);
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

  it("rejects DC offset, 62.5 Hz hum and broadband room noise up to 0.04 RMS", () => {
    const meter = new WaveMeter();

    meter.push(new Float32Array(256).fill(0.5));
    meter.advance(32);
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);
    expect(meter.voiceLevel).toBe(0);

    meter.push(sineBlock(62.5, 0.02, 256));
    meter.advance(32);
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);

    for (let block = 0; block < 20; block++) {
      meter.push(noiseBlock(0.04, 128, 0x1000 + block * 97));
      meter.advance(8);
    }
    expect(Math.max(...meter.heights)).toBe(BAR_MIN_PX);
    expect(meter.voiceLevel).toBe(0);
  });

  it("maps 220 Hz fundamentals to center bars and 4500 Hz sibilants to outer bars", () => {
    const lowMeter = new WaveMeter();
    for (let i = 0; i < 16; i++) {
      lowMeter.push(sineBlock(220, 0.15, 128, i * 128));
      lowMeter.advance(8);
    }
    const lowCenter = Math.max(lowMeter.heights[5] ?? 0, lowMeter.heights[7] ?? 0);
    const lowOuter = Math.max(lowMeter.heights[0] ?? 0, lowMeter.heights[13] ?? 0);
    expect(lowCenter).toBeGreaterThanOrEqual(10);
    expect(lowCenter).toBeLessThanOrEqual(12.5);
    expect(lowOuter).toBe(BAR_MIN_PX);
    expect(lowMeter.voiceLevel).toBeGreaterThan(0.5);

    const highMeter = new WaveMeter();
    for (let i = 0; i < 16; i++) {
      highMeter.push(sineBlock(4500, 0.15, 128, i * 128));
      highMeter.advance(8);
    }
    const highCenter = Math.max(highMeter.heights[6] ?? 0, highMeter.heights[7] ?? 0);
    const highOuter = Math.max(highMeter.heights[0] ?? 0, highMeter.heights[13] ?? 0);
    expect(highOuter).toBeGreaterThanOrEqual(8);
    expect(highCenter).toBe(BAR_MIN_PX);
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
