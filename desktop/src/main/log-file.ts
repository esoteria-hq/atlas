// The desktop's own log on this computer: a line per console call in main and each warning and
// error a window logs, in $ATLAS_HOME/logs/desktop.log, rotated by size (old Atlas's lesson: a
// hand-launched app that logged nothing left an evening to rebuild from the system's log). It
// stays on this computer until the user sends it (desktop-logs.ts), and is emptied at sign-out, so
// it is only ever the signed-in user's; credentials are scrubbed before it is written or an error
// beat leaves.
import { appendFileSync, existsSync, mkdirSync, renameSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { inspect } from "node:util";
import type { WebContents } from "electron";
import { atlasHome } from "./atlas-home";
import { readConnection } from "./connection";
import { scrubLog } from "./log-redaction";

/** Hears an error line and the window's page that logged it; null for main's own. */
export type ErrorListener = (text: string, from: WebContents | null) => void;

export interface LogFileOptions {
  /** A file is rotated before a line would take it past this. */
  maxBytes: number;
  /** How many rotated files are kept beside the current one. */
  keep: number;
  now: () => Date;
  secrets: () => readonly string[];
}

const DEFAULTS: LogFileOptions = {
  maxBytes: 5_000_000,
  keep: 3,
  now: () => new Date(),
  secrets: () => [],
};

export class LogFile {
  private readonly options: LogFileOptions;
  /** Told each error line, as it is written, and the window's page that logged it. */
  private readonly errorListeners = new Set<ErrorListener>();

  constructor(
    private readonly dir: string,
    options: Partial<LogFileOptions> = {},
  ) {
    this.options = { ...DEFAULTS, ...options };
    mkdirSync(dir, { recursive: true, mode: 0o700 });
  }

  /** Each error line from now on, with the page that logged it (null for main's own); returns
   * the unsubscribe. */
  onError(listener: ErrorListener): () => void {
    this.errorListeners.add(listener);
    return () => this.errorListeners.delete(listener);
  }

  /** One scrubbed line, returned for console output too; `from`, the window's page that logged
   * it. A failed file write loses only the line. */
  write(level: string, text: string, from: WebContents | null = null): string {
    text = scrubLog(text, this.options.secrets());
    if (level === "error") for (const listener of this.errorListeners) listener(text, from);
    const line = `${this.options.now().toISOString()} ${level} ${text.replaceAll("\n", "\\n")}\n`;
    try {
      this.rotateFor(Buffer.byteLength(line));
      appendFileSync(this.file(0), line, { mode: 0o600 });
    } catch {
      // Nothing to tell: this is where it would have been told.
    }
    return text;
  }

  /** Deletes the log and its rotated files; the next line starts a new one. Safe while writing:
   * each line opens the file, appends and closes it, so no handle is held between lines. */
  clear(): void {
    for (let age = 0; age <= this.options.keep; age++) rmSync(this.file(age), { force: true });
  }

  private rotateFor(bytes: number): void {
    const current = this.file(0);
    if (!existsSync(current) || statSync(current).size + bytes <= this.options.maxBytes) return;
    rmSync(this.file(this.options.keep), { force: true });
    for (let older = this.options.keep - 1; older >= 0; older--) {
      if (existsSync(this.file(older))) renameSync(this.file(older), this.file(older + 1));
    }
  }

  private file(age: number): string {
    return join(this.dir, age === 0 ? "desktop.log" : `desktop.${age}.log`);
  }
}

let started: LogFile | undefined;

/** Each error the desktop's log writes from now on, once it has started, with the page that
 * logged it; returns the unsubscribe. */
export function onLoggedError(listener: ErrorListener): () => void {
  return started?.onError(listener) ?? (() => undefined);
}

/** Empties the desktop's log, once it has started: at sign-out, since the log is the signed-in
 * user's, and Send logs to Esoteria must never carry it to the next user's server. */
export function clearLogFile(): void {
  started?.clear();
}

/** The log in this computer's Atlas home, with main's console written to it as well. */
export function startLogFile(): LogFile {
  const log = new LogFile(join(atlasHome(), "logs"), {
    secrets: () => {
      const token = readConnection()?.token;
      return token ? [token] : [];
    },
  });
  started = log;
  for (const level of ["log", "info", "warn", "error"] as const) {
    const original = console[level].bind(console);
    console[level] = (...said: unknown[]) => {
      const scrubbed = log.write(
        level,
        said.map((each) => (typeof each === "string" ? each : inspect(each))).join(" "),
      );
      original(scrubbed);
    };
  }
  return log;
}

/** A window's warnings and errors, to the log too. */
export function logWindow(log: LogFile, contents: WebContents): void {
  contents.on("console-message", (event) => {
    if (event.level === "warning" || event.level === "error") {
      log.write(
        event.level,
        `[window] ${event.message} (${event.sourceId}:${event.lineNumber})`,
        contents,
      );
    }
  });
}
