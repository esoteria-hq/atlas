// The Glances kept on this Mac and not yet on the engine: one file each in a folder only the user
// can read, named so the oldest sorts first, sent `desktop.glances` in batches every few minutes
// and as soon as the engine is back, and removed only once the engine confirms them, as the meeting
// outbox does (meetings/outbox.ts). It survives quitting; Forget everything empties it.
import { chmod, mkdir, readFile, readdir, rename, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { DesktopGlancesParams, Glance } from "../../contract/generated";
import { type ConnectionState, EngineError } from "../../shared/engine-client";
import { isFiniteNumber, isRecord, isString, isStringOrNull, readJson } from "../../shared/narrow";
import type { GlanceTally } from "./tally";

/** How often what waits is sent, besides whenever the engine comes back. */
export const SEND_EVERY_MS = 3 * 60_000;
/** The most one `desktop.glances` takes (the contract's `MOST_IN_A_BATCH`). */
const MOST_IN_A_BATCH = 50;
/** A file the outbox wrote: the time it was taken in milliseconds, padded so names sort by it,
 * then the Glance's id. */
const FILE = /^\d{15}-[\w-]{1,128}\.json$/;

/** The engine as Glances reach it: Compose's connection from main, as the timings' is. */
export interface GlanceLine {
  readonly state: ConnectionState;
  once(method: "desktop.glances", params: DesktopGlancesParams): Promise<unknown>;
  onState(listener: (state: ConnectionState) => void): () => void;
}

export interface GlanceOutboxOptions {
  directory: string;
  line: GlanceLine;
  /** This Device's id, as its hello on the device line says it. */
  deviceId: () => string;
  /** Whether this Device's Glances switch is on: the engine refuses Glances while it is off. */
  switchedOn: () => boolean;
  tally: GlanceTally;
}

export class GlanceOutbox {
  private sending: Promise<void> | null = null;
  /** Held for Forget everything (`hold`): sends nothing and keeps nothing. */
  private held = false;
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

  /** Keeps one Glance on disk until the engine confirms it; while held, keeps none. */
  async put(glance: Glance): Promise<void> {
    if (this.held) return;
    const name = `${String(Math.round(glance.taken_at * 1000)).padStart(15, "0")}-${glance.id}.json`;
    if (!FILE.test(name)) throw new Error("A Glance's id or time can't name its file.");
    await this.folder();
    const path = join(this.options.directory, name);
    await writeFile(`${path}.partial`, JSON.stringify(glance), { mode: 0o600 });
    await rename(`${path}.partial`, path);
    // Held while it was written: Forget everything has already emptied the folder.
    if (this.held) await rm(path, { force: true });
  }

  /** Sends everything held, oldest first, a batch at a time, while the switch is on and the engine
   * answers; one send at a time, a call meanwhile joining it. Never throws. */
  send(): Promise<void> {
    this.sending ??= this.sendAll()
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
    for (const name of await this.names(true))
      await rm(join(this.options.directory, name), { force: true });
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
      const batch = await this.batch(names);
      if (batch.length === 0) continue;
      const answer = await this.deliver(batch.map(({ glance }) => glance));
      if (answer === "kept") {
        for (const { name } of batch) await rm(join(this.options.directory, name), { force: true });
        tally.sent += batch.length;
        continue;
      }
      if (answer === "refused" && (await this.dropRefused(batch))) continue;
      if (answer === "unreached") tally.heldOffline = names.length;
      return;
    }
  }

  /** Sends Glances once: kept, refused by the engine, or not reached (they wait either way). */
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

  /** After a refused batch: when the engine takes this Mac's Glances at all (an empty batch is
   * kept), sends each alone, keeping what it takes and dropping what it refuses, so one Glance it
   * can't keep never holds the rest up. False, holding all, when it refuses this Mac (the switch
   * only just went on, say) or can't be reached. */
  private async dropRefused(batch: { name: string; glance: Glance }[]): Promise<boolean> {
    if ((await this.deliver([])) !== "kept") return false;
    for (const { name, glance } of batch) {
      if (this.held) return false;
      const answer = await this.deliver([glance]);
      if (answer === "unreached") return false;
      if (answer === "kept") this.options.tally.sent += 1;
      else console.warn(`[glances] the engine refused Glance ${glance.id}; it was dropped`);
      await rm(join(this.options.directory, name), { force: true });
    }
    return true;
  }

  /** The oldest Glances held, at most a batch; a file that can't be read is let go. */
  private async batch(names: string[]): Promise<{ name: string; glance: Glance }[]> {
    const batch: { name: string; glance: Glance }[] = [];
    for (const name of names.slice(0, MOST_IN_A_BATCH)) {
      const path = join(this.options.directory, name);
      const glance = readJson(await readFile(path, "utf8").catch(() => ""));
      if (isGlance(glance)) batch.push({ name, glance });
      else await rm(path, { force: true });
    }
    return batch;
  }

  /** The files held, oldest first; with `partial`, half-written ones too. */
  private async names(partial = false): Promise<string[]> {
    const names = await readdir(this.options.directory).catch(() => [] as string[]);
    return names
      .filter((name) => FILE.test(name) || (partial && name.endsWith(".json.partial")))
      .sort();
  }

  private async folder(): Promise<void> {
    await mkdir(this.options.directory, { recursive: true, mode: 0o700 });
    await chmod(this.options.directory, 0o700);
  }
}

/** A Glance as this outbox wrote it; a file from an older app is checked before it is sent. */
function isGlance(value: unknown): value is Glance {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isFiniteNumber(value.taken_at) &&
    isString(value.app) &&
    isString(value.bundle_id) &&
    isString(value.title) &&
    isStringOrNull(value.url) &&
    isString(value.text)
  );
}
