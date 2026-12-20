// Exercises the real microphone and PCM chunker against browser audio-device boundaries.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { MicEvent } from "../../src/preload/bridge";
import { harness } from "../main/take-harness";
import { Microphone } from "../../src/renderer/app/capsule/microphone";

function microphone() {
  const events: MicEvent[] = [];
  const port = { onmessage: vi.fn<(event: { data: unknown }) => void>(), postMessage: vi.fn() };
  const settings = { echoCancellation: true };
  const track = Object.assign(new EventTarget(), { stop: vi.fn(), getSettings: () => settings });
  const source = { connect: vi.fn(), disconnect: vi.fn() };
  vi.stubGlobal("window", {
    atlas: { capsule: { sendMic: (event: MicEvent) => events.push(event) } },
  });
  vi.stubGlobal("navigator", {
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [track] }) },
  });
  vi.stubGlobal(
    "AudioContext",
    class {
      audioWorklet = { addModule: async () => {} };
      createMediaStreamSource() {
        return source;
      }
    },
  );
  vi.stubGlobal(
    "AudioWorkletNode",
    class {
      port = port;
    },
  );
  return { mic: new Microphone({ onPcm: () => {} }), events, port, track, settings };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("drains queued worklet audio before flushing the final partial chunk and closing", async () => {
  const { mic, events, port, track } = microphone();
  await mic.open("press");
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.25]) } });
  mic.stop("close", "press");
  expect(track.stop).toHaveBeenCalledOnce();
  expect(events.map((e) => e.kind)).toEqual(["live"]);
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.5]) } });
  port.onmessage({ data: { kind: "drained", takeId: "press" } });
  expect(events.map((e) => e.kind)).toEqual(["live", "audio", "closed"]);
  const audio = events.find((e) => e.kind === "audio");
  expect(audio?.kind === "audio" ? [...new Int16Array(audio.pcm)] : []).toEqual([8191, 16383]);
});

it("says the mic is live with its first samples, not when its stream connects", async () => {
  const { mic, events, port } = microphone();
  await mic.open("press");
  expect(events).toEqual([]);

  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([]) } });
  expect(events).toEqual([]);
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.25]) } });
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.25]) } });

  expect(events).toEqual([{ takeId: "press", kind: "live", echoCancelling: true }]);
});

it("says whether the browser turned echo cancelling on, so a press without it notches the tone", async () => {
  const { mic, events, port, settings } = microphone();
  settings.echoCancellation = false;
  await mic.open("press");

  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.25]) } });

  expect(events).toEqual([{ takeId: "press", kind: "live", echoCancelling: false }]);
});

it("bounds a worklet that never acknowledges closing", async () => {
  const { mic, events, port } = microphone();
  await mic.open("press");
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.5]) } });
  mic.stop("close", "press");
  await vi.advanceTimersByTimeAsync(300);
  expect(events.map((e) => e.kind)).toEqual(["live", "audio", "closed"]);
  port.onmessage({ data: { kind: "drained", takeId: "press" } });
  expect(events.filter((e) => e.kind === "closed")).toHaveLength(1);
});

it("a renderer drain timeout keeps words without offering an incomplete recording retry", async () => {
  const { mic, port } = microphone();
  const take = harness();
  vi.stubGlobal("window", {
    atlas: { capsule: { sendMic: (event: MicEvent) => take.controller.micEvent(event) } },
  });
  take.capsule.onCloseMic = (takeId) => mic.stop("close", takeId);
  take.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  await mic.open("take-1");
  take.controller.handle({ kind: "begin", latched: false });
  port.onmessage({ data: { kind: "audio", takeId: "take-1", pcm: new Float32Array([0.25]) } });
  take.voice.handlers?.onPartial("Recognized prefix");
  take.voice.handlers?.onFailure("disconnected");
  await vi.advanceTimersByTimeAsync(300);
  expect(take.capsule.views.at(-1)).toMatchObject({ text: "Recognized prefix", insertable: false });
  expect(take.capsule.views.at(-1)).not.toHaveProperty("retry");
  take.controller.retryPressed();
  await vi.advanceTimersByTimeAsync(0);
  expect(take.voice.starts).toHaveLength(1);
});

it("a confirmed worklet drain makes the complete recording available for retry", async () => {
  const { mic, port } = microphone();
  const take = harness();
  vi.stubGlobal("window", {
    atlas: { capsule: { sendMic: (event: MicEvent) => take.controller.micEvent(event) } },
  });
  take.capsule.onCloseMic = (takeId) => mic.stop("close", takeId);
  take.controller.handle({ kind: "prepare" });
  await vi.advanceTimersByTimeAsync(0);
  await mic.open("take-1");
  take.controller.handle({ kind: "begin", latched: false });
  port.onmessage({ data: { kind: "audio", takeId: "take-1", pcm: new Float32Array([0.25]) } });
  take.voice.handlers?.onPartial("Recognized prefix");
  take.voice.handlers?.onFailure("disconnected");
  port.onmessage({ data: { kind: "drained", takeId: "take-1" } });
  await vi.advanceTimersByTimeAsync(300);
  expect(take.capsule.views.at(-1)).toMatchObject({ text: "Recognized prefix", insertable: false });
  expect(take.capsule.views.at(-1)).toMatchObject({ retry: "ready" });
  take.controller.retryPressed();
  await vi.advanceTimersByTimeAsync(0);
  expect(take.voice.starts).toHaveLength(2);
});

it("cancellation drops the tail and an old take's queued frames cannot enter a new take", async () => {
  const { mic, events, port } = microphone();
  await mic.open("old");
  port.onmessage({ data: { kind: "audio", takeId: "old", pcm: new Float32Array([0.5]) } });
  mic.stop("close", "old");
  mic.stop("drop", "old");
  await mic.open("new");
  port.onmessage({ data: { kind: "audio", takeId: "old", pcm: new Float32Array([0.5]) } });
  port.onmessage({ data: { kind: "drained", takeId: "old" } });
  mic.stop("close", "new");
  port.onmessage({ data: { kind: "drained", takeId: "new" } });
  await vi.advanceTimersByTimeAsync(500);
  expect(events.filter((e) => e.kind === "audio")).toEqual([]);
  expect(events.filter((e) => e.kind === "closed")).toEqual([
    { kind: "closed", drained: true, takeId: "new" },
  ]);
});

it("reports and releases a microphone that never supplies its first samples", async () => {
  const { mic, events, track } = microphone();
  await mic.open("press");
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events.filter((e) => e.kind === "failed")).toEqual([
    { takeId: "press", kind: "failed", reason: "no_audio" },
  ]);
  expect(track.stop).toHaveBeenCalledOnce();
});

it("counts digital silence as audio but fails once when frames stop", async () => {
  const { mic, events, port } = microphone();
  await mic.open("press");
  for (let i = 0; i < 6; i++) {
    port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array(800) } });
    await vi.advanceTimersByTimeAsync(1_000);
  }
  expect(events.filter((e) => e.kind === "failed")).toEqual([]);
  await vi.advanceTimersByTimeAsync(1_000);
  expect(events.filter((e) => e.kind === "failed")).toEqual([
    { takeId: "press", kind: "failed", reason: "audio_stalled" },
  ]);
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array(800) } });
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events.filter((e) => e.kind === "failed")).toHaveLength(1);
});

it("reports an unplugged track immediately and a new take can record", async () => {
  const { mic, events, port, track } = microphone();
  await mic.open("old");
  track.dispatchEvent(new Event("ended"));
  expect(events.filter((e) => e.kind === "failed")).toEqual([
    { takeId: "old", kind: "failed", reason: "track_ended" },
  ]);
  await mic.open("new");
  port.onmessage({ data: { kind: "audio", takeId: "new", pcm: new Float32Array(800) } });
  mic.stop("close", "new");
  port.onmessage({ data: { kind: "drained", takeId: "new" } });
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events.filter((e) => e.kind === "failed")).toHaveLength(1);
  expect(events.at(-1)).toEqual({ takeId: "new", kind: "closed", drained: true });
});

it("a repeated close still has a drain deadline and never reports lost audio", async () => {
  const { mic, events, track } = microphone();
  await mic.open("press");
  mic.stop("close", "press");
  mic.stop("close", "press");
  track.dispatchEvent(new Event("ended"));
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events.filter((e) => e.kind === "closed")).toEqual([
    { takeId: "press", kind: "closed", drained: false },
  ]);
  expect(events.filter((e) => e.kind === "failed")).toEqual([]);
});

it.each(["resolve", "reject"])("ignores a canceled microphone's late %s", async (result) => {
  const { mic, events, track, port } = microphone();
  let finish: () => void = () => {};
  const waiting = new Promise<{ getTracks(): (typeof track)[] }>((resolve, reject) => {
    finish = () =>
      result === "resolve"
        ? resolve({ getTracks: () => [track] })
        : reject(new Error("old failure"));
  });
  let opens = 0;
  vi.stubGlobal("navigator", {
    mediaDevices: {
      getUserMedia: () => (++opens === 1 ? waiting : Promise.resolve({ getTracks: () => [track] })),
    },
  });
  const old = mic.open("old");
  await vi.advanceTimersByTimeAsync(0);
  mic.stop("drop", "old");
  await mic.open("new");
  finish();
  await old;
  port.onmessage({ data: { kind: "audio", takeId: "new", pcm: new Float32Array(800) } });
  mic.stop("close", "new");
  port.onmessage({ data: { kind: "drained", takeId: "new" } });
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events.filter((e) => e.kind === "failed")).toEqual([]);
  expect(events.filter((e) => e.kind === "live")).toEqual([
    { takeId: "new", kind: "live", echoCancelling: true },
  ]);
});

it("bounds a pending browser microphone request and releases its late stream", async () => {
  const { mic, events, track } = microphone();
  let finish: () => void = () => {};
  vi.stubGlobal("navigator", {
    mediaDevices: {
      getUserMedia: () =>
        new Promise((resolve) => {
          finish = () => resolve({ getTracks: () => [track] });
        }),
    },
  });
  const opening = mic.open("press");
  await vi.advanceTimersByTimeAsync(5_000);
  expect(events).toEqual([{ takeId: "press", kind: "failed", reason: "no_audio" }]);
  finish();
  await opening;
  expect(track.stop).toHaveBeenCalledOnce();
  expect(events).toHaveLength(1);
});

it("late worklet initialization cannot replace the new take's capture node", async () => {
  const { mic } = microphone();
  let finishModule: () => void = () => {};
  const pendingModule = new Promise<void>((resolve) => {
    finishModule = resolve;
  });
  let contexts = 0;
  const ports: {
    onmessage: (event: { data: unknown }) => void;
    postMessage: ReturnType<typeof vi.fn<(message: { kind: string; takeId: string }) => void>>;
  }[] = [];
  vi.stubGlobal(
    "AudioContext",
    class {
      audioWorklet = { addModule: () => (++contexts === 1 ? pendingModule : Promise.resolve()) };
      createMediaStreamSource() {
        return { connect: vi.fn(), disconnect: vi.fn() };
      }
    },
  );
  vi.stubGlobal(
    "AudioWorkletNode",
    class {
      port = {
        onmessage: vi.fn<(event: { data: unknown }) => void>(),
        postMessage: vi.fn<(message: { kind: string; takeId: string }) => void>(),
      };
      constructor() {
        ports.push(this.port);
      }
    },
  );
  const old = mic.open("old");
  await vi.advanceTimersByTimeAsync(5_000);
  const fresh = mic.open("new");
  await vi.advanceTimersByTimeAsync(0);
  finishModule();
  await Promise.all([old, fresh]);
  const active = ports.find((port) =>
    port.postMessage.mock.calls.some(
      ([message]) => message.kind === "start" && message.takeId === "new",
    ),
  );
  if (!active) throw new Error("New microphone never started");
  active.onmessage({ data: { kind: "audio", takeId: "new", pcm: new Float32Array(800) } });
  mic.stop("close", "new");
  expect(active.postMessage).toHaveBeenCalledWith({ kind: "drain", takeId: "new" });
  active.onmessage({ data: { kind: "drained", takeId: "new" } });
});

it("tries the configured microphone backups instead of silently taking another input", async () => {
  const { events, track, port } = microphone();
  const requested: unknown[] = [];
  vi.stubGlobal("navigator", {
    mediaDevices: {
      enumerateDevices: async () => [
        { kind: "audioinput", label: "USB mic", deviceId: "usb" },
        { kind: "audioinput", label: "Laptop mic", deviceId: "laptop" },
      ],
      getUserMedia: async (constraints: unknown) => {
        requested.push(constraints);
        if (requested.length === 1)
          throw Object.assign(new Error("busy"), { name: "NotReadableError" });
        return { getTracks: () => [track] };
      },
    },
  });
  const mic = new Microphone({
    onPcm: () => {},
    onLive: () => {},
    preferences: async () => ({
      microphones: [
        { kind: "device", name: "USB mic" },
        { kind: "device", name: "Laptop mic" },
      ],
      meetings: null,
    }),
  });
  await mic.open("preferred");
  port.onmessage({ data: { kind: "audio", takeId: "preferred", pcm: new Float32Array([0.25]) } });
  expect(requested).toEqual([
    {
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        deviceId: { exact: "usb" },
      },
    },
    {
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        deviceId: { exact: "laptop" },
      },
    },
  ]);
  expect(events).toContainEqual({ takeId: "preferred", kind: "live", echoCancelling: true });
  mic.stop("drop");
});

it("does not open an unlisted input when preferred devices are absent or ambiguous", async () => {
  const { events, track } = microphone();
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [track] }));
  vi.stubGlobal("navigator", {
    mediaDevices: {
      getUserMedia,
      enumerateDevices: async () => [
        { kind: "audioinput", label: "Twin", deviceId: "one" },
        { kind: "audioinput", label: "Twin", deviceId: "two" },
      ],
    },
  });
  const mic = new Microphone({
    onPcm: () => {},
    onLive: () => {},
    preferences: async () => ({ microphones: [{ kind: "device", name: "Twin" }], meetings: null }),
  });
  await mic.open("ambiguous");
  expect(getUserMedia).not.toHaveBeenCalled();
  expect(events).toContainEqual({ takeId: "ambiguous", kind: "failed", reason: "no_microphone" });
});

it("can use an explicitly ranked system default when a named-device scan fails", async () => {
  const { events, track, port } = microphone();
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [track] }));
  vi.stubGlobal("navigator", {
    mediaDevices: {
      getUserMedia,
      enumerateDevices: async () => {
        throw new Error("scan unavailable");
      },
    },
  });
  const mic = new Microphone({
    onPcm: () => {},
    onLive: () => {},
    preferences: async () => ({
      microphones: [{ kind: "device", name: "USB" }, { kind: "system" }],
      meetings: null,
    }),
  });
  await mic.open("fallback");
  port.onmessage({ data: { kind: "audio", takeId: "fallback", pcm: new Float32Array([0.25]) } });
  expect(events).toContainEqual({ takeId: "fallback", kind: "live", echoCancelling: true });
  expect(getUserMedia).toHaveBeenCalledOnce();
  mic.stop("drop");
});

it("permission denial stops the chain and a later take reads fresh preferences", async () => {
  const { track } = microphone();
  const getUserMedia = vi
    .fn()
    .mockRejectedValueOnce(Object.assign(new Error("denied"), { name: "NotAllowedError" }))
    .mockResolvedValue({ getTracks: () => [track] });
  vi.stubGlobal("navigator", {
    mediaDevices: {
      getUserMedia,
      enumerateDevices: async () => [{ kind: "audioinput", label: "USB", deviceId: "usb" }],
    },
  });
  let preferred = true;
  const mic = new Microphone({
    onPcm: () => {},
    onLive: () => {},
    preferences: async () => ({
      microphones: preferred
        ? [{ kind: "device", name: "USB" }, { kind: "system" }]
        : [{ kind: "system" }],
      meetings: null,
    }),
  });
  await mic.open("denied");
  expect(getUserMedia).toHaveBeenCalledOnce();
  preferred = false;
  await mic.open("fresh");
  expect(getUserMedia).toHaveBeenLastCalledWith({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
  mic.stop("drop");
});

it("forwards non-empty open PCM blocks to onPcm and calls onRelease when released", async () => {
  const { port } = microphone();
  const blocks: Float32Array[] = [];
  let released = 0;
  const mic = new Microphone({
    onPcm: (pcm) => blocks.push(pcm),
    onRelease: () => {
      released += 1;
    },
  });

  await mic.open("press");
  const sample = new Float32Array([0.1, -0.2]);
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array(0) } });
  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: sample } });
  expect(blocks).toEqual([sample]);
  expect(released).toBe(0);

  mic.stop("close", "press");
  expect(released).toBe(1);

  port.onmessage({ data: { kind: "audio", takeId: "press", pcm: new Float32Array([0.3]) } });
  expect(blocks).toEqual([sample]);
});

it("preloads the worklet on warm without opening a mic and resumes a suspended context on open", async () => {
  const events: MicEvent[] = [];
  const port = { onmessage: vi.fn<(event: { data: unknown }) => void>(), postMessage: vi.fn() };
  const track = Object.assign(new EventTarget(), {
    stop: vi.fn(),
    getSettings: () => ({ echoCancellation: true }),
  });
  const source = { connect: vi.fn(), disconnect: vi.fn() };
  const addModule = vi.fn(async () => {});
  const resume = vi.fn(async () => {
    contextState = "running";
  });
  let contextState: AudioContextState = "suspended";
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [track] }));
  vi.stubGlobal("window", {
    atlas: { capsule: { sendMic: (event: MicEvent) => events.push(event) } },
  });
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
  vi.stubGlobal(
    "AudioContext",
    class {
      get state() {
        return contextState;
      }
      audioWorklet = { addModule };
      resume = resume;
      createMediaStreamSource() {
        return source;
      }
    },
  );
  vi.stubGlobal(
    "AudioWorkletNode",
    class {
      port = port;
    },
  );

  const mic = new Microphone({ onPcm: () => {} });
  mic.warm();
  await vi.advanceTimersByTimeAsync(0);
  expect(addModule).toHaveBeenCalledOnce();
  expect(getUserMedia).not.toHaveBeenCalled();

  await mic.open("press");
  expect(addModule).toHaveBeenCalledOnce();
  expect(resume).toHaveBeenCalledOnce();
  expect(source.connect).toHaveBeenCalledOnce();
  mic.stop("drop");
});

it("reads audio preferences in parallel with loading the capture worklet", async () => {
  const { track } = microphone();
  let finishModule: () => void = () => {};
  const pendingModule = new Promise<void>((resolve) => {
    finishModule = resolve;
  });
  vi.stubGlobal(
    "AudioContext",
    class {
      audioWorklet = { addModule: () => pendingModule };
      createMediaStreamSource() {
        return { connect: vi.fn(), disconnect: vi.fn() };
      }
    },
  );
  vi.stubGlobal("navigator", {
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [track] }) },
  });
  const preferences = vi.fn(async () => ({
    microphones: [{ kind: "system" as const }],
    meetings: null,
  }));
  const mic = new Microphone({ onPcm: () => {}, preferences });

  const opening = mic.open("parallel");
  expect(preferences).toHaveBeenCalledOnce();

  finishModule();
  await opening;
  mic.stop("drop");
});

it("enumerates devices at most once per take across multiple named microphone fallbacks", async () => {
  const { track } = microphone();
  const enumerateDevices = vi.fn(async () => [
    { kind: "audioinput", label: "USB mic", deviceId: "usb" },
    { kind: "audioinput", label: "Laptop mic", deviceId: "laptop" },
  ]);
  let attempts = 0;
  vi.stubGlobal("navigator", {
    mediaDevices: {
      enumerateDevices,
      getUserMedia: async () => {
        attempts += 1;
        if (attempts === 1) throw Object.assign(new Error("busy"), { name: "NotReadableError" });
        return { getTracks: () => [track] };
      },
    },
  });
  const mic = new Microphone({
    onPcm: () => {},
    preferences: async () => ({
      microphones: [
        { kind: "device", name: "Missing mic" },
        { kind: "device", name: "USB mic" },
        { kind: "device", name: "Laptop mic" },
      ],
      meetings: null,
    }),
  });

  await mic.open("multi-named");
  expect(enumerateDevices).toHaveBeenCalledOnce();
  mic.stop("drop");
});

it("suspends an idle AudioContext after 60 s so Bluetooth headsets leave call mode, and resumes on the next press", async () => {
  const port = { onmessage: vi.fn<(event: { data: unknown }) => void>(), postMessage: vi.fn() };
  const track = Object.assign(new EventTarget(), {
    stop: vi.fn(),
    getSettings: () => ({ echoCancellation: true }),
  });
  const source = { connect: vi.fn(), disconnect: vi.fn() };
  let contextState: AudioContextState = "running";
  const suspend = vi.fn(async () => {
    contextState = "suspended";
  });
  const resume = vi.fn(async () => {
    contextState = "running";
  });
  vi.stubGlobal("window", {
    atlas: { capsule: { sendMic: vi.fn() } },
  });
  vi.stubGlobal("navigator", {
    mediaDevices: { getUserMedia: async () => ({ getTracks: () => [track] }) },
  });
  vi.stubGlobal(
    "AudioContext",
    class {
      get state() {
        return contextState;
      }
      audioWorklet = { addModule: async () => {} };
      suspend = suspend;
      resume = resume;
      createMediaStreamSource() {
        return source;
      }
    },
  );
  vi.stubGlobal(
    "AudioWorkletNode",
    class {
      port = port;
    },
  );

  const mic = new Microphone({ onPcm: () => {} });
  await mic.open("first");
  mic.stop("drop", "first");
  await vi.advanceTimersByTimeAsync(59_000);
  expect(suspend).not.toHaveBeenCalled();

  await vi.advanceTimersByTimeAsync(1_000);
  expect(suspend).toHaveBeenCalledOnce();

  await mic.open("second");
  expect(resume).toHaveBeenCalledOnce();
  mic.stop("drop", "second");
});
