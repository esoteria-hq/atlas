// Help, Save a debug report… (the tray's item off a Mac): the user chooses whether the chat open in
// the main window goes in and where the file goes, the engine makes the report from the desktop's
// log and its own (`POST /client/debug-report`, atlas/api/debug_reports.py), and the user saves it
// to attach to a GitHub issue
// (docs/adr/2026-12-03-a-debug-report-is-a-file-the-user-attaches-to-an-issue.md). Nothing is sent
// anywhere else, and nothing is made unless the user asks.
import { dialog } from "electron";
import { readdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";
import { gzip } from "node:zlib";
import { clientHeaders } from "../shared/client-version";
import { isRecord } from "../shared/narrow";
import type { Connection } from "./connection";

export const ISSUE_URL = "https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml";

/** The most the engine takes of the desktop's log (`atlas.api.debug_reports.MAX_LOGS_BYTES`). */
export const MAX_LOGS_BYTES = 10 * 1024 * 1024;

/** Why there is no report, one sentence each. */
export const REPORT_SAID = {
  signedOut: "Atlas is signed out, so the debug report wasn't made. Sign in and try again.",
  unreachable:
    "Atlas couldn't be reached, so the debug report wasn't made. Try again once Atlas is running.",
  chatGone:
    "That chat is no longer in Atlas, so the debug report wasn't made. Try again with logs only.",
  tooBig: "Your logs are too large for a debug report.",
  refused: "Atlas couldn't make the debug report. Try again later.",
  notSaved: "The debug report couldn't be saved there. Try another folder.",
} as const;
export type ReportFailure = (typeof REPORT_SAID)[keyof typeof REPORT_SAID];

export type ChatChoice = "include" | "logs";
export type AfterSaving = "show" | "issue" | "done";

/** What the flow asks and tells the user: native dialogs, or a verify run's answers. */
export interface ReportDialogs {
  /** Asked only while the main window has a chat open; null is Cancel. */
  includeChat(): Promise<ChatChoice | null>;
  /** Where to save the report, suggesting `suggested`; null is Cancel. */
  saveTo(suggested: string): Promise<string | null>;
  /** Says the report at `path` is saved and what it holds (`said`); what the user does next. */
  saved(path: string, said: string): Promise<AfterSaving>;
  /** Says in one sentence why there is no report. */
  failed(said: ReportFailure): Promise<void>;
}

export type ReportOutcome =
  | { kind: "cancelled" }
  | { kind: "saved"; path: string; withChat: boolean }
  | { kind: "failed"; said: ReportFailure };

type Post = (url: string, init: RequestInit) => Promise<Response>;

export interface ReportPorts {
  dialogs: ReportDialogs;
  server: Connection | null;
  /** The folder holding the desktop's log files (`log-file.ts`). */
  logsDir: string;
  /** The session of the chat open in the main window, or null. */
  chat: string | null;
  downloads: string;
  now: Date;
  post?: Post;
  showInFolder(path: string): void;
  openExternal(url: string): void;
}

/** Makes and saves one debug report as the user answers, then does what they chose; a failure
 * Atlas didn't foresee (a log it can't read) is logged and said as refused. */
export async function saveDebugReport(ports: ReportPorts): Promise<ReportOutcome> {
  const outcome = await made(ports).catch((error: unknown): ReportOutcome => {
    console.warn("[main] debug report not made:", error);
    return { kind: "failed", said: REPORT_SAID.refused };
  });
  console.info(`[main] Save a debug report: ${outcome.kind}`);
  if (outcome.kind === "failed") await ports.dialogs.failed(outcome.said);
  if (outcome.kind !== "saved") return outcome;
  const next = await ports.dialogs.saved(outcome.path, holds(outcome.withChat));
  if (next === "show") ports.showInFolder(outcome.path);
  if (next === "issue") ports.openExternal(ISSUE_URL);
  return outcome;
}

async function made({
  dialogs,
  server,
  logsDir,
  chat,
  downloads,
  now,
  post = fetch,
}: ReportPorts): Promise<ReportOutcome> {
  const failed = (said: ReportFailure): ReportOutcome => ({ kind: "failed", said });
  if (!server?.token) return failed(REPORT_SAID.signedOut);
  const choice = chat ? await dialogs.includeChat() : "logs";
  if (choice === null) return { kind: "cancelled" };
  const path = await dialogs.saveTo(join(downloads, `atlas-debug-report-${day(now)}.zip`));
  if (path === null) return { kind: "cancelled" };
  const logs = await gzippedLogs(logsDir);
  if (logs.byteLength > MAX_LOGS_BYTES) return failed(REPORT_SAID.tooBig);
  const withChat = choice === "include" && chat !== null;
  const query = withChat ? `?session=${encodeURIComponent(chat)}` : "";
  let response: Response;
  try {
    response = await post(`${server.serverUrl}/client/debug-report${query}`, {
      method: "POST",
      headers: { ...clientHeaders(server.token), "Content-Type": "application/gzip" },
      body: logs,
      signal: AbortSignal.timeout(120_000),
    });
  } catch {
    return failed(REPORT_SAID.unreachable);
  }
  if (!response.ok) {
    console.warn(`[main] debug report refused: ${response.status}`);
    return failed(refusal(response.status));
  }
  const report = new Uint8Array(await response.arrayBuffer());
  try {
    await writeFile(path, report);
  } catch (error) {
    console.warn("[main] debug report not written:", error);
    return failed(REPORT_SAID.notSaved);
  }
  return { kind: "saved", path, withChat };
}

function refusal(status: number): ReportFailure {
  if (status === 401 || status === 403) return REPORT_SAID.signedOut;
  if (status === 404) return REPORT_SAID.chatGone;
  return status === 413 ? REPORT_SAID.tooBig : REPORT_SAID.refused;
}

function holds(withChat: boolean): string {
  const what = withChat
    ? "Atlas's logs, and this chat's messages and what Atlas read for it"
    : "Atlas's logs";
  return `It holds ${what}. GitHub issues are public, so read it first and remove anything private.`;
}

/** `now`'s day on this computer, as 2026-12-03. */
function day(now: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

/** `desktop.log` and its rotated files (`desktop.<n>.log`, older as n grows). */
const LOG_FILE = /^desktop(?:\.(\d+))?\.log$/;

/** The log files in `dir`, oldest first, in one gzip; empty when there are none. */
async function gzippedLogs(dir: string): Promise<Uint8Array> {
  const names = await readdir(dir).catch(() => []);
  const files = names
    .flatMap((name) => {
      const match = LOG_FILE.exec(name);
      return match ? [{ name, age: Number(match[1] ?? 0) }] : [];
    })
    .sort((a, b) => b.age - a.age)
    .map(({ name }) => join(dir, name));
  if (files.length === 0) return new Uint8Array();
  const parts = await Promise.all(files.map((file) => readFile(file)));
  return new Uint8Array(await promisify(gzip)(Buffer.concat(parts)));
}

/** The questions as native dialogs. */
export function nativeDialogs(platform: NodeJS.Platform = process.platform): ReportDialogs {
  return {
    includeChat: async () => {
      const { response } = await dialog.showMessageBox({
        type: "question",
        message: "Include this chat in the debug report?",
        detail:
          "It would hold this chat's messages and what Atlas read for it, such as emails and pages. Logs only leaves the chat out.",
        buttons: ["Include this chat", "Logs only", "Cancel"],
        defaultId: 0,
        cancelId: 2,
      });
      return response === 0 ? "include" : response === 1 ? "logs" : null;
    },
    saveTo: async (suggested) => {
      const { canceled, filePath } = await dialog.showSaveDialog({
        title: "Save a debug report",
        defaultPath: suggested,
        filters: [{ name: "Zip archive", extensions: ["zip"] }],
      });
      return canceled || !filePath ? null : filePath;
    },
    saved: async (_path, said) => {
      const { response } = await dialog.showMessageBox({
        message: "Debug report saved",
        detail: said,
        buttons: [
          platform === "darwin" ? "Show in Finder" : "Show in Folder",
          "Open a GitHub issue",
          "Done",
        ],
        defaultId: 2,
        cancelId: 2,
      });
      return response === 0 ? "show" : response === 1 ? "issue" : "done";
    },
    failed: async (said) => {
      await dialog.showMessageBox({ type: "warning", message: said, buttons: ["OK"] });
    },
  };
}

/** What came of a report, in words for a verify run's driver. */
export function outcomeWords(outcome: ReportOutcome): string {
  switch (outcome.kind) {
    case "cancelled":
      return "cancelled";
    case "saved":
      return `saved ${outcome.path} (${outcome.withChat ? "with the chat" : "logs only"})`;
    case "failed":
      return `failed: ${outcome.said}`;
    default: {
      const _exhaustive: never = outcome;
      return _exhaustive;
    }
  }
}

/** A verify run's answers to the questions, as its driver sends them (`$V menu`). */
export interface ScriptedAnswers {
  chat: ChatChoice | "cancel";
  /** An absolute path, or null for Cancel. */
  saveTo: string | null;
  then: AfterSaving;
}

/** The driver's answers, or null for anything else. */
export function scriptedAnswers(given: unknown): ScriptedAnswers | null {
  if (!isRecord(given)) return null;
  const chat = given["chat"] ?? "logs";
  const saveTo = given["saveTo"] ?? null;
  const then = given["then"] ?? "done";
  if (chat !== "include" && chat !== "logs" && chat !== "cancel") return null;
  if (saveTo !== null && (typeof saveTo !== "string" || !saveTo.startsWith("/"))) return null;
  if (then !== "show" && then !== "issue" && then !== "done") return null;
  return { chat, saveTo, then };
}

/** The questions answered as a verify run's driver said, each logged with what the user would
 * have read, since a run can't see a native dialog. */
export function scriptedDialogs(answers: ScriptedAnswers): ReportDialogs {
  const said = (words: string) => console.info(`[verify] debug report dialog: ${words}`);
  return {
    includeChat: async () => {
      said(`include this chat? ${answers.chat}`);
      return answers.chat === "cancel" ? null : answers.chat;
    },
    saveTo: async (suggested) => {
      said(`save to (suggested ${suggested}): ${answers.saveTo ?? "cancel"}`);
      return answers.saveTo;
    },
    saved: async (path, words) => {
      said(`saved ${path}: ${words} → ${answers.then}`);
      return answers.then;
    },
    failed: async (words) => said(words),
  };
}
