// Durable audio and metadata: replay registration/upload until the engine confirms atomic storage;
// a recording with a problem of its own stays here while the ones after it upload.
import { clientHeaders } from "../../shared/client-version";
import { createHash } from "node:crypto";
import { createReadStream } from "node:fs";
import { mkdir, readFile, readdir, rename, rm, stat, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { Readable } from "node:stream";
import {
  RPC_ERROR_CODES,
  type RecordingRegisterParams,
  type SpeakerTurn,
  type TimeSpan,
} from "../../contract/generated";
import { EngineError } from "../../shared/engine-client";
import { isOptional, isRecord, isString, readJson } from "../../shared/narrow";
import type { Connection } from "../connection";

/** A take being recorded: the meeting it is of (null for one off the calendar) and whose it is. */
export type LiveMeeting = Pick<RecordingRegisterParams, "recording_id" | "title" | "started_at"> & {
  meeting_id: string | null;
  owner?: string;
};
type SpoolRecord = RecordingRegisterParams & Pick<LiveMeeting, "owner">;
/** An unfinished take's file: the meeting, and what finish already learned when it got that far. */
type InterruptedTake = LiveMeeting & Partial<RecordingRegisterParams>;

// The spool may hold files an older app wrote, so each is checked before it is replayed.
const ENDED_BY: readonly unknown[] = [
  "schedule",
  "quit",
  "external",
  null,
] satisfies RecordingRegisterParams["ended_by"][];
const isNumber = (value: unknown) => typeof value === "number";
const isTimeSpan = (value: unknown): value is TimeSpan =>
  isRecord(value) && isNumber(value.start) && isNumber(value.end);
const isSpeakerTurnOfNumbers = (value: unknown): value is SpeakerTurn =>
  isRecord(value) && isNumber(value.start) && isNumber(value.end) && isNumber(value.speaker);
const listOf = (check: (item: unknown) => boolean) => (value: unknown) =>
  Array.isArray(value) && value.every(check);

/** The fields a take carries besides its meeting, all optional in the register call. */
function hasValidExtras(take: Record<string, unknown>): boolean {
  return (
    isOptional(take.owner, isString) &&
    isOptional(take.meeting_id, (id) => id === null || isString(id)) &&
    isOptional(take.ended_at, isString) &&
    isOptional(take.sha256, isString) &&
    isOptional(take.speakers, listOf(isSpeakerTurnOfNumbers)) &&
    isOptional(take.ended_by, (by) => ENDED_BY.includes(by)) &&
    isOptional(take.capture_loss_ms, isNumber) &&
    isOptional(take.stalled_ms, isNumber) &&
    isOptional(take.mic_silent, (silent) => typeof silent === "boolean") &&
    isOptional(take.asides, listOf(isTimeSpan))
  );
}
function isInterruptedTake(data: unknown): data is InterruptedTake {
  return (
    isRecord(data) &&
    isString(data.recording_id) &&
    (data.meeting_id === null || isString(data.meeting_id)) &&
    isString(data.title) &&
    isString(data.started_at) &&
    hasValidExtras(data)
  );
}
function isSpoolRecord(data: unknown): data is SpoolRecord {
  return (
    isRecord(data) &&
    isString(data.recording_id) &&
    isString(data.title) &&
    isString(data.started_at) &&
    isString(data.ended_at) &&
    isString(data.sha256) &&
    hasValidExtras(data)
  );
}
/** Why one recording stays on this computer while the ones after it upload. */
type Kept = "unreadable" | "another sign-in" | "no audio" | "refused";
/** Why no recording can upload just now, so the line waits for the next try. */
type Stopped = "unreachable" | "signed out" | "no plan";
type Sent = "sent" | Kept | Stopped;
const KEPT_WORDS: Record<Kept, (count: number) => string> = {
  unreadable: (n) =>
    n === 1
      ? "One recording couldn't be read, so Atlas kept it on this computer without uploading it."
      : `${n} recordings couldn't be read, so Atlas kept them on this computer without uploading them.`,
  "another sign-in": (n) =>
    n === 1
      ? "One recording made under another Atlas sign-in is kept on this computer and isn't uploaded to this one."
      : `${n} recordings made under another Atlas sign-in are kept on this computer and aren't uploaded to this one.`,
  "no audio": (n) =>
    n === 1
      ? "One recording has no audio left on this computer, so it can't be uploaded."
      : `${n} recordings have no audio left on this computer, so they can't be uploaded.`,
  refused: (n) =>
    n === 1
      ? "The server didn't accept one recording, so Atlas kept it on this computer without uploading it."
      : `The server didn't accept ${n} recordings, so Atlas kept them on this computer without uploading them.`,
};
const STOPPED_WORDS: Record<Stopped, string> = {
  unreachable:
    "The recording is saved on this computer. Atlas will upload it when the server is reachable.",
  "signed out":
    "The recording is saved on this computer. Atlas will upload it once you sign in again.",
  "no plan":
    "The recording is saved on this computer. Atlas will upload it once your Atlas plan is active again.",
};
// Only what is wrong with this one recording keeps it back; any other answer is about the server
// or the account, and would fail every recording after it too.
function registered(error: unknown): Sent {
  if (error instanceof EngineError && error.code === RPC_ERROR_CODES.INVALID_PARAMS)
    return "refused";
  throw error;
}
function uploaded(status: number): Sent {
  if (status === 400 || status === 413) return "refused";
  if (status === 401) return "signed out";
  if (status === 402) return "no plan";
  return "unreachable";
}
const isKept = (sent: Sent): sent is Kept => sent in KEPT_WORDS;
const profile = (connection: Connection) =>
  createHash("sha256")
    .update(connection.serverUrl)
    .update("\0")
    .update(connection.token)
    .digest("hex");
export class MeetingOutbox {
  private replaying: Promise<void> | null = null;
  private recovering: Promise<void> | null = null;
  private readonly active = new Set<string>();
  private readonly refused = new Set<string>();
  constructor(
    readonly directory: string,
    private readonly register: (
      server: Connection,
      params: RecordingRegisterParams,
    ) => Promise<unknown>,
    private readonly connection: () => Connection | null,
    private readonly speakers: (audio: string) => Promise<SpeakerTurn[]>,
    private readonly changed: (pending: number, problem: string | null) => void,
  ) {}
  audio(id: string): string {
    return join(this.directory, `${id}.m4a`);
  }
  release(id: string): void {
    this.active.delete(id);
  }
  async begin(live: LiveMeeting): Promise<void> {
    const server = this.connection();
    if (!server) throw new Error("Connect Atlas to your server before recording.");
    live.owner = profile(server);
    await mkdir(this.directory, { recursive: true, mode: 0o700 });
    await this.atomic(`${live.recording_id}.live.json`, live);
    this.active.add(live.recording_id);
  }
  async finish(
    live: LiveMeeting,
    endedAt: string,
    caveats: Partial<RecordingRegisterParams> = {},
  ): Promise<void> {
    const path = this.audio(live.recording_id);
    const size = (await stat(path)).size;
    if (!size) throw new Error("The recorder produced no audio.");
    // Mark finished before inference, so a crash during it cannot lose the take.
    await this.atomic(`${live.recording_id}.live.json`, { ...live, ended_at: endedAt, ...caveats });
    const hash = createHash("sha256");
    // Without an encoding a file stream yields only Buffers.
    for await (const bytes of createReadStream(path))
      if (Buffer.isBuffer(bytes)) hash.update(bytes);
    const meta: SpoolRecord = {
      ...live,
      ended_at: endedAt,
      ...caveats,
      sha256: hash.digest("hex"),
    };
    await this.atomic(`${live.recording_id}.json`, meta);
    await rm(join(this.directory, `${live.recording_id}.live.json`), { force: true });
    this.active.delete(live.recording_id);
    void this.replay();
  }
  recover(): Promise<void> {
    this.recovering ??= this.recoverInterrupted().finally(() => {
      this.recovering = null;
    });
    return this.recovering;
  }
  private async recoverInterrupted(): Promise<void> {
    await mkdir(this.directory, { recursive: true, mode: 0o700 });
    for (const file of await readdir(this.directory)) {
      if (!file.endsWith(".live.json")) continue;
      try {
        const live = readJson(await readFile(join(this.directory, file), "utf8"));
        if (!isInterruptedTake(live))
          throw new Error("The interrupted take's details are unreadable.");
        if (this.active.has(live.recording_id)) continue;
        const info = await stat(this.audio(live.recording_id));
        // The former parent's recorder may still be finalizing; never upload a file it is writing.
        if (Date.now() - info.mtimeMs < 30_000) continue;
        await this.finish(live, live.ended_at ?? info.mtime.toISOString(), {
          ended_by: "external",
        });
      } catch {
        this.changed(
          1,
          "An interrupted meeting recording is kept on this computer but couldn't be recovered yet.",
        );
      }
    }
  }
  replay(): Promise<void> {
    if (this.replaying) return this.replaying;
    this.replaying = this.sendPending().finally(() => {
      this.replaying = null;
    });
    return this.replaying;
  }
  private async pending(): Promise<string[]> {
    // In name order, as Node's readdir happens to give them; a directory's own order is the disk's.
    return (await readdir(this.directory).catch(() => [] as string[]))
      .filter((f) => f.endsWith(".json") && !f.endsWith(".live.json"))
      .sort();
  }
  private async sendPending(): Promise<void> {
    const files = await this.pending();
    this.changed(files.length, null);
    const kept = new Map<Kept, number>();
    const report = async (stopped?: Stopped) => {
      const words = [...kept].map(([why, count]) => KEPT_WORDS[why](count));
      if (stopped) words.push(STOPPED_WORDS[stopped]);
      this.changed((await this.pending()).length, words.join(" ") || null);
    };
    for (const file of files) {
      const sent = await this.send(file).catch((): Sent => "unreachable");
      if (sent === "sent") await report();
      else if (isKept(sent)) {
        kept.set(sent, (kept.get(sent) ?? 0) + 1);
        await report();
      } else return report(sent);
    }
  }
  private async send(file: string): Promise<Sent> {
    const meta = readJson(await readFile(join(this.directory, file), "utf8").catch(() => ""));
    if (!isSpoolRecord(meta)) return "unreadable";
    // Refused once: it can't be accepted as it is, so it isn't streamed again until Atlas restarts.
    if (this.refused.has(meta.recording_id)) return "refused";
    const server = this.connection();
    if (!server) return "unreachable";
    if (meta.owner !== profile(server)) return "another sign-in";
    const audio = this.audio(meta.recording_id);
    const isAudio = await stat(audio).then(
      (info) => info.isFile(),
      () => false,
    );
    if (!isAudio) return "no audio";
    if (meta.speakers === undefined) {
      try {
        meta.speakers = await this.speakers(audio);
      } catch {
        meta.speakers = [];
      }
      // Cache the timeline before any registration, so every retry sends identical metadata.
      await this.atomic(file, meta);
    }
    const params = { ...meta };
    delete params.owner;
    const sent = await this.register(server, params).then((): Sent => "sent", registered);
    const stored = sent === "sent" ? await this.upload(server, meta.recording_id, audio) : sent;
    if (stored === "refused") this.refused.add(meta.recording_id);
    if (stored !== "sent") return stored;
    await rm(join(this.directory, file));
    await rm(audio, { force: true });
    return "sent";
  }
  private async upload(server: Connection, id: string, audio: string): Promise<Sent> {
    const stream = createReadStream(audio);
    try {
      const init = {
        method: "PUT",
        headers: { ...clientHeaders(server.token), "Content-Type": "audio/mp4" },
        body: Readable.toWeb(stream),
        duplex: "half" as const,
        signal: AbortSignal.timeout(30 * 60_000),
      };
      const response = await fetch(`${server.serverUrl}/recordings/${id}/audio`, init);
      if (!response.ok) return uploaded(response.status);
      const answer: unknown = await response.json();
      const confirmed = isRecord(answer) && answer.stored === true && answer.recording_id === id;
      return confirmed ? "sent" : "unreachable";
    } finally {
      stream.destroy();
    }
  }
  private async atomic(name: string, value: unknown): Promise<void> {
    const path = join(this.directory, name);
    await writeFile(`${path}.partial`, JSON.stringify(value), { mode: 0o600 });
    await rename(`${path}.partial`, path);
  }
}
