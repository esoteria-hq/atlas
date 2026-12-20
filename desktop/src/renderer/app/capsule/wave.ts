// The capsule's live 11-bar fine organic voice waveform: 16 kHz speech bands in scrambled order,
// voice-proportional organic jitter, subtle idle shimmer, peak-hold and frame-driven DOM updates.
import { onReducedMotionChange, prefersReducedMotion } from "../../lib/reduced-motion";
import { type Cancel, nextFrame } from "../../lib/timers";

export const BAR_COUNT = 11;
export const BAR_MIN_PX = 3;
export const BAR_MAX_PX = 16;
export const SAMPLE_RATE = 16_000;

const FFT_SIZE = 256;
const FFT_MASK = FFT_SIZE - 1;
const SPEECH_LO_BIN = 2;
const SPEECH_HI_BIN = 96;
const POWER_EPS = 1e-12;

interface BiquadCoeffs {
  readonly b0: number;
  readonly a1: number;
  readonly a2: number;
}

function highPassBiquad(fcHz: number, q: number): BiquadCoeffs {
  const w0 = (2 * Math.PI * fcHz) / SAMPLE_RATE;
  const cosW0 = Math.cos(w0);
  const alpha = Math.sin(w0) / (2 * q);
  const a0 = 1 + alpha;
  return {
    b0: (1 + cosW0) / 2 / a0,
    a1: (-2 * cosW0) / a0,
    a2: (1 - alpha) / a0,
  };
}

// 4th-order Butterworth HPF at 95 Hz removes DC drift and 50/60 Hz hum before speech analysis.
const HPF_STAGE_1 = highPassBiquad(95, 0.5411961);
const HPF_STAGE_2 = highPassBiquad(95, 1.30656296);

const MACRO6: readonly (readonly [lo: number, hi: number])[] = [
  [2, 5],
  [6, 11],
  [12, 21],
  [22, 37],
  [38, 63],
  [64, 96],
];

// 11 log-spaced speech frequency bands across bins 2..96 (125 Hz..6000 Hz at 62.5 Hz/bin).
const BAND_BINS: readonly (readonly [lo: number, hi: number])[] = [
  [2, 3],
  [4, 5],
  [6, 7],
  [8, 10],
  [11, 13],
  [14, 17],
  [18, 22],
  [23, 29],
  [30, 38],
  [39, 53],
  [54, 96],
];

// Speech rolloff tilt per band (including narrow-band width compensation) so all 11 bars dance.
const BAND_TILT_DB: readonly number[] = [3.5, 3.5, 3.5, 4, 5, 6.5, 8, 9.5, 11.5, 13.5, 18];

// Scrambled bar-to-band map so adjacent bars move organically rather than as a uniform block.
const BAR_TO_BAND: readonly number[] = [4, 0, 8, 2, 10, 1, 6, 9, 3, 7, 5];

const NOISE_FLOOR_MIN_DB = -60;
const NOISE_FLOOR_MAX_DB = -24;
const SILENCE_DB = -75;
const NOISE_FLOOR_DOWN_TAU_MS = 100;
const NOISE_FLOOR_UP_FAST_TAU_MS = 20;
const NOISE_FLOOR_UP_SLOW_TAU_MS = 60;
const LOUD_FLOOR_DB = -48;
const LOUD_CEIL_DB = -5;
const LOUD_GAMMA = 1.35;
const BAND_FLOOR_DB = -54;
const BAND_CEIL_DB = -12;
const BAND_FLOOR_OFFSET_DB = 4;
const BAND_GAMMA = 1.25;
const GATE_MARGIN_DB = 5.5;
const GATE_WIDTH_DB = 6;
const FLAT_PENALTY_MAX_DB = 12;
const JITTER_SCALE = 0.15;
const KNEE = 0.8;

const ATTACK_TAU_MS = 20;
const RELEASE_TAU_MS = 58;
const VOICE_ATTACK_TAU_MS = 18;
const VOICE_RELEASE_TAU_MS = 60;
const MAX_DT_MS = 100;
const SETTLE_EPSILON = 0.005;
const REDUCED_MOTION_INTERVAL_MS = 150;

const HANN = new Float64Array(FFT_SIZE);
let WINDOW_POWER = 0;
for (let i = 0; i < FFT_SIZE; i++) {
  const w = 0.5 * (1 - Math.cos((2 * Math.PI * i) / FFT_SIZE));
  HANN[i] = w;
  WINDOW_POWER += w * w;
}
const PARSEVAL_NORM = 2 / (FFT_SIZE * WINDOW_POWER);

const BIT_REVERSAL = new Uint16Array(FFT_SIZE);
for (let i = 1, j = 0; i < FFT_SIZE; i++) {
  let bit = FFT_SIZE >> 1;
  while (j & bit) {
    j ^= bit;
    bit >>= 1;
  }
  j ^= bit;
  BIT_REVERSAL[i] = j;
}

export interface VoiceFrame {
  readonly level: number;
}

function clampUnit(value: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
}

function clampSample(sample: number): number {
  if (!Number.isFinite(sample)) return 0;
  return Math.max(-1, Math.min(1, sample));
}

function softKnee(value: number): number {
  if (!Number.isFinite(value) || value <= 0) return 0;
  if (value <= KNEE) return value;
  const headroom = 1 - KNEE;
  return KNEE + headroom * (1 - Math.exp(-(value - KNEE) / headroom));
}

function fft256(re: Float64Array, im: Float64Array): void {
  for (let i = 1; i < FFT_SIZE; i++) {
    const j = BIT_REVERSAL[i] ?? 0;
    if (i < j) {
      const tr = re[i] ?? 0;
      const ti = im[i] ?? 0;
      re[i] = re[j] ?? 0;
      im[i] = im[j] ?? 0;
      re[j] = tr;
      im[j] = ti;
    }
  }
  for (let len = 2; len <= FFT_SIZE; len <<= 1) {
    const half = len >> 1;
    const angle = (-2 * Math.PI) / len;
    const wRe = Math.cos(angle);
    const wIm = Math.sin(angle);
    for (let start = 0; start < FFT_SIZE; start += len) {
      let cRe = 1;
      let cIm = 0;
      for (let j = 0; j < half; j++) {
        const uIdx = start + j;
        const vIdx = uIdx + half;
        const uRe = re[uIdx] ?? 0;
        const uIm = im[uIdx] ?? 0;
        const vr = re[vIdx] ?? 0;
        const vi = im[vIdx] ?? 0;
        const tRe = vr * cRe - vi * cIm;
        const tIm = vr * cIm + vi * cRe;
        re[uIdx] = uRe + tRe;
        im[uIdx] = uIm + tIm;
        re[vIdx] = uRe - tRe;
        im[vIdx] = uIm - tIm;
        const nextRe = cRe * wRe - cIm * wIm;
        cIm = cRe * wIm + cIm * wRe;
        cRe = nextRe;
      }
    }
  }
}

/** Maps 11 normalized band levels [0, 1] into scrambled BAR_TO_BAND heights. */
export function barHeights(bands: readonly number[]): number[] {
  const span = BAR_MAX_PX - BAR_MIN_PX;
  return BAR_TO_BAND.map((band) => BAR_MIN_PX + clampUnit(bands[band] ?? 0) * span);
}

/** Subtle listening-mode shimmer in [0, 0.08] so the 11 bars feel alive even in silence. */
export function idleShimmer(nowMs: number, barIndex: number): number {
  return Math.sin(nowMs / 300 + barIndex * 1.2) * 0.04 + 0.04;
}

/** Pure 16 kHz PCM analyzer and envelope smoother with zero hot-path allocations. */
export class WaveMeter {
  readonly heights = new Float64Array(BAR_COUNT);
  private readonly rng: () => number;
  private readonly ring = new Float32Array(FFT_SIZE);
  private readonly re = new Float64Array(FFT_SIZE);
  private readonly im = new Float64Array(FFT_SIZE);
  private readonly power = new Float64Array(SPEECH_HI_BIN + 1);
  private readonly bandLevels = new Float64Array(BAR_COUNT);
  private readonly latestTargets = new Float64Array(BAR_COUNT);
  private readonly pendingTargets = new Float64Array(BAR_COUNT);
  private readonly levels = new Float64Array(BAR_COUNT);
  private writePos = 0;
  private hpfPrimed = false;
  private x1a = 0;
  private x2a = 0;
  private y1a = 0;
  private y2a = 0;
  private x1b = 0;
  private x2b = 0;
  private y1b = 0;
  private y2b = 0;
  private noiseFloorDb = NOISE_FLOOR_MIN_DB;
  private floorPrimed = false;
  private hasPending = false;
  private latestVoiceTarget = 0;
  private pendingVoiceTarget = 0;
  private _voiceLevel = 0;

  constructor(rng: () => number = Math.random) {
    this.rng = rng;
    this.heights.fill(BAR_MIN_PX);
  }

  get voiceLevel(): number {
    return this._voiceLevel;
  }

  get settled(): boolean {
    if (this._voiceLevel !== 0 || this.latestVoiceTarget !== 0 || this.hasPending) return false;
    for (let i = 0; i < BAR_COUNT; i++) {
      if ((this.levels[i] ?? 0) !== 0 || (this.latestTargets[i] ?? 0) !== 0) return false;
    }
    return true;
  }

  push(pcm: Float32Array): void {
    if (pcm.length === 0) return;
    let pos = this.writePos;
    for (const rawSample of pcm) {
      const x = clampSample(rawSample);
      if (!this.hpfPrimed) {
        // Prime stage-1 input history with the initial sample so constant DC produces exact zero.
        this.x1a = x;
        this.x2a = x;
        this.y1a = 0;
        this.y2a = 0;
        this.x1b = 0;
        this.x2b = 0;
        this.y1b = 0;
        this.y2b = 0;
        this.hpfPrimed = true;
      }
      const y1 =
        HPF_STAGE_1.b0 * (x - 2 * this.x1a + this.x2a) -
        HPF_STAGE_1.a1 * this.y1a -
        HPF_STAGE_1.a2 * this.y2a;
      this.x2a = this.x1a;
      this.x1a = x;
      this.y2a = this.y1a;
      this.y1a = y1;

      const y2 =
        HPF_STAGE_2.b0 * (y1 - 2 * this.x1b + this.x2b) -
        HPF_STAGE_2.a1 * this.y1b -
        HPF_STAGE_2.a2 * this.y2b;
      this.x2b = this.x1b;
      this.x1b = y1;
      this.y2b = this.y1b;
      this.y1b = y2;

      this.ring[pos] = y2;
      pos = (pos + 1) & FFT_MASK;
    }
    this.writePos = pos;

    let ringMean = 0;
    for (let i = 0; i < FFT_SIZE; i++) ringMean += this.ring[i] ?? 0;
    ringMean /= FFT_SIZE;

    for (let i = 0; i < FFT_SIZE; i++) {
      this.re[i] = ((this.ring[(pos + i) & FFT_MASK] ?? 0) - ringMean) * (HANN[i] ?? 0);
      this.im[i] = 0;
    }
    fft256(this.re, this.im);

    let speechPower = 0;
    for (let k = SPEECH_LO_BIN; k <= SPEECH_HI_BIN; k++) {
      const r = this.re[k] ?? 0;
      const m = this.im[k] ?? 0;
      const p = (r * r + m * m) * PARSEVAL_NORM;
      this.power[k] = p;
      speechPower += p;
    }
    const speechDb = 10 * Math.log10(speechPower + POWER_EPS);

    let logPsdSum = 0;
    let linPsdSum = 0;
    for (const [lo, hi] of MACRO6) {
      let sum = 0;
      for (let k = lo; k <= hi; k++) sum += this.power[k] ?? 0;
      const psd = sum / (hi - lo + 1) + POWER_EPS;
      logPsdSum += Math.log(psd);
      linPsdSum += psd;
    }
    const macroFlat = Math.exp(logPsdSum / MACRO6.length) / (linPsdSum / MACRO6.length);

    const blockMs = (pcm.length / SAMPLE_RATE) * 1000;
    if (speechDb > SILENCE_DB) {
      const clampedDb = Math.max(NOISE_FLOOR_MIN_DB, Math.min(NOISE_FLOOR_MAX_DB, speechDb));
      if (!this.floorPrimed) {
        if (macroFlat > 0.35 && speechDb <= NOISE_FLOOR_MAX_DB) {
          this.noiseFloorDb = clampedDb;
        }
        this.floorPrimed = true;
      } else if (clampedDb < this.noiseFloorDb) {
        const alpha = 1 - Math.exp(-blockMs / NOISE_FLOOR_DOWN_TAU_MS);
        this.noiseFloorDb += (clampedDb - this.noiseFloorDb) * alpha;
      } else if (macroFlat > 0.35 && speechDb <= NOISE_FLOOR_MAX_DB) {
        const tauUp = macroFlat > 0.6 ? NOISE_FLOOR_UP_FAST_TAU_MS : NOISE_FLOOR_UP_SLOW_TAU_MS;
        const alpha = 1 - Math.exp(-blockMs / tauUp);
        this.noiseFloorDb += (clampedDb - this.noiseFloorDb) * alpha;
      }
    } else if (this.floorPrimed) {
      const alpha = 1 - Math.exp(-blockMs / NOISE_FLOOR_DOWN_TAU_MS);
      this.noiseFloorDb += (NOISE_FLOOR_MIN_DB - this.noiseFloorDb) * alpha;
    }

    const flatPenaltyDb = FLAT_PENALTY_MAX_DB * clampUnit((macroFlat - 0.55) / 0.3);
    const gateDb = Math.max(LOUD_FLOOR_DB, this.noiseFloorDb + GATE_MARGIN_DB) + flatPenaltyDb;
    const snrDb = speechDb - gateDb;
    let smoothGate = 0;
    let env = 0;
    if (snrDb > 0) {
      const g = Math.min(1, snrDb / GATE_WIDTH_DB);
      smoothGate = g * g * (3 - 2 * g);
      const norm = Math.max(0, (speechDb - LOUD_FLOOR_DB) / (LOUD_CEIL_DB - LOUD_FLOOR_DB));
      env = smoothGate * Math.pow(norm, LOUD_GAMMA);
    }

    if (env > 0) {
      const bandFloorDb = Math.max(BAND_FLOOR_DB, this.noiseFloorDb - BAND_FLOOR_OFFSET_DB);
      const bandSpanDb = Math.max(1, BAND_CEIL_DB - bandFloorDb);
      for (let band = 0; band < BAR_COUNT; band++) {
        const range = BAND_BINS[band];
        const lo = range ? range[0] : SPEECH_LO_BIN;
        const hi = range ? range[1] : SPEECH_LO_BIN;
        let bandPower = 0;
        for (let k = lo; k <= hi; k++) bandPower += this.power[k] ?? 0;
        const db = 10 * Math.log10(bandPower + POWER_EPS) + (BAND_TILT_DB[band] ?? 0);
        const normBand = Math.max(0, (db - bandFloorDb) / bandSpanDb);
        this.bandLevels[band] = smoothGate * Math.pow(normBand, BAND_GAMMA);
      }

      for (let bar = 0; bar < BAR_COUNT; bar++) {
        const band = BAR_TO_BAND[bar] ?? 0;
        const bandLevel = this.bandLevels[band] ?? 0;
        const jitter = clampUnit(this.rng()) * JITTER_SCALE * env;
        this.latestTargets[bar] = softKnee(bandLevel + jitter);
      }
      this.latestVoiceTarget = softKnee(env);
    } else {
      this.latestTargets.fill(0);
      this.latestVoiceTarget = 0;
    }

    // Hold 8 ms worklet peaks with release decay across 16 ms animation frames.
    const barDecay = Math.exp(-blockMs / RELEASE_TAU_MS);
    const voiceDecay = Math.exp(-blockMs / VOICE_RELEASE_TAU_MS);
    const heldVoice = Math.max(this.pendingVoiceTarget * voiceDecay, this.latestVoiceTarget);
    this.pendingVoiceTarget = heldVoice;
    let anyPending = heldVoice > 0;
    for (let bar = 0; bar < BAR_COUNT; bar++) {
      const held = Math.max(
        (this.pendingTargets[bar] ?? 0) * barDecay,
        this.latestTargets[bar] ?? 0,
      );
      this.pendingTargets[bar] = held;
      if (held > 0) anyPending = true;
    }
    this.hasPending = anyPending;
  }

  /** Clears incoming audio and zeroes targets while letting current bars decay smoothly to rest. */
  release(): void {
    this.hpfPrimed = false;
    this.x1a = 0;
    this.x2a = 0;
    this.y1a = 0;
    this.y2a = 0;
    this.x1b = 0;
    this.x2b = 0;
    this.y1b = 0;
    this.y2b = 0;
    this.ring.fill(0);
    this.writePos = 0;
    this.latestTargets.fill(0);
    this.pendingTargets.fill(0);
    this.hasPending = false;
    this.latestVoiceTarget = 0;
    this.pendingVoiceTarget = 0;
    this.noiseFloorDb = NOISE_FLOOR_MIN_DB;
    this.floorPrimed = false;
  }

  /** Advances envelopes by `dtMs`. Returns true while any bar or voice level is still moving. */
  advance(dtMs: number): boolean {
    if (!Number.isFinite(dtMs) || dtMs <= 0) return !this.settled;
    const dt = Math.min(dtMs, MAX_DT_MS);
    const attackAlpha = 1 - Math.exp(-dt / ATTACK_TAU_MS);
    const releaseAlpha = 1 - Math.exp(-dt / RELEASE_TAU_MS);
    const span = BAR_MAX_PX - BAR_MIN_PX;
    const activeTargets = this.hasPending ? this.pendingTargets : this.latestTargets;
    const activeVoiceTarget = this.hasPending ? this.pendingVoiceTarget : this.latestVoiceTarget;

    for (let i = 0; i < BAR_COUNT; i++) {
      const target = activeTargets[i] ?? 0;
      const current = this.levels[i] ?? 0;
      const alpha = target >= current ? attackAlpha : releaseAlpha;
      let next = current + (target - current) * alpha;
      if (target === 0 && next < SETTLE_EPSILON) next = 0;
      this.levels[i] = next;
      this.heights[i] = BAR_MIN_PX + next * span;
    }

    const vTau = activeVoiceTarget >= this._voiceLevel ? VOICE_ATTACK_TAU_MS : VOICE_RELEASE_TAU_MS;
    const vAlpha = 1 - Math.exp(-dt / vTau);
    let nextVoice = this._voiceLevel + (activeVoiceTarget - this._voiceLevel) * vAlpha;
    if (activeVoiceTarget === 0 && nextVoice < SETTLE_EPSILON) nextVoice = 0;
    this._voiceLevel = nextVoice;

    if (this.hasPending) {
      this.pendingTargets.fill(0);
      this.pendingVoiceTarget = 0;
      this.hasPending = false;
    }

    return !this.settled;
  }

  /** Immediately snaps the ring buffer, targets, bar heights and voice level to rest. */
  reset(): void {
    this.release();
    this.levels.fill(0);
    this.heights.fill(BAR_MIN_PX);
    this._voiceLevel = 0;
  }
}

type DriverState =
  | { kind: "idle" }
  | { kind: "running"; cancel: Cancel; lastFrameAt: number; lastPaintAt: number }
  | { kind: "frozen" }
  | { kind: "disposed" };

/** Drives the capsule's 5 bar elements directly on animation frames without React re-renders. */
export class WaveDriver {
  readonly voice: VoiceFrame;
  readonly bind: (container: HTMLElement | null) => void;
  private readonly meter = new WaveMeter();
  private readonly offReducedMotion: () => void;
  private reducedMotion: boolean;
  private listening = false;
  private container: HTMLElement | null = null;
  private bars: HTMLElement[] = [];
  private state: DriverState = { kind: "idle" };

  constructor() {
    const meter = this.meter;
    this.voice = {
      get level() {
        return meter.voiceLevel;
      },
    };
    this.reducedMotion = prefersReducedMotion();
    this.offReducedMotion = onReducedMotionChange(() => {
      this.reducedMotion = prefersReducedMotion();
      if (this.state.kind === "disposed" || this.state.kind === "frozen") return;
      if (this.shimmerActive) {
        if (this.state.kind === "idle" && this.container) this.start();
      } else if (this.meter.settled) {
        if (this.state.kind === "running") {
          this.state.cancel();
          this.state = { kind: "idle" };
        }
        this.paint(performance.now());
      }
    });
    this.bind = (container) => this.attach(container);
  }

  private get shimmerActive(): boolean {
    return this.listening && !this.reducedMotion;
  }

  /** Toggles subtle idle shimmer while the mic is actively listening. */
  setListening(listening: boolean): void {
    if (this.listening === listening) return;
    this.listening = listening;
    if (this.state.kind === "disposed" || this.state.kind === "frozen") return;
    if (this.shimmerActive) {
      if (this.state.kind === "idle" && this.container) this.start();
      return;
    }
    if (this.meter.settled) {
      if (this.state.kind === "running") {
        this.state.cancel();
        this.state = { kind: "idle" };
      }
      this.paint(performance.now());
    }
  }

  push(pcm: Float32Array): void {
    if (this.state.kind === "disposed" || this.state.kind === "frozen") return;
    this.meter.push(pcm);
    if (!this.meter.settled && this.state.kind === "idle") this.start();
  }

  release(): void {
    if (this.state.kind === "disposed" || this.state.kind === "frozen") return;
    this.listening = false;
    this.meter.release();
    if (!this.meter.settled && this.state.kind === "idle") this.start();
    else if (this.meter.settled) {
      if (this.state.kind === "running") {
        this.state.cancel();
        this.state = { kind: "idle" };
      }
      this.paint(performance.now());
    }
  }

  /** Stops frame writes while keeping current bar heights so exit.css bar-furl shrinks smoothly. */
  freeze(): void {
    if (this.state.kind === "disposed") return;
    this.listening = false;
    if (this.state.kind === "running") this.state.cancel();
    this.state = { kind: "frozen" };
  }

  /** Clears a closing freeze when a new listening take starts without disturbing an active take. */
  unfreeze(): void {
    if (this.state.kind === "frozen") this.reset();
  }

  reset(): void {
    if (this.state.kind === "disposed") return;
    this.listening = false;
    if (this.state.kind === "running") this.state.cancel();
    this.meter.reset();
    this.state = { kind: "idle" };
    this.paint(performance.now());
  }

  dispose(): void {
    if (this.state.kind === "disposed") return;
    this.listening = false;
    if (this.state.kind === "running") this.state.cancel();
    this.offReducedMotion();
    this.container = null;
    this.bars = [];
    this.meter.reset();
    this.state = { kind: "disposed" };
  }

  private attach(container: HTMLElement | null): void {
    if (container === this.container) return;
    this.container = container;
    if (!container) {
      if (this.state.kind === "running") {
        this.state.cancel();
        this.state = { kind: "idle" };
      }
      this.bars = [];
      return;
    }
    if (this.state.kind === "disposed") return;
    this.bars = [...container.querySelectorAll<HTMLElement>(".capsule-bar")];
    if (this.state.kind !== "frozen") this.paint(performance.now());
    if ((!this.meter.settled || this.shimmerActive) && this.state.kind === "idle") this.start();
  }

  private start(): void {
    const now = performance.now();
    const cancel = nextFrame(() => this.tick());
    this.state = { kind: "running", cancel, lastFrameAt: now, lastPaintAt: -Infinity };
  }

  private tick(): void {
    if (this.state.kind !== "running") return;
    const now = performance.now();
    const dt = now - this.state.lastFrameAt;
    let lastPaintAt = this.state.lastPaintAt;
    const audioMoving = this.meter.advance(dt);
    const keepGoing = audioMoving || this.shimmerActive;
    if (!this.reducedMotion || !keepGoing || now - lastPaintAt >= REDUCED_MOTION_INTERVAL_MS) {
      this.paint(now);
      lastPaintAt = now;
    }
    if (keepGoing) {
      const cancel = nextFrame(() => this.tick());
      this.state = { kind: "running", cancel, lastFrameAt: now, lastPaintAt };
    } else {
      this.state = { kind: "idle" };
    }
  }

  private paint(nowMs: number): void {
    const heights = this.meter.heights;
    const shimmer = this.shimmerActive;
    const span = BAR_MAX_PX - BAR_MIN_PX;
    for (let i = 0; i < this.bars.length; i++) {
      const bar = this.bars[i];
      if (!bar) continue;
      let height = heights[i] ?? BAR_MIN_PX;
      if (shimmer) {
        const floor = BAR_MIN_PX + idleShimmer(nowMs, i) * span;
        if (floor > height) height = floor;
      }
      bar.style.height = `${height.toFixed(1)}px`;
    }
  }
}
