// Plays a press's sounds in the capsule's renderer (old Atlas renderer/lib/cue-audio.ts, ADR-662):
// from an AudioContext that stays up across presses, with every cue built once, so the sound
// starts with the capsule rather than half a second after it.
import type { CueKind } from "../../../preload/bridge";
import { CUE_TONES, renderCue } from "./cue-spec";
import { oneTimer } from "../../lib/timers";

/** A running context holds the output device (a Bluetooth headset's link) open: it lets go
 * after a minute without a cue. */
const IDLE_SUSPEND_MS = 60_000;

export class CuePlayer {
  private context: AudioContext | undefined;
  private buffers: Map<string, AudioBuffer> | undefined;
  private readonly idle = oneTimer();
  /** The user's Sounds switch (P14): off, a cue makes no sound and no context is made for it. */
  on = true;

  constructor(private readonly newContext: () => AudioContext = () => new AudioContext()) {}

  /** Play `kind` now. A computer that can't make sound plays nothing, and never throws. */
  play(kind: CueKind): void {
    if (!this.on) return;
    try {
      const context = this.ready();
      const buffer = this.buffers?.get(kind);
      if (!buffer) return;
      // Not awaited: a start on a suspended context plays as it resumes.
      if (context.state === "suspended") void context.resume().catch(() => undefined);
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      source.start();
      this.suspendWhenIdle(context);
    } catch {
      // No audio device, or a context the system refused: the press goes on without a sound.
    }
  }

  private ready(): AudioContext {
    if (!this.context || this.context.state === "closed") {
      const context = this.newContext();
      this.context = context;
      this.buffers = new Map(
        Object.entries(CUE_TONES).map(([kind, tones]) => {
          const samples = renderCue(tones, context.sampleRate);
          const buffer = context.createBuffer(1, samples.length, context.sampleRate);
          buffer.getChannelData(0).set(samples);
          return [kind, buffer];
        }),
      );
    }
    return this.context;
  }

  private suspendWhenIdle(context: AudioContext): void {
    this.idle.start(IDLE_SUSPEND_MS, () => {
      if (context.state === "running") void context.suspend().catch(() => undefined);
    });
  }
}
