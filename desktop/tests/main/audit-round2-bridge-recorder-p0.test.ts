// Red-first tests for Round-2 Group C P0s:
// P0.11 (Device Bridge reconnect stale answers), P0.13 (Windows ProcessLoopbackCapture recovery),
// P0.14 (Windows MeetingRecorder WaveFormatExtensible / 24-bit / 32-bit PCM decoding).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DeviceAsk, DeviceResult } from "../../src/contract/generated";
import { type LinePorts, type LineSocket, openDeviceLine } from "../../src/main/device/line";

const REPO_ROOT = join(import.meta.dirname, "..", "..", "..");
const SERVER = { serverUrl: "https://dana.atlas.example.com", token: "dev-token" };

class FakeSocket implements LineSocket {
  sent: Record<string, unknown>[] = [];
  closed = false;
  constructor(
    private readonly events: { open(): void; message(text: string): void; closed(): void },
  ) {}
  send(text: string) {
    this.sent.push(JSON.parse(text) as Record<string, unknown>);
  }
  close() {
    this.closed = true;
  }
  opens() {
    this.events.open();
  }
  says(frame: unknown) {
    this.events.message(JSON.stringify(frame));
  }
  drops() {
    this.events.closed();
  }
}

describe("P0.11: DeviceLine never sends stale answers from a prior socket onto a reconnected socket", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("drops in-flight answer and refusal from a dropped socket after reconnect", async () => {
    const sockets: FakeSocket[] = [];
    const resolvers: Array<{
      resolve: (r: DeviceResult) => void;
      reject: (e: Error) => void;
    }> = [];

    const ports: LinePorts = {
      connection: () => SERVER,
      open: (_url, _protocols, events) => {
        const sock = new FakeSocket(events);
        sockets.push(sock);
        return sock;
      },
      hello: () => ({
        device_id: "mac-1",
        name: "Test Mac",
        platform: "macos",
        connectors: ["apple_notes"],
      }),
      answer: (_ask: DeviceAsk) =>
        new Promise<DeviceResult>((resolve, reject) => {
          resolvers.push({ resolve, reject });
        }),
      random: () => 0,
    };

    const deviceLine = openDeviceLine(ports);
    try {
      const first = sockets[0];
      expect(first).toBeDefined();
      first?.opens();
      first?.says({ type: "ready" });

      // Socket 1 receives two asks (ids "1" and "2") that stay in flight across a disconnect.
      first?.says({
        type: "ask",
        id: "1",
        method: "notes.search",
        params: { query: "A", limit: 5 },
      });
      first?.says({
        type: "ask",
        id: "2",
        method: "notes.search",
        params: { query: "B", limit: 5 },
      });
      expect(resolvers).toHaveLength(2);

      // Socket 1 drops and reconnects as Socket 2.
      first?.drops();
      await vi.advanceTimersByTimeAsync(1_000);
      const second = sockets[1];
      expect(second).toBeDefined();
      second?.opens();
      second?.says({ type: "ready" });

      // Resolve ask 1 and reject ask 2 from Socket 1 now that Socket 2 is live.
      resolvers[0]?.resolve({ notes: [], more: false });
      resolvers[1]?.reject(new Error("late failure"));
      await Promise.resolve();
      await Promise.resolve();

      // Socket 2 must NOT receive either stale frame from Socket 1.
      const staleFrames = (second?.sent ?? []).filter(
        (frame) => frame["type"] === "answer" || frame["type"] === "refusal",
      );
      expect(staleFrames).toEqual([]);

      // A new ask with id "1" on Socket 2 still answers normally on Socket 2.
      second?.says({
        type: "ask",
        id: "1",
        method: "notes.search",
        params: { query: "C", limit: 5 },
      });
      expect(resolvers).toHaveLength(3);
      resolvers[2]?.resolve({ notes: [], more: false });
      await Promise.resolve();
      await Promise.resolve();

      const freshAnswers = (second?.sent ?? []).filter((frame) => frame["type"] === "answer");
      expect(freshAnswers).toHaveLength(1);
      expect(freshAnswers[0]?.["id"]).toBe("1");
    } finally {
      deviceLine.stop();
    }
  });
});

describe("P0.13 & P0.14: Windows MeetingRecorder recovers ProcessLoopbackCapture and decodes extensible/24-32bit PCM", () => {
  const source = readFileSync(
    join(REPO_ROOT, "desktop", "native", "windows", "MeetingRecorder.cs"),
    "utf8",
  );

  it("P0.13: FollowOutput recovers when ProcessLoopbackCapture dies and falls back to WasapiLoopbackCapture", () => {
    expect(source).not.toContain("if (followsDevices) return;");
    expect(source).toContain("if (!sysDied) return;");
    expect(source).toContain("followsDevices = false;");
    expect(source).toContain("ReferenceEquals(source, sys)");
    expect(source).toMatch(/FollowOutput[\s\S]*warning capture_stalled/);
  });

  it("P0.14: Leg.Push decodes WaveFormatExtensible float and 16/24/32-bit PCM using BlockAlign", () => {
    expect(source).toContain("WaveFormatExtensible");
    expect(source).toContain("SubFormat");
    expect(source).toContain("BlockAlign");
    expect(source).toContain("8388608f");
    expect(source).toContain("2147483648f");
  });
});
