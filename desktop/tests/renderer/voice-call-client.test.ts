// Full-duplex WS /voice/call client tests: PCM24 playback, barge-in, mute, settings, and teardown.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EngineClient } from "../../src/shared/engine-client";
import {
  Pcm24Player,
  startVoiceCallConnection,
  type VoiceCallClientEvent,
} from "../../src/renderer/lib/voice-call";

function fakeEngine(): EngineClient {
  return {
    voiceCallSocket: async () => ({
      url: "ws://127.0.0.1:8700/voice/call",
      protocols: ["atlas-token"],
    }),
  } as unknown as EngineClient;
}

function makeFakePlaybackContext() {
  let currentTime = 0;
  const sources: {
    startAt: number;
    stopped: boolean;
    disconnected: boolean;
    onended: (() => void) | null;
  }[] = [];

  const ctx = {
    state: "running",
    get currentTime() {
      return currentTime;
    },
    set currentTime(val: number) {
      currentTime = val;
    },
    destination: {},
    resume: vi.fn(async () => {}),
    close: vi.fn(async () => {}),
    createBuffer: (_channels: number, length: number, sampleRate: number) => ({
      duration: length / sampleRate,
      copyToChannel: vi.fn(),
    }),
    createBufferSource: () => {
      const record = {
        startAt: 0,
        stopped: false,
        disconnected: false,
        onended: null as (() => void) | null,
      };
      sources.push(record);
      return {
        buffer: null,
        connect: vi.fn(),
        disconnect: vi.fn(() => {
          record.disconnected = true;
        }),
        start: vi.fn((when: number) => {
          record.startAt = when;
        }),
        stop: vi.fn(() => {
          record.stopped = true;
        }),
        set onended(fn: (() => void) | null) {
          record.onended = fn;
        },
        get onended() {
          return record.onended;
        },
      };
    },
  };

  return { ctx: ctx as unknown as AudioContext & { currentTime: number }, sources };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Pcm24Player", () => {
  it("schedules 24 kHz PCM16 chunks gaplessly, tracks heardMs, and cuts immediately on stop()", () => {
    const { ctx, sources } = makeFakePlaybackContext();
    const levels: number[] = [];
    const player = new Pcm24Player({
      sampleRate: 24_000,
      createContext: () => ctx,
      onOutputLevel: (level) => levels.push(level),
    });

    // Two 0.5-second chunks (12,000 samples each at 24 kHz = 24,000 bytes).
    const chunkA = new Int16Array(12_000).fill(8000).buffer;
    const chunkB = new Int16Array(12_000).fill(6000).buffer;

    player.enqueue(chunkA);
    player.enqueue(chunkB);

    expect(sources).toHaveLength(2);
    const first = sources[0];
    const second = sources[1];
    expect(first).toBeDefined();
    expect(second).toBeDefined();
    if (!first || !second) return;

    expect(second.startAt).toBeCloseTo(first.startAt + 0.5, 4);
    expect(player.isPlaying()).toBe(true);
    expect(levels.some((l) => l > 0)).toBe(true);

    // Advance playback clock 320 ms into the first chunk.
    ctx.currentTime = first.startAt + 0.32;
    expect(player.heardMs()).toBe(320);

    // Barge-in stop cancels every queued buffer immediately and resets heardMs.
    player.stop();
    expect(first.stopped).toBe(true);
    expect(second.stopped).toBe(true);
    expect(player.isPlaying()).toBe(false);
    expect(player.heardMs()).toBe(0);
    expect(levels.at(-1)).toBe(0);
  });
});

describe("startVoiceCallConnection", () => {
  it("handles handshake, mute, settings, typed note, barge-in, and clean teardown", async () => {
    const sent: (string | ArrayBuffer)[] = [];
    const worklet: { onmessage: ((event: { data: unknown }) => void) | null } = { onmessage: null };
    const trackStop = vi.fn();
    const sourceDisconnect = vi.fn();
    const captureDisconnect = vi.fn();
    const { ctx: playbackCtx, sources: playbackSources } = makeFakePlaybackContext();

    const socketBox: { onmessage: ((event: { data: unknown }) => void) | null } = {
      onmessage: null,
    };
    class FakeSocket {
      static readonly CONNECTING = 0;
      static readonly OPEN = 1;
      static readonly CLOSED = 3;
      readyState = 0;
      binaryType = "arraybuffer";
      onopen: (() => void) | null = null;
      onerror: (() => void) | null = null;
      private messageHandler: ((event: { data: unknown }) => void) | null = null;
      onclose: (() => void) | null = null;

      constructor() {
        queueMicrotask(() => {
          this.readyState = 1;
          this.onopen?.();
        });
      }

      set onmessage(fn: ((event: { data: unknown }) => void) | null) {
        this.messageHandler = fn;
        socketBox.onmessage = fn;
      }

      get onmessage() {
        return this.messageHandler;
      }

      send(data: string | ArrayBuffer) {
        sent.push(data);
      }

      close() {
        if (this.readyState === 3) return;
        this.readyState = 3;
        this.onclose?.();
      }
    }

    const micCtx = {
      state: "running",
      resume: vi.fn(async () => {}),
      audioWorklet: { addModule: vi.fn(async () => {}) },
      createMediaStreamSource: vi.fn(() => ({
        connect: vi.fn(),
        disconnect: sourceDisconnect,
      })),
      close: vi.fn(async () => {}),
    };

    const FakeAudioContext = vi.fn(function (options?: { sampleRate?: number }) {
      return options?.sampleRate === 24_000 ? playbackCtx : micCtx;
    });

    vi.stubGlobal("window", { atlas: {} });
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: trackStop }] })),
      },
    });
    vi.stubGlobal("AudioContext", FakeAudioContext);
    vi.stubGlobal(
      "AudioWorkletNode",
      class {
        disconnect = captureDisconnect;
        port = {
          set onmessage(fn: ((event: { data: unknown }) => void) | null) {
            worklet.onmessage = fn;
          },
          get onmessage() {
            return worklet.onmessage;
          },
          postMessage: vi.fn(),
        };
      },
    );

    const events: VoiceCallClientEvent[] = [];
    const connection = await startVoiceCallConnection(
      fakeEngine(),
      {
        callId: "call-1",
        sessionId: "sess-1",
        voice: "af_heart",
        speed: 1,
        language: "auto",
      },
      (event) => events.push(event),
    );

    // 1. Handshake start frame.
    expect(JSON.parse(sent[0] as string)).toEqual({
      type: "start",
      call_id: "call-1",
      session_id: "sess-1",
      voice: "af_heart",
      speed: 1,
      language: "auto",
      greet: true,
    });

    // Server ready + speaking + 24 kHz binary audio chunk.
    socketBox.onmessage?.({
      data: JSON.stringify({
        type: "ready",
        call_id: "call-1",
        session_id: "sess-1",
        agent_name: "Priya Ops",
        sample_rate_in: 16000,
        sample_rate_out: 24000,
        tts_backend: "kokoro-82m-onnx",
        voice: "af_heart",
        speed: 1,
      }),
    });
    socketBox.onmessage?.({ data: JSON.stringify({ type: "state", state: "speaking" }) });
    socketBox.onmessage?.({ data: new Int16Array(12_000).fill(5000).buffer });

    expect(events.some((e) => e.kind === "ready")).toBe(true);
    expect(events.some((e) => e.kind === "state" && e.state === "speaking")).toBe(true);
    expect(playbackSources).toHaveLength(1);
    const played = playbackSources[0];
    expect(played).toBeDefined();
    if (!played) return;

    // 2. Barge-in: brief 16 ms spike or early playback grace audio does NOT cut Atlas off,
    // while sustained speech (~240 ms) past the grace window cuts audio and emits barge_in.
    playbackCtx.currentTime = played.startAt + 0.05;
    const spike128 = new Float32Array(128).fill(0.5);
    worklet.onmessage?.({ data: { kind: "audio", takeId: "voice-call", pcm: spike128 } });
    worklet.onmessage?.({ data: { kind: "audio", takeId: "voice-call", pcm: spike128 } });
    expect(played.stopped).toBe(false);

    playbackCtx.currentTime = played.startAt + 0.25;
    worklet.onmessage?.({ data: { kind: "audio", takeId: "voice-call", pcm: spike128 } });
    worklet.onmessage?.({ data: { kind: "audio", takeId: "voice-call", pcm: spike128 } });
    expect(played.stopped).toBe(false);

    const loud = new Float32Array(800).fill(0.5);
    for (let i = 0; i < 5; i += 1) {
      worklet.onmessage?.({ data: { kind: "audio", takeId: "voice-call", pcm: loud } });
    }

    const jsonFrames = () =>
      sent.filter((item): item is string => typeof item === "string").map((s) => JSON.parse(s));
    const bargeIn = jsonFrames().find((frame) => frame.type === "barge_in");
    expect(bargeIn).toEqual({ type: "barge_in", heard_ms: 250 });
    expect(played.stopped).toBe(true);

    // 3. Mute suppresses outbound binary PCM frames.
    const binaryBeforeMute = sent.filter((item) => item instanceof ArrayBuffer).length;
    connection.setMuted(true);
    worklet.onmessage?.({ data: { kind: "audio", takeId: "voice-call", pcm: loud } });
    const binaryAfterMute = sent.filter((item) => item instanceof ArrayBuffer).length;
    expect(binaryAfterMute).toBe(binaryBeforeMute);
    expect(jsonFrames()).toContainEqual({ type: "mute", muted: true });

    // 4. Settings update and typed note forwarding.
    connection.updateSettings({ voice: "bf_emma", speed: 1.25, language: "en" });
    connection.sendText("Here is the contract link", false);
    expect(jsonFrames()).toContainEqual({
      type: "settings",
      voice: "bf_emma",
      speed: 1.25,
      language: "en",
    });
    expect(jsonFrames()).toContainEqual({
      type: "text",
      text: "Here is the contract link",
      as_spoken: false,
    });

    // 5. End resolves with server receipt and tears down mic nodes & tracks cleanly.
    const ending = connection.end();
    socketBox.onmessage?.({
      data: JSON.stringify({
        type: "ended",
        call_id: "call-1",
        duration_ms: 42_000,
        turns_count: 3,
      }),
    });
    const receipt = await ending;
    expect(receipt).toEqual({
      type: "ended",
      call_id: "call-1",
      duration_ms: 42_000,
      turns_count: 3,
    });
    expect(trackStop).toHaveBeenCalled();
    expect(sourceDisconnect).toHaveBeenCalled();
    expect(captureDisconnect).toHaveBeenCalled();
  });

  it("does not open a WebSocket or create a session when no microphone is available", async () => {
    const wsSpy = vi.fn();
    const resolveSessionId = vi.fn(async () => "sess-new");
    const { ctx: playbackCtx } = makeFakePlaybackContext();
    vi.stubGlobal("window", { atlas: {} });
    vi.stubGlobal("WebSocket", wsSpy);
    vi.stubGlobal(
      "AudioContext",
      vi.fn(function () {
        return playbackCtx;
      }),
    );
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: vi.fn(async () => {
          throw new Error("no_device");
        }),
      },
    });

    await expect(
      startVoiceCallConnection(fakeEngine(), {
        callId: "call-nomic",
        resolveSessionId,
      }),
    ).rejects.toThrow("no_microphone");
    expect(wsSpy).not.toHaveBeenCalled();
    expect(resolveSessionId).not.toHaveBeenCalled();
  });
});
