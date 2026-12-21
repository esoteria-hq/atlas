// The desktop's crash reports, sent to the user's own Atlas server and deleted here once it has
// them
// (docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md).
import { readdir, readFile, rm, stat, unlink } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";
import { gzip as gzipCallback } from "node:zlib";
import { clientHeaders } from "../shared/client-version";
import type { Connection } from "./connection";

const gzip = promisify(gzipCallback);

/** The most the server takes (`atlas.api.desktop_crashes.MAX_CRASH_BYTES`). */
export const MAX_CRASH_BYTES = 10 * 1024 * 1024;
// Crashpad's finished reports: a Mac's in `pending` (`completed`: an older setup's), Windows's in
// `reports`.
const FINISHED = ["pending", "completed", "reports"];
/** How long after a process dies its report is looked for: Crashpad finishes it first. */
const AFTER_A_CRASH_MS = 10_000;

type Post = (url: string, init: RequestInit) => Promise<Response>;

/** Sends every finished report in `dir`, one at a time, and deletes each the server kept; one too
 * big for the server is deleted unsent. Signed out, out of reach or refused, it stops, and every
 * report left waits for the next time. */
export async function sendCrashReports({
  dir,
  server,
  post = fetch,
}: {
  dir: string;
  server: Connection | null;
  post?: Post;
}): Promise<void> {
  if (!server?.token) return;
  for (const report of await finishedReports(dir)) {
    const { size } = await stat(report);
    if (size > MAX_CRASH_BYTES) {
      await unlink(report);
      continue;
    }
    let response: Response;
    try {
      const compressed = await gzip(await readFile(report));
      response = await post(`${server.serverUrl}/client/crashes`, {
        method: "POST",
        headers: {
          ...clientHeaders(server.token),
          "Content-Type": "application/octet-stream",
          "Content-Encoding": "gzip",
        },
        body: compressed,
        signal: AbortSignal.timeout(30_000),
      });
    } catch {
      return;
    }
    if (!response.ok) return;
    await unlink(report);
  }
}

/** Deletes every finished report in `dir` unsent: at sign-out, so one kept while signed out or out
 * of reach never goes to the next user's server. One still being written can't be told apart. */
export async function forgetCrashReports(dir: string): Promise<void> {
  await Promise.all((await finishedReports(dir)).map((report) => rm(report, { force: true })));
}

async function finishedReports(dir: string): Promise<string[]> {
  const found = await Promise.all(
    FINISHED.map(async (folder) => {
      const names = await readdir(join(dir, folder)).catch(() => []);
      return names.filter((name) => name.endsWith(".dmp")).map((name) => join(dir, folder, name));
    }),
  );
  return found.flat();
}

/** Sends the reports in `dir` now, and again a little after any of Atlas's processes dies (`onGone`
 * hears each), one sending at a time; a failure is logged and tried again the next time. Returns
 * the stop. */
export function startCrashReports({
  dir,
  server,
  onGone,
}: {
  dir: string;
  server: () => Connection | null;
  onGone: (listener: () => void) => () => void;
}): () => void {
  let sending: Promise<void> | null = null;
  const send = () => {
    sending ??= sendCrashReports({ dir, server: server() })
      .catch((error: unknown) => console.warn("[main] crash reports not sent:", error))
      .finally(() => {
        sending = null;
      });
  };
  const timers = new Set<ReturnType<typeof setTimeout>>();
  const off = onGone(() => {
    const timer = setTimeout(() => {
      timers.delete(timer);
      send();
    }, AFTER_A_CRASH_MS);
    timers.add(timer);
  });
  send();
  return () => {
    off();
    for (const timer of timers) clearTimeout(timer);
  };
}

interface ProcessDeathSource {
  on(event: "child-process-gone", listener: (e: unknown, d: { reason: string }) => void): unknown;
  on(
    event: "render-process-gone",
    listener: (e: unknown, p: unknown, d: { reason: string }) => void,
  ): unknown;
  off(event: "child-process-gone", listener: (e: unknown, d: { reason: string }) => void): unknown;
  off(
    event: "render-process-gone",
    listener: (e: unknown, p: unknown, d: { reason: string }) => void,
  ): unknown;
}

/** Subscribes `listener` to unexpected Electron child or renderer process exits. */
export function whenAProcessDies(source: ProcessDeathSource): (listener: () => void) => () => void {
  return (listener) => {
    const on = (reason: string) => {
      if (reason !== "clean-exit") listener();
    };
    const child = (_e: unknown, d: { reason: string }) => on(d.reason);
    const page = (_e: unknown, _p: unknown, d: { reason: string }) => on(d.reason);
    source.on("child-process-gone", child);
    source.on("render-process-gone", page);
    return () => {
      source.off("child-process-gone", child);
      source.off("render-process-gone", page);
    };
  };
}
