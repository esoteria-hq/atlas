// Main-process feedback submission: opt-out sends only the note; opt-in attaches diagnostics and
// gzipped desktop logs.
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { gunzipSync } from "node:zlib";
import { describe, expect, it, vi } from "vitest";
import { gzippedLogs, MAX_LOGS_BYTES } from "../../src/main/debug-report";
import {
  collectDeviceDiagnostics,
  type DeviceDiagnostics,
  FEEDBACK_SAID,
  type FeedbackPorts,
  submitFeedback,
} from "../../src/main/feedback";
import { DESKTOP_VERSION } from "../../src/shared/client-version";

vi.mock("electron", () => ({
  app: { getVersion: () => "0.1.10" },
  ipcMain: { handle: () => undefined, on: () => undefined },
  screen: { getAllDisplays: () => [{ scaleFactor: 2 }, { scaleFactor: 1 }] },
}));

const SERVER = { serverUrl: "http://127.0.0.1:8765", token: "desktop-key" };
const SAMPLE_DIAGNOSTICS: DeviceDiagnostics = {
  platform: "darwin",
  arch: "arm64",
  app_version: "0.1.10",
  electron_version: "35.0.0",
  chrome_version: "134.0.0",
  cpu_model: "Apple M4",
  cpu_cores: 10,
  memory_gb: 32,
  display_count: 2,
  display_scales: [2, 1],
};

function makePorts(overrides: Partial<FeedbackPorts> = {}) {
  const fetchMock = vi.fn<FeedbackPorts["fetch"]>(
    overrides.fetch ??
      (async () =>
        new Response(
          JSON.stringify({ kept: true, diagnostics_included: false, diagnostics_id: null }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        )),
  );
  const readLogs = vi.fn<FeedbackPorts["readLogs"]>(
    overrides.readLogs ?? (async () => new Uint8Array()),
  );
  const collectDiagnostics = vi.fn<FeedbackPorts["collectDiagnostics"]>(
    overrides.collectDiagnostics ?? (() => SAMPLE_DIAGNOSTICS),
  );
  const ports: FeedbackPorts = {
    server: overrides.server ?? (() => SERVER),
    readLogs,
    collectDiagnostics,
    fetch: fetchMock,
  };
  return { ports, fetchMock, readLogs, collectDiagnostics };
}

describe("submitFeedback", () => {
  it("reads no logs or device facts when includeDiagnostics is false", async () => {
    const { ports, fetchMock, readLogs, collectDiagnostics } = makePorts();

    const result = await submitFeedback(
      { words: "  Loved the speed  ", includeDiagnostics: false },
      ports,
    );

    expect(result).toEqual({ ok: true, diagnosticsIncluded: false });
    expect(readLogs).not.toHaveBeenCalled();
    expect(collectDiagnostics).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("http://127.0.0.1:8765/client/feedback");
    expect(init?.method).toBe("POST");
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBe("Bearer desktop-key");
    expect(headers.get("X-Atlas-Client-Version")).toBe(DESKTOP_VERSION);
    expect(JSON.parse(String(init?.body))).toEqual({
      words: "Loved the speed",
      include_diagnostics: false,
    });
  });

  it("collects diagnostics and gzipped desktop logs when includeDiagnostics is true", async () => {
    const logsDir = mkdtempSync(join(tmpdir(), "atlas-feedback-logs-"));
    writeFileSync(join(logsDir, "desktop.1.log"), "older line\n");
    writeFileSync(join(logsDir, "desktop.log"), "newest line\n");
    const fetchMock = vi.fn<FeedbackPorts["fetch"]>(
      async () =>
        new Response(
          JSON.stringify({ kept: true, diagnostics_included: true, diagnostics_id: "diag-1" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
    );
    const { ports, readLogs, collectDiagnostics } = makePorts({
      readLogs: vi.fn<FeedbackPorts["readLogs"]>(() => gzippedLogs(logsDir)),
      fetch: fetchMock,
    });

    const result = await submitFeedback(
      { words: "Window flickered", includeDiagnostics: true },
      ports,
    );

    expect(result).toEqual({ ok: true, diagnosticsIncluded: true });
    expect(readLogs).toHaveBeenCalledTimes(1);
    expect(collectDiagnostics).toHaveBeenCalledTimes(1);
    const payload = JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body)) as {
      words: string;
      include_diagnostics: boolean;
      diagnostics: DeviceDiagnostics;
      desktop_log_gzip_b64?: string;
    };
    expect(payload.words).toBe("Window flickered");
    expect(payload.include_diagnostics).toBe(true);
    expect(payload.diagnostics).toEqual(SAMPLE_DIAGNOSTICS);
    expect(payload.desktop_log_gzip_b64).toBeTruthy();
    const unzipped = gunzipSync(Buffer.from(payload.desktop_log_gzip_b64 ?? "", "base64"));
    expect(unzipped.toString("utf8")).toBe("older line\nnewest line\n");
  });

  it("handles signed-out, blank, network failure, oversized logs, and server refusals", async () => {
    const signedOut = makePorts({ server: () => null });
    expect(
      await submitFeedback({ words: "Hello", includeDiagnostics: true }, signedOut.ports),
    ).toEqual({ ok: false, error: FEEDBACK_SAID.signedOut });
    expect(signedOut.readLogs).not.toHaveBeenCalled();
    expect(signedOut.fetchMock).not.toHaveBeenCalled();

    const blank = makePorts();
    expect(await submitFeedback({ words: "   ", includeDiagnostics: false }, blank.ports)).toEqual({
      ok: false,
      error: FEEDBACK_SAID.empty,
    });
    expect(blank.fetchMock).not.toHaveBeenCalled();

    const offline = makePorts({
      fetch: vi.fn<FeedbackPorts["fetch"]>(async () => {
        throw new TypeError("fetch failed");
      }),
    });
    expect(
      await submitFeedback({ words: "Offline test", includeDiagnostics: false }, offline.ports),
    ).toEqual({ ok: false, error: FEEDBACK_SAID.unreachable });

    const oversizedLocal = makePorts({
      readLogs: vi.fn<FeedbackPorts["readLogs"]>(async () => new Uint8Array(MAX_LOGS_BYTES + 1)),
    });
    expect(
      await submitFeedback({ words: "Huge logs", includeDiagnostics: true }, oversizedLocal.ports),
    ).toEqual({ ok: false, error: FEEDBACK_SAID.tooBig });
    expect(oversizedLocal.fetchMock).not.toHaveBeenCalled();

    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    for (const [status, expected] of [
      [401, FEEDBACK_SAID.signedOut],
      [413, FEEDBACK_SAID.tooBig],
      [500, FEEDBACK_SAID.refused],
    ] as const) {
      const refused = makePorts({
        fetch: vi.fn<FeedbackPorts["fetch"]>(async () => new Response("", { status })),
      });
      expect(
        await submitFeedback({ words: "Note", includeDiagnostics: false }, refused.ports),
      ).toEqual({ ok: false, error: expected });
    }
  });

  it("collects platform, runtime versions, CPU, memory, and display scale facts", () => {
    const info = collectDeviceDiagnostics();
    expect(info.platform).toBe(process.platform);
    expect(info.arch).toBe(process.arch);
    expect(info.app_version).toBe("0.1.10");
    expect(info.cpu_cores).toBeGreaterThan(0);
    expect(info.memory_gb).toBeGreaterThan(0);
    expect(info.display_count).toBe(2);
    expect(info.display_scales).toEqual([2, 1]);
  });
});
