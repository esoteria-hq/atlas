// One press of a key that listens (Dictate's, Compose's): gesture actions in; the mic from
// key-down, the voice socket, the caps and Esc out; the words heard go to the key's own `heard`.
import type { CapsuleView, CueKind, MicEvent, NoticeAct } from "../preload/bridge";
import type { Area } from "../shared/capsule-place";
import { OUT_OF_REACH } from "../shared/reach";
import { DOWNLOAD_FAILURES } from "../shared/speech-failures";
import {
  LATELY_MS,
  SILENT_RMS,
  VOICE_MS,
  chunkLoudness,
  heardSinceTone,
  silentTake,
  spoken,
  voiceLately,
  voiceNotOver,
} from "./listening-voice";
import { TONE_ECHO_MS, withoutToneEcho } from "./tone-echo";
import { TakeAudio } from "./take-audio";
import type { GestureAction } from "./hotkeys";

export type { CapsuleView, CueKind, MicEvent, NoticeAct };
export { chunkLoudness };

/** Why a key won't listen now, as the capsule says it, with the one key that fixes it. */
export interface Refusal {
  text: string;
  act?: NoticeAct;
}

export interface CapsulePort {
  show(view: CapsuleView, from?: "press" | "meeting"): void;
  /** A press went down: the start of its key-to-paint timing (verify runs), at `at` on main's
   * clock when the helper said when the key went down. */
  pressed?(at?: number): void;
  /** A press the user started: the capsule may open until `pressOver`. */
  pressOpen?(source?: "compose"): void;
  /** The press is over (its phase back to idle): its token lingers for its aftermath. */
  pressOver?(): void;
  /** The window the user works in, once the helper says: the capsule this press opened goes to
   * its display. */
  frontWindow?(window: Area): void;
  /** False when Sounds are off so no start tone can echo into the mic. */
  readonly soundsOn?: boolean | undefined;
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
  /** The take's running text. */
  onPartial(text: string): void;
  /** No words yet: the engine, hearing the take on its own computer, has heard `ms` of it;
   * `voiceChecked`, with nothing left to make out, by a voice detector that hands its model only a
   * voice. */
  onHeard?(ms: number, voiceChecked?: boolean): void;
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

/** How a press ended: its words went on to its key's `heard`; it showed a view of its own; or it
 * ended `quiet` over what stands under it, which comes back saying `line` when there is one. */
export type PressEnd =
  { kind: "heard" } | { kind: "shown" } | { kind: "quiet"; line: string | null };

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
  /** Null: an answer was required and none came. */
  secureInputOn(requireAnswer?: boolean): Promise<boolean | null>;
  frontmost(): Promise<Front>;
}

export interface ListeningPorts<Take extends VoiceTake> {
  mode?: "dictate" | "ask";
  helper: PressChecks;
  capsule: CapsulePort;
  openVoice: OpenVoice<Take>;
  escape: EscapePort;
  /** The press is over, however it ended: the gesture forgets any latch. */
  onTakeEnded: (end: PressEnd) => void;
  /** An answer, a card or questions stand under this press (Compose's follow-up). */
  somethingStandsUnder?(): boolean;
  newPressId: () => string;
  /** The key let go, before the last words are in: the capsule's next view. `heard`: the best words
   * heard so far (the last partial). */
  released(heard: string): void;
  /** The last words are taking a while: the capsule says so, with Esc to stop. */
  stillHearing?(): void;
  /** Runs beside microphone opening, after the press-time checks succeeded. */
  prepared?(app: string | null): void;
  /** Compose can execute the words. Only a final transcript may reach its heard handler. */
  requireFinal?: boolean;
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
  /** The gesture taught where it happens: this key's mode and caps, and the count taught so far. */
  teach?: Teaching;
}

export interface Teaching {
  /** How many presses that heard words have been taught. */
  taught(): number;
  /** A taught press heard words: one more. */
  count(): void;
  /** This key as a hint draws it: hold or tap, and its keycaps. */
  key(): { how: "Hold" | "Tap"; caps: string[] };
}

export const TEACH_PRESSES = 3;
/** A latched press that heard nothing says how to speak at most this often. */
const TAUGHT_AGAIN_MS = 60_000;

/** What the capsule says when a press can't go on: eight words at most, and where there's a fix,
 * its one key. */
export const NOTICES = {
  secureInput: "Not while a password field is active.",
  uncheckedInput: "Couldn't check this field. Try again.",
  serverDown: OUT_OF_REACH,
  speechDown: "Speech is down. Try again in a moment.",
  speechUnsupported: "Add a Deepgram key in Voice settings.",
  speechKeyRefused: "Your speech key didn't work.",
  speechDownloading: DOWNLOAD_FAILURES.stt_preparing,
  speechDownloadBroken: DOWNLOAD_FAILURES.stt_download_broken,
  speechDownloadFailed: DOWNLOAD_FAILURES.stt_download_failed,
  badTake: "That recording didn't take. Try again.",
  micFailed: "Atlas needs the microphone.",
  micLost: "Your microphone stopped. Reconnect it.",
  empty: "Didn't catch that.",
  // Nothing but digital silence came from the mic: muted, turned all the way down, or another
  // input.
  silentMic: "Your microphone is silent.",
};

const FAILURE_NOTICES: Partial<Record<string, string>> = {
  stt_unavailable: NOTICES.speechDown,
  stt_unsupported: NOTICES.speechUnsupported,
  stt_key_refused: NOTICES.speechKeyRefused,
  stt_preparing: NOTICES.speechDownloading,
  stt_download_broken: NOTICES.speechDownloadBroken,
  stt_download_failed: NOTICES.speechDownloadFailed,
  bad_request: NOTICES.badTake,
};

export const NOTICE_ACTS: Partial<Record<keyof typeof NOTICES, NoticeAct>> = {
  micFailed: { label: "Open Settings", does: "mic-settings" },
  silentMic: { label: "Sound settings", does: "sound-settings" },
  speechKeyRefused: { label: "Open Settings", does: "speech-settings" },
};

export function noticeView(text: string, act?: NoticeAct): CapsuleView {
  return act ? { kind: "notice", text, act } : { kind: "notice", text };
}

const noticeOf = (text: string): CapsuleView =>
  noticeView(
    text,
    text === NOTICES.micFailed
      ? NOTICE_ACTS.micFailed
      : text === NOTICES.silentMic
        ? NOTICE_ACTS.silentMic
        : text === NOTICES.speechKeyRefused
          ? NOTICE_ACTS.speechKeyRefused
          : undefined,
  );

/** PCM16 mono at 16 kHz. */
const PCM16_BYTES_PER_MS = 32;

/** A tapped press ends after this much of it past its tone was heard with no words: counted on the
 * clock, or, from an engine hearing it on its own computer, by how far that engine has heard. */
const NO_SPEECH_MS = 4_000;
/** However far the engine has heard, a tapped press with no words ends this long after its tone. */
const NO_SPEECH_CAP_MS = 12_000;
const STILL_HEARING_MS = 3_000;
const LONGEST_PRESS_MS = 10 * 60_000;
/** How long a released press waits for the renderer to flush the mic's last samples. */
const MIC_CLOSE_MS = 500;

interface PressMic {
  audio: TakeAudio | null;
  audioClosed: boolean;
  live: boolean;
  echoCancelling: boolean;
  failed: boolean;
  chunks: number;
  sinceTone: { loudness: number; ms: number }[];
  silentChunks: number;
  audioMs: number;
  toneAtMs: number;
  toneEcho: ArrayBuffer[] | null;
  closing?: Promise<boolean>;
  closed?: (drained: boolean) => void;
}

interface PressTimers {
  noSpeech?: ReturnType<typeof setTimeout>;
  noSpeechCap?: ReturnType<typeof setTimeout>;
  noSpeechAgain?: ReturnType<typeof setTimeout>;
  stillHearing?: ReturnType<typeof setTimeout>;
  cap?: ReturnType<typeof setTimeout>;
}

interface Press<Voice> {
  id: string;
  app: string | null;
  buffered: ArrayBuffer[];
  heard: string;
  ready: boolean;
  queued: GestureAction[];
  phase: "listening" | "transcribing" | "recovering";
  mic: PressMic;
  engineHeardMs?: number;
  voiceChecked: boolean;
  awaitingSpeech: boolean;
  spoke: boolean;
  started: boolean;
  latched: boolean;
  teach: boolean;
  voice?: Voice;
  timers: PressTimers;
}

/**
 * Runs one press at a time from the gesture's actions. The mic opens at key-down (`prepare`)
 * and its audio is held until the press is real (`begin`), so the first word isn't clipped.
 * Every way a press ends calls `onTakeEnded` exactly once.
 */
export class Listening<Voice extends VoiceTake = VoiceTake> {
  private press: Press<Voice> | undefined;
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

  /** A tapped press that heard no words ends saying so: how to speak while it is still being
   * taught, else that it didn't catch anything. */
  private heardNoSpeech(): void {
    const key = this.ports.teach?.key();
    const now = Date.now();
    if (key && !this.ports.somethingStandsUnder?.() && now - this.toldHowAt >= TAUGHT_AGAIN_MS) {
      this.toldHowAt = now;
      this.drop({ kind: "notice", text: "and speak", how: key.how, caps: key.caps }, "cancel");
      return;
    }
    this.drop(noticeOf(NOTICES.empty), "cancel");
  }

  micEvent(event: MicEvent): void {
    const press = this.press;
    if (!press || event.takeId !== press.id) return;
    if (event.kind === "live") {
      press.mic.live = true;
      press.mic.echoCancelling = event.echoCancelling === true;
      this.soundStart(press);
    } else if (event.kind === "audio") {
      if (press.mic.audioClosed) return;
      press.mic.chunks += 1;
      press.mic.audioMs += event.pcm.byteLength / PCM16_BYTES_PER_MS;
      const loudness = chunkLoudness(event.pcm);
      if (loudness < SILENT_RMS) press.mic.silentChunks += 1;
      if (press.awaitingSpeech)
        press.mic.sinceTone.push({ loudness, ms: event.pcm.byteLength / PCM16_BYTES_PER_MS });
      if (!press.mic.toneEcho) this.pass(press, event.pcm);
      else {
        press.mic.toneEcho.push(event.pcm);
        if (press.mic.audioMs - press.mic.toneAtMs >= TONE_ECHO_MS) this.passToneEcho(press, false);
      }
    } else if (event.kind === "closed") {
      press.mic.closed?.(event.drained);
    } else {
      press.mic.failed = true;
      this.fail(
        ["no_audio", "audio_stalled", "track_ended", "no_microphone"].includes(event.reason)
          ? NOTICES.micLost
          : NOTICES.micFailed,
      );
    }
  }

  /** The mic's audio on to the take, and kept for a retry. */
  private pass(press: Press<Voice>, pcm: ArrayBuffer): void {
    press.mic.audio?.append(pcm);
    if (press.phase === "recovering") return;
    if (press.voice) press.voice.sendAudio(pcm);
    else press.buffered.push(pcm);
  }

  /** The audio held since the tone, on without the tone heard back. */
  private passToneEcho(press: Press<Voice>, endsTake = true): void {
    const held = press.mic.toneEcho;
    press.mic.toneEcho = null;
    if (!held?.length) return;
    const heard = new Int16Array(held.reduce((bytes, pcm) => bytes + pcm.byteLength, 0) / 2);
    let at = 0;
    for (const pcm of held) {
      heard.set(new Int16Array(pcm), at);
      at += pcm.byteLength / 2;
    }
    const echoCancelling = press.mic.echoCancelling;
    const cleaned = withoutToneEcho(heard, {
      echoCancelling,
      endsTake,
      heard: (sounds) =>
        console.info(
          `[voice] the start tone's moment, echo cancelling ${echoCancelling ? "on" : "off"}: ${
            sounds
              .map(
                (sound) =>
                  `from ${sound.fromMs} ms, ${sound.ms} ms long at ${sound.dbfs} dBFS, ` +
                  `${sound.kept ? "kept" : "faded"} (loud for ${sound.loudMs} ms)`,
              )
              .join("; ") || "no early sound"
          }`,
        ),
    });
    this.pass(press, cleaned.buffer);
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
      mic: {
        audio: this.ports.interrupted ? new TakeAudio() : null,
        audioClosed: false,
        live: false,
        echoCancelling: false,
        failed: false,
        chunks: 0,
        sinceTone: [],
        silentChunks: 0,
        audioMs: 0,
        toneAtMs: 0,
        toneEcho: null,
      },
      voiceChecked: false,
      awaitingSpeech: false,
      spoke: false,
      started: false,
      latched: false,
      teach: false,
      timers: {},
    };
    this.press = press;
    this.ports.capsule.pressOpen?.();
    if (this.ports.beadAtKeyDown?.()) {
      this.ports.capsule.pressed?.(keyAt);
      this.ports.capsule.show({
        kind: "listening",
        bead: true,
        ...(this.ports.mode && { mode: this.ports.mode }),
      });
    }
    const [secure, { app, window }] = await Promise.all([
      this.ports.helper.secureInputOn(this.ports.mode !== undefined),
      this.ports.helper.frontmost(),
    ]);
    if (this.press !== press) return;
    if (window) this.ports.capsule.frontWindow?.(window);
    const refusal: Refusal | null =
      secure !== false
        ? { text: secure ? NOTICES.secureInput : NOTICES.uncheckedInput }
        : (this.ports.refusal?.() ?? null);
    if (refusal) {
      this.ports.capsule.cue("error");
      this.settle(noticeView(refusal.text, refusal.act));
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
    const teaching = this.ports.teach;
    const teach =
      teaching && teaching.taught() < TEACH_PRESSES
        ? latched || teaching.key().how === "Tap"
          ? "tap"
          : "hold"
        : undefined;
    press.teach = teach !== undefined;
    this.ports.capsule.show({
      kind: "listening",
      ...(teach && { teach }),
      ...(this.ports.mode && { mode: this.ports.mode }),
      ...(this.ports.mode === "dictate" && press.app && { app: press.app }),
    });
    press.voice = this.ports.openVoice(
      { takeId: press.id, app: press.app },
      {
        onPartial: (text) => {
          press.heard = text;
          if (!spoken(text)) return;
          press.spoke = true;
          this.maybeSpoke(press);
        },
        onHeard: (ms, voiceChecked) => {
          press.engineHeardMs = ms;
          if (voiceChecked) press.voiceChecked = true;
          if (press.awaitingSpeech && ms - press.mic.toneAtMs >= NO_SPEECH_MS)
            this.noSpeechYet(press);
        },
        onFailure: (code) => {
          const engineSaid = FAILURE_NOTICES[code];
          if (
            this.press === press &&
            (press.phase === "listening" || press.phase === "transcribing")
          )
            this.fail(engineSaid ?? NOTICES.serverDown);
        },
      },
    );
    press.latched = latched;
    press.timers.cap = setTimeout(() => void this.finish(), LONGEST_PRESS_MS);
    for (const pcm of press.buffered) press.voice.sendAudio(pcm);
    press.buffered = [];
    this.ports.escape.arm(() => this.cancel());
    this.soundStart(press);
  }

  private soundStart(press: Press<Voice>): void {
    if (press.started || !press.mic.live || !press.voice) return;
    press.started = true;
    press.mic.toneAtMs = press.mic.audioMs;
    if (this.ports.capsule.soundsOn !== false) press.mic.toneEcho = [];
    if (press.latched) {
      press.awaitingSpeech = true;
      press.timers.noSpeech = setTimeout(() => {
        if (press.awaitingSpeech && press.engineHeardMs === undefined) this.noSpeechYet(press);
      }, NO_SPEECH_MS);
      press.timers.noSpeechCap = setTimeout(() => this.heardNoSpeech(), NO_SPEECH_CAP_MS);
      this.maybeSpoke(press);
    }
    this.ports.capsule.cue("start");
    this.ports.capsule.announce?.("Listening");
  }

  /** A tapped press with no words yet ends, unless a voice is arriving: someone who paused to
   * think and has just begun speaking, whose first words the engine hasn't made out yet. An
   * engine's voice detector says so itself (it heard 4 s only with nothing left to make out);
   * otherwise the mic's loudness does, and the press looks again shortly, until the words come,
   * the voice is over, or the 12 s cap. */
  private noSpeechYet(press: Press<Voice>): void {
    clearTimeout(press.timers.noSpeechAgain);
    if (this.press !== press || !press.awaitingSpeech) return;
    if (press.voiceChecked) return this.heardNoSpeech();
    const voice = voiceLately(press.mic.sinceTone, heardSinceTone(press));
    if (voice !== "none" || voiceNotOver(press)) {
      const again = voice === "begun" ? VOICE_MS : LATELY_MS;
      press.timers.noSpeechAgain = setTimeout(() => this.noSpeechYet(press), again);
      return;
    }
    this.heardNoSpeech();
  }

  /** A tapped press's words keep it open: the tone heard back never reaches the engine
   * (`withoutToneEcho`), and no level of the room or the voice decides. */
  private maybeSpoke(press: Press<Voice>): void {
    if (!press.awaitingSpeech || !press.spoke) return;
    press.awaitingSpeech = false;
    clearTimeout(press.timers.noSpeech);
    clearTimeout(press.timers.noSpeechCap);
    clearTimeout(press.timers.noSpeechAgain);
  }

  private async finish(): Promise<void> {
    const press = this.press;
    if (!press?.voice || press.phase !== "listening") return;
    press.phase = "transcribing";
    const voice = press.voice;
    this.stopTimers(press);
    this.ports.released(press.heard);
    this.ports.escape.arm(() => this.cancel());
    press.timers.stillHearing = setTimeout(() => this.ports.stillHearing?.(), STILL_HEARING_MS);
    const releasedAt = performance.now();
    const drained = await this.closeMic(press);
    if (this.press !== press || press.phase !== "transcribing") return;
    // A request that may have lost its end must not run. Dictated words are kept for the user.
    if (this.ports.mode && !drained) {
      if (!this.ports.requireFinal) {
        // The first moments of a short take may still be waiting here.
        this.passToneEcho(press);
        const last = await voice.stop().catch(() => "");
        if (this.press !== press || press.phase !== "transcribing") return;
        if (spoken(last)) press.heard = last;
      }
      return this.fail(NOTICES.micLost);
    }
    const drainMs = Math.round(performance.now() - releasedAt);
    this.passToneEcho(press);
    const sttAt = performance.now();
    let refused = false;
    let text: string;
    try {
      text = await voice.stop();
    } catch (error) {
      // A socket failure may already have ended this press or started Dictate recovery.
      if (this.press !== press || press.phase !== "transcribing") return;
      const code = error instanceof Error ? error.message : "";
      if (this.ports.requireFinal || this.ports.mode) {
        this.fail(FAILURE_NOTICES[code] ?? NOTICES.serverDown);
        return;
      }
      refused = code === "stt_key_refused";
      text = press.heard;
    }
    if (this.press !== press || press.phase !== "transcribing") return;
    const sttMs = Math.round(performance.now() - sttAt);
    this.stopTimers(press);
    if (!spoken(text) && refused) {
      this.ports.capsule.cue("cancel");
      this.settle(noticeOf(NOTICES.speechKeyRefused));
      return;
    }
    if (!spoken(text)) {
      this.ports.heardNothing?.(voice);
      this.ports.capsule.cue("cancel");
      const silent = silentTake(press.mic);
      this.settle(noticeOf(silent ? NOTICES.silentMic : NOTICES.empty), { nothingSaid: !silent });
      return;
    }
    if (press.teach) this.ports.teach?.count();
    const deliverAt = performance.now();
    try {
      await this.ports.heard(text, press.app, voice);
    } finally {
      const deliverMs = Math.round(performance.now() - deliverAt);
      const totalMs = Math.round(performance.now() - releasedAt);
      console.info(
        `[voice] release-to-done (${press.app ?? "unknown"}): drain=${drainMs}ms stt=${sttMs}ms deliver=${deliverMs}ms total=${totalMs}ms`,
      );
      if (this.press === press) this.end({ kind: "heard" });
    }
  }

  private closeMic(press: Press<Voice>): Promise<boolean> {
    return (press.mic.closing ??= new Promise<boolean>((resolve) => {
      const closed = (drained: boolean) => {
        press.mic.audioClosed = true;
        delete press.mic.closed;
        clearTimeout(timer);
        resolve(drained);
      };
      const timer = setTimeout(() => closed(false), MIC_CLOSE_MS);
      press.mic.closed = closed;
      this.ports.capsule.closeMic(press.id);
    }));
  }

  private fail(notice: string): void {
    const press = this.press;
    if (press?.phase === "recovering") {
      press.mic.closed?.(false);
      return;
    }
    if (press?.voice && this.ports.interrupted) {
      void this.recover({ press, notice });
      return;
    }
    this.drop(noticeOf(notice));
  }

  private async recover({ press, notice }: { press: Press<Voice>; notice: string }): Promise<void> {
    press.phase = "recovering";
    this.stopTimers(press);
    press.voice?.cancel();
    const drained = await this.closeMic(press);
    if (this.press !== press) return;
    this.passToneEcho(press);
    const audio = drained && !press.mic.failed ? press.mic.audio?.release() : undefined;
    this.ports.capsule.cue("error");
    this.settle(noticeOf(notice));
    if (!this.press)
      this.ports.interrupted?.({
        text: press.heard,
        app: press.app,
        notice,
        ...(audio !== undefined && { audio }),
      });
  }

  private drop(view: CapsuleView, cue?: "cancel"): void {
    const press = this.press;
    if (!press) return;
    press.mic.closed?.(false);
    this.ports.capsule.dropMic(press.id);
    if (cue) this.ports.capsule.cue(cue);
    else if (view.kind === "notice") this.ports.capsule.cue("error");
    else if (press.voice) this.ports.capsule.cue("cancel");
    press.voice?.cancel();
    this.settle(view.kind === "hidden" && !press.voice ? { kind: "hidden", closing: false } : view);
  }

  /** Ends the press on `view`, unless something stands under it: then a press that said nothing
   * (`nothingSaid`, a hidden view by default) or whose notice has no key to fix it ends quiet,
   * that notice its line. */
  private settle(view: CapsuleView, { nothingSaid = view.kind === "hidden" } = {}): void {
    if (this.ports.somethingStandsUnder?.()) {
      if (nothingSaid) return this.end({ kind: "quiet", line: null });
      if (view.kind === "notice" && !view.act && !view.caps)
        return this.end({ kind: "quiet", line: view.text });
    }
    this.ports.capsule.show(view);
    this.end({ kind: "shown" });
  }

  private stopTimers(press: Press<Voice>): void {
    this.ports.escape.disarm();
    press.awaitingSpeech = false;
    clearTimeout(press.timers.noSpeech);
    clearTimeout(press.timers.noSpeechCap);
    clearTimeout(press.timers.noSpeechAgain);
    clearTimeout(press.timers.stillHearing);
    clearTimeout(press.timers.cap);
  }

  private end(end: PressEnd): void {
    if (this.press) this.stopTimers(this.press);
    this.press = undefined;
    this.ports.onTakeEnded(end);
  }
}
