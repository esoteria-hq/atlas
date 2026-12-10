// The Glances kept on this Mac and not yet on the engine: one file each in a folder only the user
// can read, sent in batches and removed only once the engine confirms them; Forget everything and
// Sign out empty it. Each carries whose sign-in it was taken under, and only that sign-in sends it:
// one taken while signed out is never kept, and one left from another sign-in is deleted unsent.
import { chmod, mkdir, readFile, readdir, rename, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { type DesktopGlancesParams, type Glance, MOST_IN_A_BATCH } from "../../contract/generated";
import { type SocketConnectionState, EngineError } from "../../shared/engine-client";
import { isFiniteNumber, isRecord, isString, isStringOrNull, readJson } from "../../shared/narrow";
import type { GlanceTally } from "./tally";

/** How often what waits is sent, besides whenever the engine comes back. */
export const SEND_EVERY_MS = 3 * 60_000;
/** Maximum Glances held on disk while offline; oldest files drop once exceeded. */
export const MAX_HELD = 200;
/** A file the outbox wrote: the time it was taken in milliseconds, padded so names sort by it,
 * then the Glance's id. */
const FILE = /^\d{15}-[\w-]{1,128}\.json$/;

export interface GlanceLine {
  readonly state: SocketConnectionState;
  once(method: "desktop.glances", params: DesktopGlancesParams): Promise<unknown>;
  onState(listener: (state: SocketConnectionState) => void): () => void;
}

export interface GlanceOutboxOptions {
  directory: string;
  line: GlanceLine;
  deviceId: () => string;
  /** Whether this Device's Glances switch is on: the engine refuses Glances while it is off. */
  switchedOn: () => boolean;
  /** Whose sign-in this computer is under now (whose-sign-in.ts); null while signed out. */
  signedIn: () => string | null;
  tally: GlanceTally;
  /** Maximum queued Glance files kept on disk before dropping the oldest. */
  maxHeld?: number;
}

export class GlanceOutbox {
  private sending: Promise<void> | null = null;
  private sendingNext: Promise<void> | null = null;
  private held = false;
  private directoryReady = false;
  private knownCount: number | null = null;
  private timer: ReturnType<typeof setInterval> | undefined;
  private stopListening: (() => void) | undefined;

  constructor(private readonly options: GlanceOutboxOptions) {}

  get tally(): GlanceTally {
    return this.options.tally;
  }

  /** Sends what waits now, every few minutes (then logging the tally) and on each reconnect. */
  start(): void {
    this.stop();
    this.stopListening = this.options.line.onState((state) => {
      if (state === "open") void this.send();
    });
    this.timer = setInterval(() => {
      void this.send().then(() => this.tally.report());
    }, SEND_EVERY_MS);
    void this.send();
  }

  stop(): void {
    clearInterval(this.timer);
    this.stopListening?.();
    this.stopListening = undefined;
  }

  /** Keeps one Glance on disk, with whose sign-in it was taken under, until the engine confirms
   * it; while held or signed out, keeps none. */
  async put(glance: Glance): Promise<void> {
    const signedIn = this.options.signedIn();
    if (this.held || signedIn === null) return;
    const name = `${String(Math.round(glance.taken_at * 1000)).padStart(15, "0")}-${glance.id}.json`;
    if (!FILE.test(name)) throw new Error("A Glance's id or time can't name its file.");
    await this.folder();
    const path = join(this.options.directory, name);
    const kept: KeptGlance = { ...glance, signed_in: signedIn };
    const body = JSON.stringify(kept);
    try {
      await writeFile(`${path}.partial`, body, { mode: 0o600 });
    } catch (error) {
      if (!isErrno(error, "ENOENT")) throw error;
      this.directoryReady = false;
      this.knownCount = null;
      await this.folder();
      await writeFile(`${path}.partial`, body, { mode: 0o600 });
    }
    await rename(`${path}.partial`, path);
    if (this.held) {
      await rm(path, { force: true });
      this.knownCount = null;
      return;
    }
    const limit = this.options.maxHeld ?? MAX_HELD;
    if (limit > 0) {
      if (this.knownCount === null || this.knownCount + 1 > limit) {
        const queued = await this.names();
        if (queued.length > limit) {
          await Promise.all(
            queued
              .slice(0, queued.length - limit)
              .map((stale) => rm(join(this.options.directory, stale), { force: true })),
          );
        }
        this.knownCount = Math.min(queued.length, limit);
      } else {
        this.knownCount += 1;
      }
    }
  }

  /** Sends everything held, oldest first, a batch at a time, while the switch is on and the engine
   * answers; one send at a time, a call meanwhile sending once more after it, as the send under way
   * may already have found the engine away or nothing to send. Never throws. */
  send(): Promise<void> {
    if (this.sending)
      return (this.sendingNext ??= this.sending.then(() => {
        this.sendingNext = null;
        return this.send();
      }));
    this.sending = this.sendAll()
      .catch((error: unknown) => console.warn(`[glances] couldn't send: ${String(error)}`))
      .finally(() => {
        this.sending = null;
      });
    return this.sending;
  }

  /** Forget everything, before the engine forgets: sends nothing more (a batch under way
   * finishes), deletes every Glance held here, and keeps none taken until `release`, so nothing
   * from before the forget reaches the engine after it. */
  async hold(): Promise<void> {
    this.held = true;
    await this.sending;
    const files = await this.names(true);
    await Promise.all(files.map((name) => rm(join(this.options.directory, name), { force: true })));
    this.knownCount = null;
  }

  /** Once the engine has forgotten, or failed to: keeps and sends Glances again. */
  release(): void {
    this.held = false;
    void this.send();
  }

  private async sendAll(): Promise<void> {
    const { line, tally } = this.options;
    if (!this.options.switchedOn()) return;
    for (;;) {
      if (this.held) return;
      const names = await this.names();
      if (names.length === 0) {
        tally.heldOffline = 0;
        return;
      }
      if (line.state !== "open") {
        tally.heldOffline = names.length;
        return;
      }
      const signedIn = this.options.signedIn();
      if (signedIn === null) return;
      const batch = await this.batch(names, signedIn);
      if (batch.length === 0) continue;
      const answer = await this.deliver(batch.map(({ glance }) => glance));
      if (answer === "kept") {
        await Promise.all(
          batch.map(({ name }) => rm(join(this.options.directory, name), { force: true })),
        );
        this.knownCount = null;
        tally.sent += batch.length;
        continue;
      }
      if (answer === "refused" && (await this.dropRefused(batch))) continue;
      if (answer === "unreached") tally.heldOffline = names.length;
      return;
    }
  }

  private async deliver(glances: Glance[]): Promise<"kept" | "refused" | "unreached"> {
    try {
      await this.options.line.once("desktop.glances", {
        device_id: this.options.deviceId(),
        glances,
      });
      return "kept";
    } catch (error) {
      return error instanceof EngineError && error.code !== null ? "refused" : "unreached";
    }
  }

  private async dropRefused(batch: { name: string; glance: Glance }[]): Promise<boolean> {
    if ((await this.deliver([])) !== "kept") return false;
    for (const { name, glance } of batch) {
      if (this.held) return false;
      const answer = await this.deliver([glance]);
      if (answer === "unreached") return false;
      if (answer === "kept") this.options.tally.sent += 1;
      else console.warn(`[glances] the engine refused Glance ${glance.id}; it was dropped`);
      await rm(join(this.options.directory, name), { force: true });
      this.knownCount = null;
    }
    return true;
  }

  /** The next Glances to send, `signedIn`'s alone: a file of another sign-in's, one naming no
   * sign-in, or one that can't be read is deleted. */
  private async batch(
    names: string[],
    signedIn: string,
  ): Promise<{ name: string; glance: Glance }[]> {
    const entries = await Promise.all(
      names.slice(0, MOST_IN_A_BATCH).map(async (name) => {
        const path = join(this.options.directory, name);
        const kept = readJson(await readFile(path, "utf8").catch(() => ""));
        if (isKeptGlance(kept) && kept.signed_in === signedIn) {
          const { signed_in: _whose, ...glance } = kept;
          return { name, glance };
        }
        await rm(path, { force: true });
        this.knownCount = null;
        return null;
      }),
    );
    return entries.filter((entry): entry is { name: string; glance: Glance } => entry !== null);
  }

  private async names(partial = false): Promise<string[]> {
    const names = await readdir(this.options.directory).catch(() => [] as string[]);
    return names
      .filter((name) => FILE.test(name) || (partial && name.endsWith(".json.partial")))
      .sort();
  }

  private async folder(): Promise<void> {
    if (this.directoryReady) return;
    await mkdir(this.options.directory, { recursive: true, mode: 0o700 });
    if (process.platform !== "win32") await chmod(this.options.directory, 0o700);
    this.directoryReady = true;
  }
}

function isErrno(error: unknown, code: string): boolean {
  return error instanceof Error && "code" in error && error.code === code;
}

/** A Glance as this outbox keeps it: with whose sign-in it was taken under. */
type KeptGlance = Glance & { signed_in: string };

/** A Glance as this outbox wrote it; a file from an older app is checked before it is sent. */
function isKeptGlance(value: unknown): value is KeptGlance {
  return (
    isRecord(value) &&
    isString(value.signed_in) &&
    isString(value.id) &&
    isFiniteNumber(value.taken_at) &&
    isString(value.app) &&
    isString(value.bundle_id) &&
    isString(value.title) &&
    isStringOrNull(value.url) &&
    isString(value.text)
  );
}
