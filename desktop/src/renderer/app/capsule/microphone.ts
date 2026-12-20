// The capsule's microphone: one take at a time, 16 kHz mono, 50 ms PCM16 chunks to main.
import {
  DEFAULT_AUDIO,
  recordingMicrophones,
  type AudioPreferences,
} from "../../../shared/audio-preferences";
import { openMicrophone } from "../../lib/open-microphone";
import { Pcm16Chunker } from "../../lib/pcm16";
import { type Cancel, after } from "../../lib/timers";

interface TakeAudio {
  takeId: string;
  chunker: Pcm16Chunker;
  stream?: MediaStream;
  source?: MediaStreamAudioSourceNode;
  live: boolean;
  state:
    | { kind: "open"; timer: Cancel }
    | { kind: "draining"; timer: Cancel }
    | { kind: "closed" }
    | { kind: "dropped" };
}

type CaptureMessage =
  { kind: "audio"; takeId: string; pcm: Float32Array } | { kind: "drained"; takeId: string };

const WORKLET_DRAIN_MS = 300;
const FIRST_AUDIO_MS = 5_000;
const MISSING_AUDIO_MS = 2_000;
const IDLE_SUSPEND_MS = 60_000;

/** The AudioContext and its worklet stay alive across takes. A take closed before the mic arrived
 * still answers `closed`. The mic is live with its first samples. */
export class Microphone {
  private context: AudioContext | undefined;
  private capture: AudioWorkletNode | undefined;
  private captureReady: Promise<AudioWorkletNode> | undefined;
  private current: TakeAudio | undefined;
  private cancelIdleSuspend: Cancel | undefined;

  constructor(
    private readonly ports: {
      onPcm: (pcm: Float32Array) => void;
      onRelease?: () => void;
      onLive?: () => void;
      preferences?: () => Promise<AudioPreferences>;
    },
  ) {}

  /** Preloads the capture worklet without opening a microphone. */
  warm(): void {
    if (typeof AudioContext !== "function") return;
    void this.captureNode().catch(() => undefined);
  }

  async open(takeId: string): Promise<void> {
    this.clearIdleSuspend();
    this.stop("drop");
    const chunker = new Pcm16Chunker((pcm) =>
      window.atlas.capsule.sendMic({ takeId, kind: "audio", pcm }),
    );
    const audio: TakeAudio = {
      takeId,
      chunker,
      live: false,
      state: {
        kind: "open",
        timer: after(FIRST_AUDIO_MS, () => this.fail({ audio, reason: "no_audio" })),
      },
    };
    this.current = audio;
    try {
      const [capture, preferences] = await Promise.all([
        this.captureNode(),
        this.ports.preferences?.() ?? window.atlas.audio?.read() ?? Promise.resolve(DEFAULT_AUDIO),
      ]);
      if (this.current !== audio || audio.state.kind !== "open") return;
      const stream = await openMicrophone({
        order: recordingMicrophones({ preferences }),
        active: () => this.current === audio && audio.state.kind === "open",
      });
      audio.stream = stream;
      if (this.current !== audio || audio.state.kind !== "open") {
        this.release(audio);
        return;
      }
      for (const track of stream.getTracks()) {
        track.addEventListener("ended", () => this.fail({ audio, reason: "track_ended" }), {
          once: true,
        });
        if (track.readyState === "ended") {
          this.fail({ audio, reason: "track_ended" });
          return;
        }
      }
      if (this.context?.state === "suspended") await this.context.resume?.();
      if (this.current !== audio || audio.state.kind !== "open") {
        this.release(audio);
        return;
      }
      const source = this.context?.createMediaStreamSource(stream);
      if (source) audio.source = source;
      capture.port.postMessage({ kind: "start", takeId });
      audio.source?.connect(capture);
    } catch (error) {
      this.fail({
        audio,
        reason:
          error instanceof Error && error.message === "no_microphone"
            ? "no_microphone"
            : String(error),
      });
    }
  }

  /** `close` flushes the tail and answers `closed`; `drop` throws the audio away. */
  stop(how: "close" | "drop", takeId?: string): void {
    const audio = this.current;
    if (!audio || (takeId && audio.takeId !== takeId)) return;
    if (how === "close" && audio.state.kind !== "open") return;
    if (audio.state.kind === "open" || audio.state.kind === "draining") audio.state.timer();
    if (how === "drop") {
      audio.state = { kind: "dropped" };
      this.current = undefined;
    } else {
      audio.state = {
        kind: "draining",
        timer: after(WORKLET_DRAIN_MS, () => this.finishClose({ audio, drained: false })),
      };
    }
    this.release(audio);
  }

  private fail({ audio, reason }: { audio: TakeAudio; reason: string }): void {
    if (this.current !== audio || audio.state.kind !== "open") return;
    audio.state.timer();
    audio.state = { kind: "dropped" };
    this.current = undefined;
    this.release(audio);
    window.atlas.capsule.sendMic({ takeId: audio.takeId, kind: "failed", reason });
  }

  private release(audio: TakeAudio): void {
    audio.source?.disconnect();
    for (const track of audio.stream?.getTracks() ?? []) track.stop();
    if (audio.state.kind === "draining") {
      if (audio.source && this.capture) {
        this.capture.port.postMessage({ kind: "drain", takeId: audio.takeId });
      } else this.finishClose({ audio, drained: true });
    } else if (!this.current) {
      this.scheduleIdleSuspend();
    }
    this.ports.onRelease?.();
  }

  private finishClose({ audio, drained }: { audio: TakeAudio; drained: boolean }): void {
    if (audio.state.kind !== "draining") return;
    audio.state.timer();
    audio.state = { kind: "closed" };
    if (this.current === audio) this.current = undefined;
    audio.chunker.flush();
    window.atlas.capsule.sendMic({ takeId: audio.takeId, kind: "closed", drained });
    if (!this.current) this.scheduleIdleSuspend();
  }

  private scheduleIdleSuspend(): void {
    this.clearIdleSuspend();
    if (!this.context || this.context.state !== "running") return;
    this.cancelIdleSuspend = after(IDLE_SUSPEND_MS, () => {
      this.cancelIdleSuspend = undefined;
      if (!this.current && this.context?.state === "running")
        void this.context.suspend?.().catch(() => undefined);
    });
  }

  private clearIdleSuspend(): void {
    this.cancelIdleSuspend?.();
    this.cancelIdleSuspend = undefined;
  }

  private captureNode(): Promise<AudioWorkletNode> {
    return (this.captureReady ??= this.createCapture().catch((error: unknown) => {
      this.captureReady = undefined;
      throw error;
    }));
  }

  private async createCapture(): Promise<AudioWorkletNode> {
    // Chromium resamples the mic to the context's rate, so the chunks are 16 kHz as Deepgram expects.
    const context = new AudioContext({ sampleRate: 16_000 });
    await context.audioWorklet.addModule("./pcm-capture.js");
    const capture = new AudioWorkletNode(context, "pcm-capture");
    capture.port.onmessage = ({ data }: MessageEvent<CaptureMessage>) => {
      const audio = this.current;
      if (!audio || audio.takeId !== data.takeId) return;
      if (data.kind === "drained") this.finishClose({ audio, drained: true });
      else {
        if (audio.state.kind === "open" && data.pcm.length) {
          // Main sounds the start tone here; a stream may connect seconds before its first sample.
          if (!audio.live) {
            audio.live = true;
            const settings = audio.stream?.getTracks()[0]?.getSettings();
            window.atlas.capsule.sendMic({
              takeId: audio.takeId,
              kind: "live",
              echoCancelling: settings?.echoCancellation === true,
            });
            this.ports.onLive?.();
          }
          audio.state.timer();
          audio.state.timer = after(MISSING_AUDIO_MS, () =>
            this.fail({ audio, reason: "audio_stalled" }),
          );
        }
        audio.chunker.push(data.pcm);
        if (audio.state.kind === "open" && data.pcm.length > 0) this.ports.onPcm(data.pcm);
      }
    };
    this.context = context;
    this.capture = capture;
    return capture;
  }
}
