// One press of a key that listens (Dictate's, Compose's): gesture actions in; the mic from
// key-down, the voice socket, the caps and Esc out; the words heard go to the key's own `heard`.
import type { CapsuleView, CueKind, MicEvent, NoticeAct } from "../preload/bridge";
import type { Area } from "../shared/capsule-place";
import { OUT_OF_REACH } from "../shared/reach";
import { TakeAudio } from "./take-audio";
import type { GestureAction } from "./hotkeys";

export type { CapsuleView, CueKind, MicEvent, NoticeAct };

/** Why a key won't listen now, as the capsule says it, with the one key that fixes it (P8). */
export interface Refusal {
  text: string;
  act?: NoticeAct;
}

export interface CapsulePort {
  show(view: CapsuleView): void;
  /** A press went down: the start of its key-to-paint timing (verify runs), at `at` on main's
   * clock when the helper said when the key went down. */
  pressed?(at?: number): void;
  /** A press the user started: the capsule may open until `pressOver` (P13). */
  pressOpen?(): void;
  /** The press is over (its phase back to idle): its token lingers for its aftermath. */
  pressOver?(): void;
  /** The window the user works in, once the helper says: the capsule this press opened goes to
   * its display. */
  frontWindow?(window: Area): void;
  /** Play one of the press's sounds. */
  cue(kind: CueKind): void;
  /** Words a screen reader says while focus stays in the user's app, as the capsule never takes
   * it (`CapsuleWindow.announce`). */
  announce?(words: string): void;
  openMic(takeId: string): void;
  /** Stop the mic after flushing its tail; the renderer answers with a `closed` mic event. */
  closeMic(takeId: string): void;
  dropMic(takeId: string): void;
}

export interface VoiceHandlers {
  onPartial(text: string): void;
  onFailure(code: string): void;
}

export interface VoiceTake {
  sendAudio(pcm: ArrayBuffer): void;
  /** Resolves with the press's final text; rejects when the server can't give it. */
  stop(): Promise<string>;
  cancel(): void;
}

export type OpenVoice<Take extends VoiceTake = VoiceTake> = (
  start: { takeId: string; app: string | null },
  handlers: VoiceHandlers,
) => Take;

export interface EscapePort {
  arm(onEscape: () => void): void;
  disarm(): void;
}

/** Where the user is as a key goes down: the front app's name, and the window `capture` would
 * picture in Electron's points, when the helper can say. */
export interface Front {
  app: string | null;
  window?: Area;
}

/** What a press checks first: a password field owning the keyboard, and where the user is. */
export interface PressChecks {
  secureInputOn(): Promise<boolean>;
  frontmost(): Promise<Front>;
}

export interface ListeningPorts<Take extends VoiceTake> {
  helper: PressChecks;
  capsule: CapsulePort;
  openVoice: OpenVoice<Take>;
  escape: EscapePort;
  /** The press is over, however it ended: the gesture forgets any latch. `quiet`: it ended with no
   * words and showed nothing of its own (P-R201), so what stood under it may come back. */
  onTakeEnded: (quiet: boolean, line?: string) => void;
  /** Something stood under this press (an answer, a card, questions): a press that ends without
   * words then shows nothing and says nothing but its cancel tone, so what stood can come back
   * (P-R201). */
  stood?(): boolean;
  newPressId: () => string;
  /** The key let go, before the last words are in: the capsule's next view. `heard`: the best
   * words heard so far (the last partial), for Compose's heard line (P10). */
  released(heard: string): void;
  /** Runs beside microphone opening, after the press-time checks succeeded. */
  prepared?(app: string | null): void;
  /** What was heard (never blank) in `app`; the press ends when it resolves. */
  heard(text: string, app: string | null, voice: Take): Promise<void>;
  /** Nothing was heard; the capsule then says so. */
  heardNothing?(voice: Take): void;
  /** A failed begun press, after it released the mic; never a user cancellation. */
  interrupted?(take: {
    text: string;
    app: string | null;
    notice: string;
    audio?: readonly ArrayBuffer[];
  }): void;
  /** Why this key won't listen now, besides a password field, as the capsule says it; null
   * when it will. */
  refusal?(): Refusal | null;
  /** Whether this key's binding shows the bead the moment it goes down (shared/keys.ts
   * beadAtKeyDown): else nothing shows until the press begins. */
  beadAtKeyDown?(): boolean;
  /** The gesture taught where it happens (P11): this key's mode and caps, and the count of
   * presses taught so far, kept on this computer. */
  teach?: Teaching;
}

/** What Listening needs to teach the gesture (P11). */
export interface Teaching {
  /** How many presses that heard words have been taught. */
  taught(): number;
  /** A taught press heard words: one more. */
  count(): void;
  /** This key as a hint draws it: hold or tap, and its keycaps. */
  key(): { how: "Hold" | "Tap"; caps: string[] };
}

/** Presses taught the gesture, from the first ever (P11). */
export const TEACH_PRESSES = 3;
/** A latched press that heard nothing says how to speak at most this often. */
const TAUGHT_AGAIN_MS = 60_000;

/** What the capsule says when a press can't go on (FIX-SPEC-PILL P8): eight words at most, and
 * where there is a fix, its one key. */
export const NOTICES = {
  secureInput: "Not while a password field is active.",
  // The window's one phrase for Atlas out of reach (R191, P-R202).
  serverDown: OUT_OF_REACH,
  // The server took the take but its speech-to-text didn't (no key, or the service is down): the
  // rep's connection is fine, so saying to check it would send them looking in the wrong place.
  speechDown: "Speech is down. Try again in a moment.",
  // The server couldn't read what this app sent it: most likely the two are out of step.
  badTake: "That recording didn't take. Try again.",
  micFailed: "Atlas needs the microphone.",
  micLost: "Your microphone stopped. Reconnect it.",
  empty: "Didn't catch that.",
  // Nothing but digital silence came from the mic: muted, turned all the way down, or another
  // input picked (live 2026-10-20 the input volume at 0 read only "Didn't catch that").
  silentMic: "Your microphone is silent.",
};

/** The keys that fix a notice (P8). */
export const NOTICE_ACTS: Partial<Record<keyof typeof NOTICES, NoticeAct>> = {
  micFailed: { label: "Open Settings", does: "mic-settings" },
  silentMic: { label: "Sound settings", does: "sound-settings" },
};

/** A notice in the capsule, with its key when it has one. */
export function noticeView(text: string, act?: NoticeAct): CapsuleView {
  return act ? { kind: "notice", text, act } : { kind: "notice", text };
}

/** The NOTICES entry `text` is, with its key. */
const actFor = (text: string): NoticeAct | undefined =>
  text === NOTICES.micFailed
    ? NOTICE_ACTS.micFailed
    : text === NOTICES.silentMic
      ? NOTICE_ACTS.silentMic
      : undefined;

/** Below this, a 50 ms chunk's loudness (root mean square, 0 to 1) is the mic giving silence.
 * Measured live 2026-10-20 in Atlas: a muted Mac input reads 0 for nine chunks in ten (a blip as
 * the mic opens), a quiet room about 0.04 (0.002 at its quietest). */
const SILENT_RMS = 0.0005;
/** A take this much silence is the mic giving none: the start tone or a blip doesn't count. */
const SILENT_SHARE = 0.9;

function silentTake(press: { micLive: boolean; chunks: number; silentChunks: number }): boolean {
  return press.micLive && press.chunks > 0 && press.silentChunks >= press.chunks * SILENT_SHARE;
}

/** The loudness of one PCM16 chunk, 0 to 1. */
export function chunkLoudness(pcm: ArrayBuffer): number {
  const samples = new Int16Array(pcm);
  if (samples.length === 0) return 0;
  let sum = 0;
  for (const sample of samples) sum += sample * sample;
  return Math.sqrt(sum / samples.length) / 32768;
}

const NO_SPEECH_MS = 4_000;
const LONGEST_PRESS_MS = 10 * 60_000;
/** How long a released press waits for the renderer to flush the mic's last samples. */
const MIC_CLOSE_MS = 500;

interface Press<Voice> {
  id: string;
  app: string | null;
  buffered: ArrayBuffer[];
  heard: string;
  /** The press-time checks are back; gesture actions that came sooner wait in `queued`. */
  ready: boolean;
  queued: GestureAction[];
  phase: "listening" | "transcribing" | "recovering";
  audio?: TakeAudio;
  audioClosed: boolean;
  /** The renderer said the mic's stream is live. */
  micLive: boolean;
  /** The chunks the mic sent this press, and how many of them were silence (`SILENT_RMS`). */
  chunks: number;
  silentChunks: number;
  /** The start tone sounded (once per press, when the mic is live and the press begun). */
  started: boolean;
  /** This press carried the gesture beside its wave (P11). */
  teach?: boolean;
  /** It ended with no words over something that stood, and showed nothing of its own (P-R201). */
  quiet?: boolean;
  /** Why it ended, for what stood to say as its line: a refusal with no key to fix it
   * (REVIEW-1-3, CP1-4 and CP1-5). */
  quietLine?: string;
  voice?: Voice;
  closing?: Promise<boolean>;
  micClosed?: (drained: boolean) => void;
  micFailed?: boolean;
  noSpeechTimer?: ReturnType<typeof setTimeout>;
  capTimer?: ReturnType<typeof setTimeout>;
}

/**
 * Runs one press at a time from the gesture's actions. The mic opens at key-down (`prepare`)
 * and its audio is held until the press is real (`begin`), so the first word isn't clipped.
 * Every way a press ends calls `onTakeEnded` exactly once.
 */
export class Listening<Voice extends VoiceTake = VoiceTake> {
  private press: Press<Voice> | undefined;
  /** When a press that heard nothing last said how to speak (P11). */
  private toldHowAt = -Infinity;

  constructor(private readonly ports: ListeningPorts<Voice>) {}

  /** A press is going: listening, or its words being handled. */
  get busy(): boolean {
    return this.press !== undefined;
  }

  get state(): "idle" | "listening" | "working" {
    return !this.press ? "idle" : this.press.phase !== "listening" ? "working" : "listening";
  }

  handle(action: GestureAction): void {
    if (action.kind === "prepare") {
      void this.prepare(action.at);
      return;
    }
    const press = this.press;
    // A press while the last one's words are still being handled must not touch them.
    if (!press || press.phase !== "listening") return;
    if (!press.ready && (action.kind === "begin" || action.kind === "finish")) {
      press.queued.push(action);
      return;
    }
    if (action.kind === "begin") this.begin(action.latched);
    else if (action.kind === "finish") void this.finish();
    else this.cancel();
  }

  /** Drop the press in flight, if any: nothing is heard. Esc, sleep and screen lock land here. */
  cancel(): void {
    this.drop({ kind: "hidden" });
  }

  /** A press that latched heard nothing in NO_SPEECH_MS: it ends, with the cancel tone, and says
   * how to speak (P11): `Hold ⌥ Space and speak`, at most once a minute; else it closes. */
  private heardNoSpeech(): void {
    // Over something that stood, the press ends quietly and what stood comes back (P-R201).
    if (this.ports.stood?.()) {
      this.cancel();
      return;
    }
    const key = this.ports.teach?.key();
    const now = Date.now();
    if (!key || now - this.toldHowAt < TAUGHT_AGAIN_MS) {
      this.cancel();
      return;
    }
    this.toldHowAt = now;
    this.drop({ kind: "notice", text: "and speak", how: key.how, caps: key.caps }, "cancel");
  }

  micEvent(event: MicEvent): void {
    const press = this.press;
    if (!press || event.takeId !== press.id) return;
    if (event.kind === "live") {
      press.micLive = true;
      this.soundStart(press);
    } else if (event.kind === "audio") {
      if (press.audioClosed) return;
      press.audio?.append(event.pcm);
      press.chunks += 1;
      if (chunkLoudness(event.pcm) < SILENT_RMS) press.silentChunks += 1;
      if (press.phase === "recovering") return;
      if (press.voice) press.voice.sendAudio(event.pcm);
      else press.buffered.push(event.pcm);
    } else if (event.kind === "closed") {
      press.micClosed?.(event.drained);
    } else {
      press.micFailed = true;
      this.fail(
        ["no_audio", "audio_stalled", "track_ended", "no_microphone"].includes(event.reason)
          ? NOTICES.micLost
          : NOTICES.micFailed,
      );
    }
  }

  private async prepare(keyAt?: number): Promise<void> {
    if (this.press) return;
    const press: Press<Voice> = {
      id: this.ports.newPressId(),
      app: null,
      buffered: [],
      heard: "",
      ready: false,
      queued: [],
      phase: "listening",
      audio: this.ports.interrupted ? new TakeAudio() : undefined,
      audioClosed: false,
      micLive: false,
      chunks: 0,
      silentChunks: 0,
      started: false,
    };
    this.press = press;
    this.ports.capsule.pressOpen?.();
    // The key is answered in one frame: the bead, before the checks come back.
    if (this.ports.beadAtKeyDown?.()) {
      this.ports.capsule.pressed?.(keyAt);
      this.ports.capsule.show({ kind: "listening", bead: true });
    }
    const [secure, { app, window }] = await Promise.all([
      this.ports.helper.secureInputOn(),
      this.ports.helper.frontmost(),
    ]);
    if (this.press !== press) return;
    if (window) this.ports.capsule.frontWindow?.(window);
    const refusal: Refusal | null = secure
      ? { text: NOTICES.secureInput }
      : (this.ports.refusal?.() ?? null);
    if (refusal) {
      this.ports.capsule.cue("error");
      // Nothing to fix here: what stood comes back saying why (REVIEW-1-3 CP1-5).
      if (!refusal.act && this.ports.stood?.()) {
        press.quiet = true;
        press.quietLine = refusal.text;
      } else this.ports.capsule.show(noticeView(refusal.text, refusal.act));
      this.end();
      return;
    }
    press.app = app;
    press.ready = true;
    this.ports.capsule.openMic(press.id);
    this.ports.prepared?.(app);
    for (const action of press.queued.splice(0)) this.handle(action);
  }

  private begin(latched: boolean): void {
    const press = this.press;
    if (!press || press.voice) return;
    // The first presses ever carry the gesture beside the wave (P11).
    const teaching = this.ports.teach;
    const teach =
      teaching && teaching.taught() < TEACH_PRESSES
        ? latched || teaching.key().how === "Tap"
          ? "tap"
          : "hold"
        : undefined;
    press.teach = teach !== undefined;
    this.ports.capsule.show(teach ? { kind: "listening", teach } : { kind: "listening" });
    press.voice = this.ports.openVoice(
      { takeId: press.id, app: press.app },
      {
        onPartial: (text) => {
          // Kept, never shown: the capsule listens without the rep's words on it (old Atlas's live
          // script, ADR-368, is retired); they land where they're typed.
          press.heard = text;
          if (text.trim()) clearTimeout(press.noSpeechTimer);
        },
        onFailure: (code) => {
          if (
            this.press === press &&
            (press.phase === "listening" ||
              (press.phase === "transcribing" && this.ports.interrupted))
          )
            this.fail(
              code === "stt_unavailable"
                ? NOTICES.speechDown
                : code === "bad_request"
                  ? NOTICES.badTake
                  : NOTICES.serverDown,
            );
        },
      },
    );
    // A tap that latched by accident shouldn't hold the mic open; a held key already ends itself.
    if (latched) press.noSpeechTimer = setTimeout(() => this.heardNoSpeech(), NO_SPEECH_MS);
    press.capTimer = setTimeout(() => void this.finish(), LONGEST_PRESS_MS);
    for (const pcm of press.buffered) press.voice.sendAudio(pcm);
    press.buffered = [];
    this.ports.escape.arm(() => this.cancel());
    this.soundStart(press);
  }

  /** The start tone means the mic is live, not that the key went down (old Atlas ADR-2012), and
   * a press spoiled before it began makes no sound at all. */
  private soundStart(press: Press<Voice>): void {
    if (press.started || !press.micLive || !press.voice) return;
    press.started = true;
    this.ports.capsule.cue("start");
    this.ports.capsule.announce?.("Listening");
  }

  private async finish(): Promise<void> {
    const press = this.press;
    if (!press?.voice || press.phase !== "listening") return;
    press.phase = "transcribing";
    const voice = press.voice;
    this.stopTimers(press);
    this.ports.released(press.heard);
    await this.closeMic(press);
    if (this.press !== press || press.phase !== "transcribing") return;
    // Words already heard beat silence when the server can't finish (old Atlas ADR-909).
    const text = await voice.stop().catch(() => press.heard);
    if (this.press !== press || press.phase !== "transcribing") return;
    if (!text.trim()) {
      this.ports.heardNothing?.(voice);
      this.ports.capsule.cue("cancel");
      // Over something that stood, nothing heard needs no words: what stood is still there
      // (P-R201). A silent microphone is still said: it has a fix.
      if (!silentTake(press) && this.ports.stood?.()) press.quiet = true;
      else this.notice(silentTake(press) ? NOTICES.silentMic : NOTICES.empty);
      this.end();
      return;
    }
    if (press.teach) this.ports.teach?.count();
    try {
      await this.ports.heard(text, press.app, voice);
    } finally {
      if (this.press === press) this.end();
    }
  }

  private closeMic(press: Press<Voice>): Promise<boolean> {
    return (press.closing ??= new Promise<boolean>((resolve) => {
      const closed = (drained: boolean) => {
        press.audioClosed = true;
        press.micClosed = undefined;
        clearTimeout(timer);
        resolve(drained);
      };
      const timer = setTimeout(() => closed(false), MIC_CLOSE_MS);
      press.micClosed = closed;
      this.ports.capsule.closeMic(press.id);
    }));
  }

  private fail(notice: string): void {
    const press = this.press;
    if (press?.phase === "recovering") {
      press.micClosed?.(false);
      return;
    }
    if (press?.voice && this.ports.interrupted) {
      void this.recover({ press, notice });
      return;
    }
    this.drop(noticeView(notice, actFor(notice)));
  }

  private async recover({ press, notice }: { press: Press<Voice>; notice: string }): Promise<void> {
    press.phase = "recovering";
    this.stopTimers(press);
    press.voice?.cancel();
    const drained = await this.closeMic(press);
    if (this.press !== press) return;
    const audio = drained && !press.micFailed ? press.audio?.release() : undefined;
    this.ports.capsule.cue("error");
    this.notice(notice);
    this.end();
    if (!this.press) this.ports.interrupted?.({ text: press.heard, app: press.app, notice, audio });
  }

  /** Ends the press without hearing it: the mic's audio and the server's stream are dropped. */
  private drop(view: CapsuleView, cue?: "cancel"): void {
    const press = this.press;
    if (!press) return;
    press.micClosed?.(false);
    this.ports.capsule.dropMic(press.id);
    // A refusal says so; a begun press dropped is a cancel; one spoiled before it began is silent.
    if (cue) this.ports.capsule.cue(cue);
    else if (view.kind === "notice") this.ports.capsule.cue("error");
    else if (press.voice) this.ports.capsule.cue("cancel");
    press.voice?.cancel();
    // Over something that stood, a press dropped with no words shows nothing: what stood comes
    // back (P-R201); so does one ended by a sentence with no key to fix it, which what stood then
    // says as its line (REVIEW-1-3 CP1-4).
    if (view.kind === "hidden" && this.ports.stood?.()) press.quiet = true;
    else if (view.kind === "notice" && !view.act && !view.caps && this.ports.stood?.()) {
      press.quiet = true;
      press.quietLine = view.text;
    }
    // A press spoiled before it began has only its bead up, which fades with no exit.
    else
      this.ports.capsule.show(
        view.kind === "hidden" && !press.voice ? { kind: "hidden", closing: false } : view,
      );
    this.end();
  }

  private notice(text: string): void {
    this.ports.capsule.show(noticeView(text, actFor(text)));
  }

  private stopTimers(press: Press<Voice>): void {
    this.ports.escape.disarm();
    clearTimeout(press.noSpeechTimer);
    clearTimeout(press.capTimer);
  }

  private end(): void {
    const quiet = this.press?.quiet === true;
    const line = this.press?.quietLine;
    if (this.press) this.stopTimers(this.press);
    this.press = undefined;
    this.ports.onTakeEnded(quiet, line);
  }
}
