// Plays a press's sounds in the capsule's renderer, from an AudioContext kept up across presses.
import type { CueKind } from "../../../preload/bridge";
import { CUE_TONES, renderCue } from "./cue-spec";
import { oneTimer } from "../../lib/timers";

/** A running AudioContext holds the output device (a Bluetooth headset's link) open. */
const IDLE_SUSPEND_MS = 60_000;

export class CuePlayer {
  private context: AudioContext | undefined;
  private buffers: Map<string, AudioBuffer> | undefined;
  private readonly idle = oneTimer();
  on = true;

  constructor(private readonly newContext: () => AudioContext = () => new AudioContext()) {}

  /** Play `kind` now; a computer that can't make sound plays nothing, and this never throws. */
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
