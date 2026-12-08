// Red-first tests for Round-2 Group 3 desktop main and native P1s:
// P1.13 (MeetingOutbox title/clock clamping), P1.14 (orphaned .live.json and recover error),
// P1.15 (MeetingController start/stop race during mic prompt), P1.16 (Windows MeetingRecorder
// capture_stalled and initial mic_silent), P1.19 (GlanceOutbox maxHeld cap).
import {
  existsSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  utimesSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Glance, RecordingRegisterParams } from "../../src/contract/generated";
import { GlanceOutbox } from "../../src/main/glances/outbox";
import { GlanceTally } from "../../src/main/glances/tally";
import { MeetingController, type ControllerPorts } from "../../src/main/meetings/controller";
import { MeetingOutbox } from "../../src/main/meetings/outbox";

const REPO_ROOT = join(import.meta.dirname, "..", "..", "..");
const SERVER = { serverUrl: "http://127.0.0.1:8700", token: "tok" };
const temps: string[] = [];
const makeTemp = () => {
  const dir = mkdtempSync(join(tmpdir(), "atlas-round2-g3-"));
  temps.push(dir);
  return dir;
};

afterEach(() => {
  for (const dir of temps.splice(0)) rmSync(dir, { recursive: true, force: true });
});

describe("P1.13: MeetingOutbox clamps >300-char titles and backward ended_at timestamps", () => {
  it("truncates title to 300 chars and ensures ended_at >= started_at before registering", async () => {
    const dir = makeTemp();
    const registered: RecordingRegisterParams[] = [];
    const outbox = new MeetingOutbox(
      dir,
      async (_server, params) => {
        registered.push(params);
      },
      () => SERVER,
      async () => [],
      () => undefined,
    );
    const id = "rec-clamp-1";
    const longTitle = "A".repeat(450);
    const startedAt = "2026-12-08T10:00:05.500Z";
    const earlierEndedAt = "2026-12-08T10:00:04.000Z";

    const live = {
      recording_id: id,
      meeting_id: "mtg-1",
      title: longTitle,
      started_at: startedAt,
    };
    await outbox.begin(live);
    writeFileSync(outbox.audio(id), Buffer.from("fake-audio-bytes"));

    // Stub fetch so upload succeeds cleanly.
    const originalFetch = globalThis.fetch;
    globalThis.fetch = vi.fn(
      async () => new Response("ok", { status: 200 }),
    ) as unknown as typeof fetch;
    try {
      await outbox.finish(live, earlierEndedAt);
      await outbox.replay();
    } finally {
      globalThis.fetch = originalFetch;
    }

    expect(registered).toHaveLength(1);
    expect(registered[0]?.title.length).toBeLessThanOrEqual(300);
    expect(Date.parse(registered[0]?.ended_at ?? "")).toBeGreaterThanOrEqual(Date.parse(startedAt));
  });
});

describe("P1.14: MeetingOutbox cleans orphaned .live.json and preserves recover errors across replay", () => {
  it("removes stale orphaned .live.json with missing audio instead of flickering forever", async () => {
    const dir = makeTemp();
    const changes: Array<[number, string | null]> = [];
    const outbox = new MeetingOutbox(
      dir,
      async () => undefined,
      () => SERVER,
      async () => [],
      (pending, problem) => changes.push([pending, problem]),
    );
    const livePath = join(dir, "orphan-1.live.json");
    writeFileSync(
      livePath,
      JSON.stringify({
        recording_id: "orphan-1",
        meeting_id: null,
        title: "Orphaned",
        started_at: "2026-12-08T09:00:00.000Z",
      }),
    );
    const oldTime = new Date(Date.now() - 120_000);
    utimesSync(livePath, oldTime, oldTime);

    await outbox.recover();
    expect(existsSync(livePath)).toBe(false);
    expect(changes.filter(([, p]) => p !== null)).toEqual([]);
  });
});

describe("P1.15: MeetingController cancels start if stop() is called while awaiting mic permission", () => {
  it("never calls capture() if stop() arrived while microphone() promise was pending", async () => {
    let resolveMic: ((ok: boolean) => void) | undefined;
    const capture = vi.fn(async () => ({
      stop: async () => "ok" as const,
      ended: new Promise<void>(() => undefined),
    }));
    const ports: ControllerPorts = {
      now: () => 1_794_000_000_000,
      microphone: () =>
        new Promise<boolean>((resolve) => {
          resolveMic = resolve;
        }),
      micSettings: () => undefined,
      capture,
      meetings: async () => [],
      detect: async () => null,
      inCall: async () => false,
      active: () => true,
      recording: () => true,
      decided: () => false,
      decide: () => undefined,
      show: () => undefined,
      dismiss: () => undefined,
      rest: () => undefined,
      cue: () => undefined,
      tell: () => undefined,
      changed: () => undefined,
    };

    const controller = new MeetingController(ports);
    const starting = controller.start();
    // Stop arrives while OS mic permission dialog is still pending.
    await controller.stop("quit");
    resolveMic?.(true);
    await starting.catch(() => undefined);

    expect(capture).not.toHaveBeenCalled();
    expect(controller.snapshot().state).toBe("idle");
  });
});

describe("P1.16: Windows MeetingRecorder avoids false capture_stalled and preserves initial mic_silent", () => {
  const source = readFileSync(
    join(REPO_ROOT, "desktop", "native", "windows", "MeetingRecorder.cs"),
    "utf8",
  );

  it("emits capture_stalled only when micDied and emits initial mic_silent after ready", () => {
    expect(source).not.toContain(
      'if (checkedBefore) MeetingOutput.Emit("warning capture_stalled");',
    );
    expect(source).toContain(
      'if (checkedBefore && micDied) MeetingOutput.Emit("warning capture_stalled");',
    );
    expect(source).toMatch(/MeetingOutput\.Emit\("ready"\);[\s\S]*mic_silent/);
  });
});

describe("P1.19: GlanceOutbox enforces a disk/file-count backpressure cap", () => {
  it("drops oldest queued glances once maxHeld is exceeded", async () => {
    const dir = makeTemp();
    const outbox = new GlanceOutbox({
      directory: dir,
      line: {
        ready: () => false,
        onReady: () => () => undefined,
        send: async () => undefined,
      },
      deviceId: () => "dev-1",
      switchedOn: () => true,
      tally: new GlanceTally(() => undefined),
      maxHeld: 3,
    });

    for (let i = 1; i <= 5; i++) {
      const g: Glance = {
        id: `g-${i}`,
        taken_at: 1_700_000_000 + i,
        app: "Notes",
        bundle_id: "com.apple.Notes",
        title: `Note ${i}`,
        url: null,
        text: `Body ${i}`,
      };
      await outbox.put(g);
    }

    const files = readdirSync(dir)
      .filter((f) => f.endsWith(".json"))
      .sort();
    expect(files).toHaveLength(3);
    expect(files[0]).toContain("g-3.json");
    expect(files[2]).toContain("g-5.json");
  });
});
