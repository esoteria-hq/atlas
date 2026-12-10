// The capsule's live 14-bar voice waveform: 16 kHz FFT speech bands, asymmetric envelopes and
// frame-driven DOM updates.
import { onReducedMotionChange, prefersReducedMotion } from "../../lib/reduced-motion";
import { type Cancel, nextFrame } from "../../lib/timers";

export const BAR_COUNT = 14;
export const BAR_MIN_PX = 3;
export const BAR_MAX_PX = 14;
export const SAMPLE_RATE = 16_000;

const FFT_SIZE = 256;
const FFT_MASK = FFT_SIZE - 1;

// 14 disjoint log-spaced speech bands across bins 2..96 (125 Hz..6000 Hz at 62.5 Hz/bin), skipping
// DC (bin 0) and 62.5 Hz hum (bin 1).
const BAND_BINS: readonly (readonly [lo: number, hi: number])[] = [
  [2, 2],
  [3, 3],
  [4, 4],
  [5, 5],
  [6, 6],
  [7, 8],
  [9, 10],
  [11, 13],
  [14, 17],
  [18, 23],
  [24, 31],
  [32, 43],
  [44, 62],
  [63, 96],
];

// Center-outward layout: low voice fundamentals sit centered while high sibilants animate the outer
// bars without a rigid dome multiplier.
const BAR_TO_BAND: readonly number[] = [12, 10, 8, 6, 4, 2, 0, 1, 3, 5, 7, 9, 11, 13];

const FLOOR_DB = -39;
const CEIL_DB = -14;
const KNEE = 0.72;
const TILT_GAIN = 0.25;

const ATTACK_TAU_MS = 16;
const RELEASE_TAU_MS = 55;
const VOICE_ATTACK_TAU_MS = 20;
const VOICE_RELEASE_TAU_MS = 75;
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

// Precompute extreme-value noise bias per band for taking max over (hi - lo + 1) FFT bins so
// wider high-frequency bands reject broadband room noise at the same floor as single-bin low bands.
const BAND_NOISE_BIAS_DB = new Float64Array(BAR_COUNT);
for (let band = 0; band < BAR_COUNT; band++) {
  const pair = BAND_BINS[band];
  const binCount = pair ? pair[1] - pair[0] + 1 : 1;
  BAND_NOISE_BIAS_DB[band] = 10 * Math.log10(1 + Math.log(binCount));
}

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

function mapBandDb(db: number, band: number): number {
  const adjusted = db - (BAND_NOISE_BIAS_DB[band] ?? 0);
  if (adjusted <= FLOOR_DB) return 0;
  const tilt = 1 + (band / (BAR_COUNT - 1)) * TILT_GAIN;
  const raw = ((adjusted - FLOOR_DB) / (CEIL_DB - FLOOR_DB)) * tilt;
  if (raw <= KNEE) return raw;
  const over = raw - KNEE;
  const headroom = 1 - KNEE;
  return KNEE + headroom * (1 - Math.exp(-over / headroom));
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

/** Maps 14 normalized band levels [0, 1] (low to high frequency) into center-outward heights. */
export function barHeights(bands: readonly number[]): number[] {
  const span = BAR_MAX_PX - BAR_MIN_PX;
  return BAR_TO_BAND.map((band) => BAR_MIN_PX + clampUnit(bands[band] ?? 0) * span);
}

/** Pure 16 kHz PCM analyzer and envelope smoother with zero hot-path allocations. */
export class WaveMeter {
  readonly heights = new Float64Array(BAR_COUNT);
  private readonly ring = new Float32Array(FFT_SIZE);
  private readonly re = new Float64Array(FFT_SIZE);
  private readonly im = new Float64Array(FFT_SIZE);
  private readonly rawTargets = new Float64Array(BAR_COUNT);
  private readonly targets = new Float64Array(BAR_COUNT);
  private readonly levels = new Float64Array(BAR_COUNT);
  private writePos = 0;
  private voiceTarget = 0;
  private _voiceLevel = 0;

  constructor() {
    this.heights.fill(BAR_MIN_PX);
  }

  get voiceLevel(): number {
    return this._voiceLevel;
  }

  get settled(): boolean {
    if (this._voiceLevel !== 0 || this.voiceTarget !== 0) return false;
    for (let i = 0; i < BAR_COUNT; i++) {
      if ((this.levels[i] ?? 0) !== 0 || (this.targets[i] ?? 0) !== 0) return false;
    }
    return true;
  }

  push(pcm: Float32Array): void {
    if (pcm.length === 0) return;
    let pos = this.writePos;
    for (const sample of pcm) {
      this.ring[pos] = clampSample(sample);
      pos = (pos + 1) & FFT_MASK;
    }
    this.writePos = pos;

    for (let i = 0; i < FFT_SIZE; i++) {
      this.re[i] = (this.ring[(pos + i) & FFT_MASK] ?? 0) * (HANN[i] ?? 0);
      this.im[i] = 0;
    }
    fft256(this.re, this.im);

    let maxBand = 0;
    let sumSq = 0;
    for (let bar = 0; bar < BAR_COUNT; bar++) {
      const band = BAR_TO_BAND[bar] ?? 0;
      const range = BAND_BINS[band];
      const lo = range ? range[0] : 2;
      const hi = range ? range[1] : 2;
      let maxPower = 0;
      for (let k = lo; k <= hi; k++) {
        const r = this.re[k] ?? 0;
        const m = this.im[k] ?? 0;
        const power = (r * r + m * m) * PARSEVAL_NORM;
        if (power > maxPower) maxPower = power;
      }
      const target = maxPower > 0 ? mapBandDb(10 * Math.log10(maxPower), band) : 0;
      this.rawTargets[bar] = target;
      if (target > maxBand) maxBand = target;
      sumSq += target * target;
    }
    // Give isolated spectral peaks subtle shoulders on adjacent bars so narrow harmonics read as
    // one connected wave instead of disconnected spikes, while keeping silence at exact 0.
    for (let bar = 0; bar < BAR_COUNT; bar++) {
      const center = this.rawTargets[bar] ?? 0;
      const left = bar > 0 ? (this.rawTargets[bar - 1] ?? 0) : 0;
      const right = bar + 1 < BAR_COUNT ? (this.rawTargets[bar + 1] ?? 0) : 0;
      const blended = 0.25 * left + 0.25 * right;
      this.targets[bar] = Math.min(1, Math.max(center, blended));
    }
    const rmsBand = Math.sqrt(sumSq / BAR_COUNT);
    this.voiceTarget = Math.min(1, 0.75 * maxBand + 0.25 * rmsBand);
  }

  /** Clears incoming audio and zeroes targets while letting current bars decay smoothly to rest. */
  release(): void {
    this.ring.fill(0);
    this.writePos = 0;
    this.targets.fill(0);
    this.voiceTarget = 0;
  }

  /** Advances envelopes by `dtMs`. Returns true while any bar or voice level is still moving. */
  advance(dtMs: number): boolean {
    if (!Number.isFinite(dtMs) || dtMs <= 0) return !this.settled;
    const dt = Math.min(dtMs, MAX_DT_MS);
    const attackAlpha = 1 - Math.exp(-dt / ATTACK_TAU_MS);
    const releaseAlpha = 1 - Math.exp(-dt / RELEASE_TAU_MS);
    const span = BAR_MAX_PX - BAR_MIN_PX;

    for (let i = 0; i < BAR_COUNT; i++) {
      const target = this.targets[i] ?? 0;
      const current = this.levels[i] ?? 0;
      const alpha = target >= current ? attackAlpha : releaseAlpha;
      let next = current + (target - current) * alpha;
      if (target === 0 && next < SETTLE_EPSILON) next = 0;
      this.levels[i] = next;
      this.heights[i] = BAR_MIN_PX + next * span;
    }

    const vTau = this.voiceTarget >= this._voiceLevel ? VOICE_ATTACK_TAU_MS : VOICE_RELEASE_TAU_MS;
    const vAlpha = 1 - Math.exp(-dt / vTau);
    let nextVoice = this._voiceLevel + (this.voiceTarget - this._voiceLevel) * vAlpha;
    if (this.voiceTarget === 0 && nextVoice < SETTLE_EPSILON) nextVoice = 0;
    this._voiceLevel = nextVoice;

    return !this.settled;
  }

  /** Immediately snaps the ring buffer, targets, bar heights and voice level to rest. */
  reset(): void {
    this.ring.fill(0);
    this.writePos = 0;
    this.targets.fill(0);
    this.levels.fill(0);
    this.heights.fill(BAR_MIN_PX);
    this.voiceTarget = 0;
    this._voiceLevel = 0;
  }
}

type DriverState =
  | { kind: "idle" }
  | { kind: "running"; cancel: Cancel; lastFrameAt: number; lastPaintAt: number }
  | { kind: "frozen" }
  | { kind: "disposed" };

/** Drives the capsule's 14 bar elements directly on animation frames without React re-renders. */
export class WaveDriver {
  readonly voice: VoiceFrame;
  readonly bind: (container: HTMLElement | null) => void;
  private readonly meter = new WaveMeter();
  private readonly offReducedMotion: () => void;
  private reducedMotion: boolean;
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
    });
    this.bind = (container) => this.attach(container);
  }

  push(pcm: Float32Array): void {
    if (this.state.kind === "disposed" || this.state.kind === "frozen") return;
    this.meter.push(pcm);
    if (!this.meter.settled && this.state.kind === "idle") this.start();
  }

  release(): void {
    if (this.state.kind === "disposed" || this.state.kind === "frozen") return;
    this.meter.release();
    if (!this.meter.settled && this.state.kind === "idle") this.start();
  }

  /** Stops frame writes while keeping current bar heights so exit.css bar-furl shrinks smoothly. */
  freeze(): void {
    if (this.state.kind === "disposed") return;
    if (this.state.kind === "running") this.state.cancel();
    this.state = { kind: "frozen" };
  }

  reset(): void {
    if (this.state.kind === "disposed") return;
    if (this.state.kind === "running") this.state.cancel();
    this.meter.reset();
    this.state = { kind: "idle" };
    this.paint();
  }

  dispose(): void {
    if (this.state.kind === "disposed") return;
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
    if (this.state.kind !== "frozen") this.paint();
    if (!this.meter.settled && this.state.kind === "idle") this.start();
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
    const keepGoing = this.meter.advance(dt);
    if (!this.reducedMotion || !keepGoing || now - lastPaintAt >= REDUCED_MOTION_INTERVAL_MS) {
      this.paint();
      lastPaintAt = now;
    }
    if (keepGoing) {
      const cancel = nextFrame(() => this.tick());
      this.state = { kind: "running", cancel, lastFrameAt: now, lastPaintAt };
    } else {
      this.state = { kind: "idle" };
    }
  }

  private paint(): void {
    const heights = this.meter.heights;
    for (let i = 0; i < this.bars.length; i++) {
      const bar = this.bars[i];
      if (!bar) continue;
      const height = heights[i] ?? BAR_MIN_PX;
      bar.style.height = `${height.toFixed(1)}px`;
    }
  }
}
