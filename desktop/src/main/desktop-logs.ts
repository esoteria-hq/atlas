// Help, Send logs to Esoteria: the desktop's log files (log-file.ts), as written with credentials
// already scrubbed, sent oldest first in one gzipped upload to the user's own Atlas server, which
// keeps them beside the crash reports for Esoteria to read
// (docs/adr/2026-11-02-desktop-crash-reports-go-to-the-users-own-server.md). Nothing else goes, and
// nothing goes unless the user asks.
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";
import { gzip } from "node:zlib";
import { clientHeaders } from "../shared/client-version";
import type { Connection } from "./connection";

/** The most the server takes (`atlas.api.desktop_logs.MAX_LOGS_BYTES`). */
export const MAX_LOGS_BYTES = 10 * 1024 * 1024;

/** What the user is told of a send, one sentence each. */
export const LOGS_SAID = {
  sent: "Logs sent to Esoteria.",
  none: "There are no logs to send yet.",
  signedOut: "Atlas is signed out, so your logs weren't sent. Sign in and try again.",
  unreachable:
    "Atlas couldn't be reached, so your logs weren't sent. Try again once you're online.",
  tooBig: "Your logs are too large to send.",
  refused: "Your logs couldn't be sent. Try again later.",
} as const;

type Said = (typeof LOGS_SAID)[keyof typeof LOGS_SAID];
type Post = (url: string, init: RequestInit) => Promise<Response>;

/** `desktop.log` and its rotated files (`desktop.<n>.log`, older as n grows). */
const LOG_FILE = /^desktop(?:\.(\d+))?\.log$/;

/** Sends the log files in `dir` once; returns what the user is told of it. */
export async function sendDesktopLogs({
  dir,
  server,
  post = fetch,
  maxBytes = MAX_LOGS_BYTES,
}: {
  dir: string;
  server: Connection | null;
  post?: Post;
  maxBytes?: number;
}): Promise<Said> {
  if (!server?.token) return LOGS_SAID.signedOut;
  const files = await logFiles(dir);
  if (files.length === 0) return LOGS_SAID.none;
  const parts = await Promise.all(files.map((file) => readFile(file)));
  const body = await promisify(gzip)(Buffer.concat(parts));
  if (body.byteLength > maxBytes) return LOGS_SAID.tooBig;
  let response: Response;
  try {
    response = await post(`${server.serverUrl}/client/logs`, {
      method: "POST",
      headers: { ...clientHeaders(server.token), "Content-Type": "application/gzip" },
      body: new Uint8Array(body),
      signal: AbortSignal.timeout(60_000),
    });
  } catch {
    return LOGS_SAID.unreachable;
  }
  if (response.ok) return LOGS_SAID.sent;
  if (response.status === 401 || response.status === 403) return LOGS_SAID.signedOut;
  return response.status === 413 ? LOGS_SAID.tooBig : LOGS_SAID.refused;
}

/** Sends the log files in `dir` once and tells the user how it went, logging it too: in the main
 * window (`toWindow`, false when it can't show it), else in a box of its own (`box`), so a press
 * is never left unanswered. A failure Atlas didn't foresee (a file it can't read) is logged and
 * said as refused. */
export async function sendLogsAndSay({
  dir,
  server,
  toWindow,
  box,
}: {
  dir: string;
  server: Connection | null;
  toWindow: (said: Said) => boolean;
  box: (said: Said) => void;
}): Promise<void> {
  const said = await sendDesktopLogs({ dir, server }).catch((error: unknown) => {
    console.warn("[main] desktop logs not sent:", error);
    return LOGS_SAID.refused;
  });
  console.info(`[main] Send logs to Esoteria: ${said}`);
  if (!toWindow(said)) box(said);
}

/** The log files in `dir`, oldest first. */
async function logFiles(dir: string): Promise<string[]> {
  const names = await readdir(dir).catch(() => []);
  return names
    .flatMap((name) => {
      const match = LOG_FILE.exec(name);
      return match ? [{ name, age: Number(match[1] ?? 0) }] : [];
    })
    .sort((a, b) => b.age - a.age)
    .map(({ name }) => join(dir, name));
}
