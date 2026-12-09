// Keeps failed Dictate words and short-lived audio for Copy or explicit transcription retry.
import type { Connection } from "../connection";
import type { CapsuleView } from "../../preload/bridge";
import type { TakePorts, VoiceTake } from "./take";

const AUDIO_KEEP_MS = 5 * 60_000;
type Recording = { chunks: readonly ArrayBuffer[]; timer: ReturnType<typeof setTimeout> };
interface Kept {
  text: string;
  app: string | null;
  line: string;
  audio?: Recording | undefined;
  connection: Connection | null;
}
type State =
  | { kind: "idle" }
  | { kind: "kept"; record: Kept }
  | { kind: "retrying"; record: Kept; voice?: VoiceTake };
type Ports = Pick<
  TakePorts,
  "capsule" | "clipboard" | "escape" | "openVoice" | "newTakeId" | "pasteKey" | "connection"
>;

export class DictateRecovery {
  private state: State = { kind: "idle" };
  constructor(private readonly ports: Ports) {}

  get active(): boolean {
    return this.state.kind !== "idle";
  }
  get busy(): boolean {
    return this.state.kind === "retrying";
  }

  /** Replaces earlier recovery; audio stays in memory and expires five minutes later. */
  keep({
    text,
    app = null,
    notice,
    audio,
    connection = null,
  }: {
    text: string;
    app?: string | null;
    notice: string;
    audio?: readonly ArrayBuffer[];
    connection?: Connection | null;
  }): void {
    this.close();
    if (!text.trim() && !audio?.length) return;
    const record: Kept = {
      text,
      app,
      connection,
      line: audio?.length ? `${notice} Retry within five minutes.` : notice,
    };
    if (audio?.length)
      record.audio = {
        chunks: audio,
        timer: setTimeout(() => this.expire(record), AUDIO_KEEP_MS),
      };
    this.state = { kind: "kept", record };
    this.ports.escape.arm(() => this.close());
    this.show();
  }

  close(): void {
    const state = this.state;
    if (state.kind === "idle") return;
    this.state = { kind: "idle" };
    this.clearAudio(state.record);
    if (state.kind === "retrying") state.voice?.cancel();
    this.ports.escape.disarm();
    this.ports.capsule.show({ kind: "hidden" });
  }

  copy(selected?: string): void {
    const state = this.state;
    if (state.kind === "idle" || !(selected || state.record.text)) return;
    const record = state.record;
    const show = (line: string) => {
      if (this.state.kind !== "idle" && this.state.record === record) {
        record.line = line;
        this.show();
      }
    };
    void this.ports.clipboard.writeText(selected || record.text).then(
      () => show(`Copied. Press ${this.ports.pasteKey ?? "⌘V"}.`),
      () => show("Couldn't copy. Your words are kept here."),
    );
  }

  /** Retry recognizes retained audio for review, under the original sign-in only. */
  retry(): void {
    const state = this.state;
    if (state.kind !== "kept" || !state.record.audio) return;
    if (!this.sameConnection(state.record)) {
      this.signInChanged(state.record);
      return;
    }
    void this.transcribe(state.record);
  }

  private async transcribe(record: Kept): Promise<void> {
    const audio = record.audio;
    if (!audio) return;
    const attempt: Extract<State, { kind: "retrying" }> = { kind: "retrying", record };
    this.state = attempt;
    this.show();
    try {
      const voice = this.ports.openVoice(
        { takeId: this.ports.newTakeId(), app: record.app },
        { onPartial: () => undefined, onFailure: () => this.failed(attempt) },
      );
      if (this.state !== attempt) {
        voice.cancel();
        return;
      }
      if (!this.sameConnection(record)) {
        this.signInChanged(record);
        voice.cancel();
        return;
      }
      attempt.voice = voice;
      for (const chunk of audio.chunks) voice.sendAudio(chunk);
      const text = (await voice.stop()).trim();
      if (this.state !== attempt) return;
      if (!text) {
        this.failed(attempt);
        return;
      }
      this.clearAudio(record);
      record.text = text;
      record.line = "Recovered. Review these words, then copy them.";
      this.state = { kind: "kept", record };
      this.ports.capsule.cue("success");
      this.show();
    } catch {
      this.failed(attempt);
    }
  }

  private sameConnection(record: Kept): boolean {
    const current = this.ports.connection();
    return (
      !!record.connection?.token &&
      !!current &&
      current.serverUrl === record.connection.serverUrl &&
      current.token === record.connection.token
    );
  }

  private signInChanged(record: Kept): void {
    this.clearAudio(record);
    record.line = "Atlas's sign-in changed. Your words are kept; record again.";
    this.state = { kind: "kept", record };
    this.show();
  }

  private failed(attempt: Extract<State, { kind: "retrying" }>): void {
    if (this.state !== attempt) return;
    this.state = { kind: "kept", record: attempt.record };
    attempt.voice?.cancel();
    attempt.record.line = "Couldn't retry. Your recording and recognized words are kept here.";
    this.ports.capsule.cue("error");
    this.show();
  }

  private expire(record: Kept): void {
    const state = this.state;
    if (state.kind === "idle" || state.record !== record) return;
    this.state = { kind: "kept", record };
    this.clearAudio(record);
    if (state.kind === "retrying") state.voice?.cancel();
    record.line = record.text
      ? "The recording expired. Your recognized words are still here to copy."
      : "The recording expired. Start a new dictation.";
    this.show();
  }

  private clearAudio(record: Kept): void {
    clearTimeout(record.audio?.timer);
    record.audio = undefined;
  }

  private show(): void {
    const state = this.state;
    if (state.kind === "idle") return;
    const view: CapsuleView = {
      kind: "answer",
      text: state.record.text,
      insertable: false,
      line: state.kind === "retrying" ? "Transcribing your recording…" : state.record.line,
      ...(state.record.audio && { retry: state.kind === "retrying" ? "working" : "ready" }),
    };
    this.ports.capsule.show(view);
  }
}
