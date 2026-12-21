// Inline dictation startup parallelism and bounded wait guarantees.
import { afterEach, describe, expect, it, vi } from "vitest";
import { FINAL_TEXT_WITHIN_MS } from "../../src/contract/generated";
import type { EngineClient } from "../../src/shared/engine-client";
import { startInlineDictate } from "../../src/renderer/lib/inline-dictate";

function fakeEngine(): EngineClient {
  return {
    dictateSocket: async () => ({
      url: "ws://127.0.0.1:8700/voice/dictate",
      protocols: ["atlas-token"],
    }),
  } as unknown as EngineClient;
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("startInlineDictate latency and reliability", () => {
  it("opens the microphone in parallel with the WebSocket handshake and queues early audio", async () => {
    const events: string[] = [];
    let openSocketNow: () => void = () => {};
    const sent: (string | ArrayBuffer)[] = [];
    const worklet: { onmessage: ((event: { data: unknown }) => void) | null } = { onmessage: null };

    class SlowOpenSocket {
      static readonly OPEN = 1;
      readyState = 0;
      binaryType = "arraybuffer";
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onmessage: ((event: { data: string }) => void) | null = null;
      onclose: (() => void) | null = null;

      constructor() {
        events.push("ws:start");
        openSocketNow = () => {
          this.readyState = 1;
          events.push("ws:open");
          this.onopen?.();
        };
      }

      send(data: string | ArrayBuffer) {
        sent.push(data);
      }

      close() {
        this.readyState = 3;
        this.onclose?.();
      }
    }

    vi.stubGlobal("window", { atlas: {} });
    vi.stubGlobal("WebSocket", SlowOpenSocket);
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => {
          events.push("mic:open");
          return { getTracks: () => [{ stop: vi.fn() }] };
        }),
      },
    });
    vi.stubGlobal(
      "AudioContext",
      class {
        state = "running";
        resume = vi.fn(async () => {});
        audioWorklet = { addModule: vi.fn(async () => {}) };
        createMediaStreamSource = vi.fn(() => ({ connect: vi.fn() }));
        close = vi.fn(async () => {});
      },
    );
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        port = {
          set onmessage(fn: ((event: { data: unknown }) => void) | null) {
            worklet.onmessage = fn;
          },
          get onmessage() {
            return worklet.onmessage;
          },
          postMessage: vi.fn((msg: { kind?: string }) => {
            if (msg.kind === "drain")
              queueMicrotask(() =>
                worklet.onmessage?.({ data: { kind: "drained", takeId: "inline" } }),
              );
          }),
        };
      },
    );

    const starting = startInlineDictate(fakeEngine());
    // Let microtasks run so both ws and mic kick off before ws opens.
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(events).toEqual(["ws:start", "mic:open"]);

    // Early audio captured before the socket finishes connecting must be flushed after start.
    worklet.onmessage?.({ data: { kind: "audio", takeId: "inline", pcm: new Float32Array(800) } });
    openSocketNow();
    const take = await starting;

    expect(typeof sent[0]).toBe("string");
    expect(JSON.parse(sent[0] as string)).toMatchObject({ type: "start" });
    expect(sent[1]).toBeInstanceOf(ArrayBuffer);
    take.cancel();
  });

  it("times out stop() when the engine never sends transcript.final", async () => {
    vi.useFakeTimers();
    let workletOnMessage: ((event: { data: unknown }) => void) | null = null;

    class SilentFinalSocket {
      static readonly OPEN = 1;
      readyState = 1;
      binaryType = "arraybuffer";
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onmessage: ((event: { data: string }) => void) | null = null;
      onclose: (() => void) | null = null;

      constructor() {
        queueMicrotask(() => this.onopen?.());
      }

      send() {}
      close() {
        this.readyState = 3;
        this.onclose?.();
      }
    }

    vi.stubGlobal("window", { atlas: {} });
    vi.stubGlobal("WebSocket", SilentFinalSocket);
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] })),
      },
    });
    vi.stubGlobal(
      "AudioContext",
      class {
        state = "running";
        resume = vi.fn(async () => {});
        audioWorklet = { addModule: vi.fn(async () => {}) };
        createMediaStreamSource = vi.fn(() => ({ connect: vi.fn() }));
        close = vi.fn(async () => {});
      },
    );
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        port = {
          set onmessage(fn: ((event: { data: unknown }) => void) | null) {
            workletOnMessage = fn;
          },
          get onmessage() {
            return workletOnMessage;
          },
          postMessage: vi.fn((msg: { kind?: string }) => {
            if (msg.kind === "drain")
              queueMicrotask(() =>
                workletOnMessage?.({ data: { kind: "drained", takeId: "inline" } }),
              );
          }),
        };
      },
    );

    const take = await startInlineDictate(fakeEngine());
    const stopping = take.stop();
    const settled = stopping.then(
      () => "resolved",
      (err: Error) => err.message,
    );

    await vi.advanceTimersByTimeAsync(FINAL_TEXT_WITHIN_MS + 200);
    expect(await settled).toBe("Atlas can't hear right now.");
  });

  it("retains and disconnects the media stream source node and forwards status updates", async () => {
    const sourceDisconnect = vi.fn();
    const workletDisconnect = vi.fn();
    const statuses: string[] = [];
    let deliver: (data: string) => void = () => {};

    class StatusSocket {
      static readonly OPEN = 1;
      readyState = 1;
      binaryType = "arraybuffer";
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onmessage: ((event: { data: string }) => void) | null = null;
      onclose: (() => void) | null = null;

      constructor() {
        deliver = (data: string) => {
          this.onmessage?.({ data });
        };
        queueMicrotask(() => this.onopen?.());
      }

      send() {}
      close() {
        this.readyState = 3;
        this.onclose?.();
      }
    }

    vi.stubGlobal("window", { atlas: {} });
    vi.stubGlobal("WebSocket", StatusSocket);
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] })),
      },
    });
    vi.stubGlobal(
      "AudioContext",
      class {
        state = "running";
        resume = vi.fn(async () => {});
        audioWorklet = { addModule: vi.fn(async () => {}) };
        createMediaStreamSource = vi.fn(() => ({
          connect: vi.fn(),
          disconnect: sourceDisconnect,
        }));
        close = vi.fn(async () => {});
      },
    );
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        disconnect = workletDisconnect;
        port = {
          onmessage: null,
          postMessage: vi.fn(),
        };
      },
    );

    const take = await startInlineDictate(fakeEngine(), {
      onStatus: (status) => statuses.push(status),
    });
    deliver(JSON.stringify({ type: "status", status: "warming" }));
    deliver(JSON.stringify({ type: "status", status: "listening" }));
    expect(statuses).toEqual(["warming", "listening"]);

    take.cancel();
    expect(sourceDisconnect).toHaveBeenCalledTimes(1);
    expect(workletDisconnect).toHaveBeenCalledTimes(1);
  });
});
