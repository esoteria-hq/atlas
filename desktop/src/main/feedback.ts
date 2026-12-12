// Send Feedback: posts the user's note to POST /client/feedback, attaching device diagnostics and
// gzipped desktop logs only when the user explicitly opts in.
import { app, screen } from "electron";
import { cpus, totalmem } from "node:os";
import { join } from "node:path";
import type { FeedbackSubmitResult } from "../preload/bridge";
import { feedbackEdge } from "../preload/edges/feedback";
import { clientHeaders } from "../shared/client-version";
import { isRecord } from "../shared/narrow";
import { answer } from "./answer";
import { atlasHome } from "./atlas-home";
import { type Connection, readConnection } from "./connection";
import { gzippedLogs, MAX_LOGS_BYTES } from "./debug-report";
import { mainFetch } from "./network";

const MAX_WORDS = 2000;

export const FEEDBACK_SAID = {
  empty: "Write a few words first.",
  tooLong: "Notes can be up to 2,000 characters.",
  signedOut: "Atlas is signed out, so your feedback wasn't sent. Sign in and try again.",
  unreachable:
    "Atlas couldn't be reached, so your feedback wasn't sent. Try again once Atlas is running.",
  tooBig: "Your logs are too large to attach to feedback.",
  refused: "Couldn't send your note. Your words are still here.",
} as const;

export interface DeviceDiagnostics {
  platform: string;
  arch: string;
  app_version: string;
  electron_version: string | null;
  chrome_version: string | null;
  cpu_model: string | null;
  cpu_cores: number;
  memory_gb: number;
  display_count: number;
  display_scales: number[];
}

export interface FeedbackPorts {
  server: () => Connection | null;
  readLogs: () => Promise<Uint8Array>;
  collectDiagnostics: () => DeviceDiagnostics;
  fetch: (url: string, init?: RequestInit) => Promise<Response>;
}

/** Collects non-identifying machine and runtime facts for opt-in feedback diagnostics. */
export function collectDeviceDiagnostics(): DeviceDiagnostics {
  const cpuList = cpus();
  const cpuModel = cpuList[0]?.model.trim() || null;
  let displayCount: number;
  let displayScales: number[];
  try {
    const displays = screen.getAllDisplays();
    displayCount = displays.length;
    displayScales = displays.map((display) => display.scaleFactor);
  } catch {
    displayCount = 0;
    displayScales = [];
  }
  return {
    platform: process.platform,
    arch: process.arch,
    app_version: app.getVersion(),
    electron_version: process.versions.electron ?? null,
    chrome_version: process.versions.chrome ?? null,
    cpu_model: cpuModel,
    cpu_cores: cpuList.length,
    memory_gb: Math.round((totalmem() / 1024 ** 3) * 10) / 10,
    display_count: displayCount,
    display_scales: displayScales,
  };
}

/** Validates input at the edge and submits feedback to the engine, reading logs and machine facts
 * only when `includeDiagnostics` is true. */
export async function submitFeedback(
  input: unknown,
  ports: FeedbackPorts,
): Promise<FeedbackSubmitResult> {
  if (!isRecord(input) || typeof input["words"] !== "string") {
    return { ok: false, error: FEEDBACK_SAID.empty };
  }
  const words = input["words"].trim();
  if (!words) return { ok: false, error: FEEDBACK_SAID.empty };
  if (words.length > MAX_WORDS) return { ok: false, error: FEEDBACK_SAID.tooLong };
  const includeDiagnostics = input["includeDiagnostics"] === true;

  const server = ports.server();
  if (!server?.token) return { ok: false, error: FEEDBACK_SAID.signedOut };

  const body: Record<string, unknown> = {
    words,
    include_diagnostics: includeDiagnostics,
  };
  if (includeDiagnostics) {
    body["diagnostics"] = ports.collectDiagnostics();
    let logs: Uint8Array;
    try {
      logs = await ports.readLogs();
    } catch (error) {
      console.warn("[main] feedback desktop logs could not be read:", error);
      logs = new Uint8Array();
    }
    if (logs.byteLength > MAX_LOGS_BYTES) {
      return { ok: false, error: FEEDBACK_SAID.tooBig };
    }
    if (logs.byteLength > 0) {
      body["desktop_log_gzip_b64"] = Buffer.from(logs).toString("base64");
    }
  }

  const serialized = JSON.stringify(body);
  if (Buffer.byteLength(serialized, "utf8") > MAX_LOGS_BYTES) {
    return { ok: false, error: FEEDBACK_SAID.tooBig };
  }

  let response: Response;
  try {
    response = await ports.fetch(`${server.serverUrl}/client/feedback`, {
      method: "POST",
      headers: { ...clientHeaders(server.token), "Content-Type": "application/json" },
      body: serialized,
      signal: AbortSignal.timeout(30_000),
    });
  } catch {
    return { ok: false, error: FEEDBACK_SAID.unreachable };
  }
  if (!response.ok) {
    console.warn(`[main] feedback refused: ${response.status}`);
    if (response.status === 401 || response.status === 403) {
      return { ok: false, error: FEEDBACK_SAID.signedOut };
    }
    if (response.status === 413) {
      return { ok: false, error: FEEDBACK_SAID.tooBig };
    }
    return { ok: false, error: FEEDBACK_SAID.refused };
  }
  let diagnosticsIncluded = includeDiagnostics;
  try {
    const parsed: unknown = await response.json();
    if (isRecord(parsed) && typeof parsed["diagnostics_included"] === "boolean") {
      diagnosticsIncluded = parsed["diagnostics_included"];
    }
  } catch {
    diagnosticsIncluded = includeDiagnostics;
  }
  return { ok: true, diagnosticsIncluded };
}

export function answerFeedback(): void {
  answer(feedbackEdge, {
    send: (_event, input) =>
      submitFeedback(input, {
        server: readConnection,
        readLogs: () => gzippedLogs(join(atlasHome(), "logs")),
        collectDiagnostics: collectDeviceDiagnostics,
        fetch: mainFetch,
      }),
  });
}
