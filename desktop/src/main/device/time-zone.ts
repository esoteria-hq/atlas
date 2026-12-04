// The zone this computer's clock is in, read fresh each time and watched while Atlas runs: an app's
// own Intl keeps the zone it launched in, so a Mac that sleeps in Kolkata and wakes in London would
// go on saying Kolkata until relaunched. A Mac reads where /etc/localtime points, which macOS moves
// with the clock; anywhere else, or when that can't be read, a new process's Intl says
// (docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md).
import { execFile } from "node:child_process";
import { readlinkSync } from "node:fs";

export interface ZoneReading {
  platform: NodeJS.Platform;
  /** Where /etc/localtime points; throws when it can't be read. */
  localtime(): string;
  /** The zone a new process's Intl reports; null when it can't say. */
  freshIntl(): Promise<string | null>;
}

/** How often the zone is read while Atlas runs, besides each time the computer wakes. */
const EVERY_MS = 5 * 60_000;
const ASK_INTL = "process.stdout.write(Intl.DateTimeFormat().resolvedOptions().timeZone)";

const ON_THIS_COMPUTER: ZoneReading = {
  platform: process.platform,
  localtime: () => readlinkSync("/etc/localtime"),
  freshIntl: () =>
    new Promise((resolve) => {
      execFile(
        process.execPath,
        ["-e", ASK_INTL],
        { env: { ...process.env, ELECTRON_RUN_AS_NODE: "1" }, timeout: 5_000, windowsHide: true },
        (error, stdout) => resolve(!error && stdout.trim() ? stdout.trim() : null),
      );
    }),
};

/** The IANA name of the zone this computer's clock is in now; null when nothing can say. */
export async function readTimeZone(
  reading: ZoneReading = ON_THIS_COMPUTER,
): Promise<string | null> {
  if (reading.platform === "darwin") {
    try {
      const zone = /\/zoneinfo\/(.+)$/.exec(reading.localtime())?.[1];
      if (zone) return zone;
    } catch {
      // A new process's Intl below.
    }
  }
  return reading.freshIntl();
}

export interface ZoneWatch {
  /** The zone last read; null until one is. */
  current(): string | null;
  /** Read it again now (the computer woke). */
  check(): Promise<void>;
  stop(): void;
}

/** Reads the zone now, then every five minutes and on each `check`; `moved` hears each change,
 * never the same zone twice. A read that finds none keeps the last. */
export async function watchTimeZone(
  ports: { read(): Promise<string | null>; moved(zone: string): void },
  everyMs = EVERY_MS,
): Promise<ZoneWatch> {
  let zone = await ports.read();
  const check = async () => {
    const now = await ports.read();
    if (!now || now === zone) return;
    zone = now;
    ports.moved(now);
  };
  const timer = setInterval(() => void check(), everyMs);
  return { current: () => zone, check, stop: () => clearInterval(timer) };
}
