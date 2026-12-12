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
import { signInOf } from "../whose-sign-in";
import { mainFetch } from "../network";

/** A take being recorded: the meeting it is of (null for one off the calendar) and whose it is. */
export type LiveMeeting = Pick<RecordingRegisterParams, "recording_id" | "title" | "started_at"> & {
  meeting_id: string | null;
  owner?: string;
};
type SpoolRecord = RecordingRegisterParams & Pick<LiveMeeting, "owner">;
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
/** A recorder that stopped without Atlas (a quit, a crash) may still be finishing its audio file;
 * one changed this recently isn't recovered yet. */
const STILL_WRITTEN_MS = 30_000;
const MAX_TITLE_CHARS = 300;
const stillBeingWritten = (audio: { mtimeMs: number }): boolean =>
  Date.now() - audio.mtimeMs < STILL_WRITTEN_MS;
const clampTitle = (title: string): string =>
  title.length > MAX_TITLE_CHARS ? title.slice(0, MAX_TITLE_CHARS) : title;
const clampEndedAt = (startedAt: string, endedAt: string): string => {
  const startMs = Date.parse(startedAt);
  const endMs = Date.parse(endedAt);
  if (Number.isFinite(startMs) && (!Number.isFinite(endMs) || endMs < startMs)) {
    return startedAt;
  }
  return endedAt;
};

export class MeetingOutbox {
  private replaying: Promise<void> | null = null;
  private recovering: Promise<void> | null = null;
  private recoverFailed = 0;
  private recoverProblem: string | null = null;
  private readonly active = new Set<string>();
  private readonly refused = new Set<string>();
  /** Cuts off the sends of the replay under way (`sendNow`). */
  private cut = new AbortController();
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
    live.owner = signInOf(server);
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
    const clampedEndedAt = clampEndedAt(live.started_at, endedAt);
    const clampedTitle = clampTitle(live.title);
    await this.atomic(`${live.recording_id}.live.json`, {
      ...live,
      title: clampedTitle,
      ended_at: clampedEndedAt,
      ...caveats,
    });
    const hash = createHash("sha256");
    // Without an encoding a file stream yields only Buffers.
    for await (const bytes of createReadStream(path))
      if (Buffer.isBuffer(bytes)) hash.update(bytes);
    const meta: SpoolRecord = {
      ...live,
      title: clampedTitle,
      ended_at: clampedEndedAt,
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
    let failed = 0;
    for (const file of await readdir(this.directory)) {
      if (!file.endsWith(".live.json")) continue;
      const livePath = join(this.directory, file);
      try {
        const liveInfo = await stat(livePath);
        const live = readJson(await readFile(livePath, "utf8"));
        if (!isInterruptedTake(live)) {
          failed += 1;
          continue;
        }
        if (this.active.has(live.recording_id)) continue;
        const audioPath = this.audio(live.recording_id);
        const info = await stat(audioPath).catch(() => null);
        if (info === null || info.size === 0) {
          if (!stillBeingWritten(liveInfo))
            await removeEmptyTake(livePath, audioPath, info !== null);
          continue;
        }
        if (stillBeingWritten(info)) continue;
        await this.finish(live, live.ended_at ?? info.mtime.toISOString(), {
          ended_by: "external",
        });
      } catch {
        failed += 1;
      }
    }
    this.recoverFailed = failed;
    this.recoverProblem =
      failed > 0
        ? "An interrupted meeting recording is kept on this computer but couldn't be recovered yet."
        : null;
    if (failed > 0) {
      this.changed((await this.pending()).length + failed, this.recoverProblem);
    }
  }
  /** Sign out, while the key still works: sends every recording waiting here, a take finished
   * while a send was under way among them, for at most `ms`. A send still going then is cut off,
   * and what isn't sent stays for `forget`. */
  async sendNow(ms: number): Promise<void> {
    const cut = this.cut;
    const timer = setTimeout(() => cut.abort(), ms);
    const cutOff = new Promise<void>((resolve) =>
      cut.signal.addEventListener("abort", () => resolve(), { once: true }),
    );
    const sendAll = async () => {
      await this.replaying;
      if (!cut.signal.aborted) await this.replay();
    };
    try {
      await Promise.race([sendAll(), cutOff]);
    } finally {
      clearTimeout(timer);
      this.cut = new AbortController();
    }
  }
  /** Sign out: deletes every recording waiting here, once a send under way has finished, so
   * nobody's meetings stay on this computer after them. A take still recording is stopped first
   * (`forgetMeetings`). */
  async forget(): Promise<void> {
    await this.replaying;
    await rm(this.directory, { recursive: true, force: true });
    this.changed(0, null);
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
    const { signal } = this.cut;
    const files = await this.pending();
    this.changed(files.length + this.recoverFailed, this.recoverProblem);
    const kept = new Map<Kept, number>();
    const report = async (stopped?: Stopped) => {
      const words = [...kept].map(([why, count]) => KEPT_WORDS[why](count));
      if (this.recoverProblem) words.push(this.recoverProblem);
      if (stopped) words.push(STOPPED_WORDS[stopped]);
      this.changed((await this.pending()).length + this.recoverFailed, words.join(" ") || null);
    };
    for (const file of files) {
      const sent = await this.send(file, signal).catch((): Sent => "unreachable");
      if (sent === "sent") await report();
      else if (isKept(sent)) {
        kept.set(sent, (kept.get(sent) ?? 0) + 1);
        await report();
      } else return report(sent);
    }
  }
  private async send(file: string, signal: AbortSignal): Promise<Sent> {
    const meta = readJson(await readFile(join(this.directory, file), "utf8").catch(() => ""));
    if (!isSpoolRecord(meta)) return "unreadable";
    if (this.refused.has(meta.recording_id)) return "refused";
    const server = this.connection();
    if (!server) return "unreachable";
    if (meta.owner !== signInOf(server)) return "another sign-in";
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
      await this.atomic(file, meta);
    }
    const params = {
      ...meta,
      title: clampTitle(meta.title),
      ended_at: clampEndedAt(meta.started_at, meta.ended_at),
    };
    delete params.owner;
    const sent = await this.register(server, params).then((): Sent => "sent", registered);
    const stored =
      sent === "sent" ? await this.upload(server, meta.recording_id, audio, signal) : sent;
    if (stored === "refused") this.refused.add(meta.recording_id);
    if (stored !== "sent") return stored;
    await rm(join(this.directory, file));
    await rm(audio, { force: true });
    return "sent";
  }
  private async upload(
    server: Connection,
    id: string,
    audio: string,
    signal: AbortSignal,
  ): Promise<Sent> {
    const stream = createReadStream(audio);
    try {
      const init = {
        method: "PUT",
        headers: { ...clientHeaders(server.token), "Content-Type": "audio/mp4" },
        body: Readable.toWeb(stream),
        duplex: "half" as const,
        signal: AbortSignal.any([AbortSignal.timeout(30 * 60_000), signal]),
      };
      const response = await mainFetch(`${server.serverUrl}/recordings/${id}/audio`, init);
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

async function removeEmptyTake(
  livePath: string,
  audioPath: string,
  hasAudio: boolean,
): Promise<void> {
  await rm(livePath, { force: true });
  if (hasAudio) await rm(audioPath, { force: true });
}
