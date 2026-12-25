// Fakes for every port the take controller drives, recording what it asked for.
import type { Writing } from "../../src/main/dictate/writing";
import type { Connection } from "../../src/main/connection";
import type { TakeOutcome } from "../../src/contract/generated";
import type { CueKind } from "../../src/preload/bridge";
import type { Front } from "../../src/main/listening";
import {
  type CapsuleView,
  type InsertResult,
  type PasteResult,
  TakeController,
  type VoiceHandlers,
} from "../../src/main/dictate/take";

export class FakeHelper {
  secureInput = false;
  /** Answered in order; the last one repeats. */
  apps: (string | null)[] = ["Mail"];
  insertResult: InsertResult = "typed";
  pasteResult: PasteResult = "pasted";
  pasteWorks = true;
  readonly inserted: string[] = [];
  pastes = 0;

  /** Set to hold the press-time answers back, like a helper stuck in a slow call. */
  slow: Promise<void> | undefined;

  secureInputOn = async (): Promise<boolean> => {
    await this.slow;
    return this.secureInput;
  };
  frontmost = async (): Promise<Front> => {
    await this.slow;
    return { app: (this.apps.length > 1 ? this.apps.shift() : this.apps[0]) ?? null };
  };
  insertText = async ({ text }: { text: string }): Promise<InsertResult> => {
    this.inserted.push(text);
    return this.insertResult;
  };
  paste = async (): Promise<PasteResult> => {
    this.pastes += 1;
    return this.pasteWorks ? this.pasteResult : "failed";
  };
}

export class FakeCapsule {
  readonly views: CapsuleView[] = [];
  readonly mic: string[] = [];
  onCloseMic: (takeId: string) => void = () => undefined;

  readonly cues: CueKind[] = [];

  show = (view: CapsuleView): void => {
    this.views.push(view);
  };
  cue = (kind: CueKind): void => {
    this.cues.push(kind);
  };
  openMic = (takeId: string): void => {
    this.mic.push(`open ${takeId}`);
  };
  closeMic = (takeId: string): void => {
    this.mic.push(`close ${takeId}`);
    this.onCloseMic(takeId);
  };
  dropMic = (takeId: string): void => {
    this.mic.push(`drop ${takeId}`);
  };
}

export class FakeVoice {
  readonly starts: { takeId: string; app: string | null }[] = [];
  readonly audio: number[][] = [];
  handlers: VoiceHandlers | undefined;
  /** Created only when the take stops. */
  final: () => Promise<string> = async () => "";
  cancelled = false;
  captureAudio = true;
  outcome: TakeOutcome | undefined;

  open = (start: { takeId: string; app: string | null }, handlers: VoiceHandlers) => {
    this.starts.push(start);
    this.handlers = handlers;
    return {
      sendAudio: (pcm: ArrayBuffer) => {
        if (this.captureAudio) this.audio.push([...new Int16Array(pcm)]);
      },
      stop: () => this.final(),
      cancel: () => {
        this.cancelled = true;
      },
      reportOutcome: (outcome: TakeOutcome) => {
        this.outcome = outcome;
      },
    };
  };
}

export class FakeClipboard {
  text = "the rep's own clipboard";
  readonly written: string[] = [];
  restored = 0;

  snapshot = async () => ({ text: this.text });
  readText = async (): Promise<string> => this.text;
  writeText = async (text: string): Promise<void> => {
    this.text = text;
    this.written.push(text);
  };
  restore = async (snapshot: { text: string }): Promise<void> => {
    this.text = snapshot.text;
    this.restored += 1;
  };
}

export class FakeEscape {
  private onEscape: (() => void) | undefined;
  arm = (onEscape: () => void): void => {
    this.onEscape = onEscape;
  };
  disarm = (): void => {
    this.onEscape = undefined;
  };
  get armed(): boolean {
    return this.onEscape !== undefined;
  }
  press(): void {
    this.onEscape?.();
  }
}

export function harness(writing?: Writing) {
  const helper = new FakeHelper();
  const capsule = new FakeCapsule();
  const voice = new FakeVoice();
  const clipboard = new FakeClipboard();
  const escape = new FakeEscape();
  let takesEnded = 0;
  let connection: Connection | null = { serverUrl: "http://atlas.test", token: "test-key" };
  const controller = new TakeController({
    ...(writing && { writing }),
    helper,
    capsule,
    connection: () => connection && { ...connection },
    openVoice: voice.open,
    clipboard,
    escape,
    onTakeEnded: () => {
      takesEnded += 1;
    },
    newTakeId: () => "take-1",
  });
  capsule.onCloseMic = (takeId) => controller.micEvent({ takeId, kind: "closed", drained: true });
  const audio = (...samples: number[]) =>
    controller.micEvent({ takeId: "take-1", kind: "audio", pcm: new Int16Array(samples).buffer });
  /** The mic's first samples; `echoCancelling`, whether the browser turned it on. */
  const micLive = (echoCancelling = true) =>
    controller.micEvent({ takeId: "take-1", kind: "live", echoCancelling });
  /** `ms` of the mic at `level` (0 is a silent mic, 3000 a voice). */
  const sound = (ms: number, level = 3000) =>
    controller.micEvent({
      takeId: "take-1",
      kind: "audio",
      pcm: new Int16Array(ms * 16).fill(level).buffer,
    });
  return {
    controller,
    helper,
    capsule,
    voice,
    clipboard,
    escape,
    audio,
    micLive,
    sound,
    takesEnded: () => takesEnded,
    changeConnection: (next: Connection | null) => {
      connection = next;
    },
  };
}
