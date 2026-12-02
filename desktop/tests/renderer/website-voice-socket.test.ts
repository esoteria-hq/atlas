// The website's voice socket (web/voice.ts): a Dictate take sends the mic's audio through the real
// worklet, gives back the server's final words, fails on the server's error whatever its code,
// passes over what isn't a transcript, and lets the mic and socket go when it can't start.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { webVoice } from "../../web/voice";

/** The voice socket the page opens: it opens on the next microtask, and the test plays the server. */
class ServerSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  static opened: ServerSocket[] = [];
  readyState = ServerSocket.CONNECTING;
  binaryType = "blob";
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    ServerSocket.opened.push(this);
    queueMicrotask(() => {
      this.readyState = ServerSocket.OPEN;
      this.onopen?.();
    });
  }

  /** Every frame the page sent: its JSON events and the mic's audio. */
  readonly sent: (string | ArrayBuffer)[] = [];

  send(frame: string | ArrayBuffer): void {
    this.sent.push(frame);
  }

  close(): void {
    if (this.readyState === ServerSocket.CLOSED) return;
    this.readyState = ServerSocket.CLOSED;
    this.onclose?.();
  }

  says(text: string): void {
    this.onmessage?.({ data: text });
  }
}

/** The browser's audio graph, which a test can't run: the mic's samples come only when a test
 * plays them through the worklet (`hears`). `failing` makes loading the worklet throw. */
class SilentAudioContext {
  static failing = false;
  readonly audioWorklet = {
    addModule: async () => {
      if (SilentAudioContext.failing) throw new Error("The worklet didn't load.");
    },
  };
  createMediaStreamSource() {
    return { connect: () => undefined };
  }
  async close() {}
}

type Message = { data: unknown };
interface Port {
  onmessage: ((message: Message) => void) | null;
  postMessage(data: unknown): void;
}
interface Processor {
  port: Port;
  process(inputs: Float32Array[][]): boolean;
}

/** The real worklet (src/renderer/public/pcm-capture.js) run in a stand-in AudioWorkletScope, so
 * the page has to speak its protocol to get any audio. */
const processors: Processor[] = [];
function realWorklet(): new () => Processor {
  let registered: (new () => Processor) | undefined;
  class AudioWorkletProcessor {
    readonly port: Port = { onmessage: null, postMessage: () => undefined };
  }
  const source = readFileSync(join(__dirname, "../../src/renderer/public/pcm-capture.js"), "utf8");
  // The worklet's own source, as a browser loads it.
  new Function("AudioWorkletProcessor", "registerProcessor", source)(
    AudioWorkletProcessor,
    (_name: string, processor: new () => Processor) => {
      registered = processor;
    },
  );
  if (!registered) throw new Error("pcm-capture.js registered no processor");
  return registered;
}
const PcmCapture = realWorklet();

/** The page's end of the worklet: what it posts reaches the processor, and back. */
class RealWorkletNode {
  readonly port: Port;
  constructor() {
    const processor = new PcmCapture();
    const port: Port = {
      onmessage: null,
      postMessage: (data) => processor.port.onmessage?.({ data }),
    };
    processor.port.postMessage = (data) => port.onmessage?.({ data });
    this.port = port;
    processors.push(processor);
  }
}

/** The mic hears `samples` once: one block through the worklet. */
function hears(samples: Float32Array): void {
  const processor = processors.at(-1);
  if (!processor) throw new Error("no worklet made");
  processor.process([[samples]]);
}

/** The browser's microphone: its tracks, stopped once the take lets it go. */
let tracks: { stopped: boolean; stop(): void }[] = [];
function microphone() {
  const track = {
    stopped: false,
    stop() {
      this.stopped = true;
    },
  };
  tracks.push(track);
  return { getTracks: () => [track] };
}

async function dictating() {
  const take = await webVoice(() => null).dictate();
  const socket = ServerSocket.opened.at(-1);
  if (!socket) throw new Error("no voice socket opened");
  return { take, socket };
}

beforeEach(() => {
  ServerSocket.opened = [];
  SilentAudioContext.failing = false;
  processors.length = 0;
  tracks = [];
  vi.stubGlobal("WebSocket", ServerSocket);
  vi.stubGlobal("location", { origin: "https://atlas.esoteria.ai" });
  vi.stubGlobal("navigator", {
    mediaDevices: { getUserMedia: async () => microphone() },
  });
  vi.stubGlobal("AudioContext", SilentAudioContext);
  vi.stubGlobal("AudioWorkletNode", RealWorkletNode);
});
afterEach(() => vi.unstubAllGlobals());

describe("the website's microphone", () => {
  it("sends what the mic hears to the server, in 50 ms PCM16 chunks", async () => {
    const { take, socket } = await dictating();

    hears(new Float32Array(800).fill(0.5));

    const audio = socket.sent.filter((frame) => frame instanceof ArrayBuffer);
    expect(audio.map((chunk) => chunk.byteLength)).toEqual([1600]);
    expect(new Int16Array(audio[0] as ArrayBuffer)[0]).toBe(Math.trunc(0.5 * 0x7fff));
    take.cancel();
  });

  it("a mic that can't start closes the voice socket", async () => {
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: async () => {
          throw new DOMException("Permission denied", "NotAllowedError");
        },
      },
    });

    await expect(webVoice(() => null).dictate()).rejects.toThrow();

    expect(ServerSocket.opened.map((socket) => socket.readyState)).toEqual([ServerSocket.CLOSED]);
  });

  it("an audio graph that can't start lets the mic go and closes the voice socket", async () => {
    SilentAudioContext.failing = true;

    await expect(webVoice(() => null).dictate()).rejects.toThrow();

    expect(tracks.map((track) => track.stopped)).toEqual([true]);
    expect(ServerSocket.opened.map((socket) => socket.readyState)).toEqual([ServerSocket.CLOSED]);
  });
});

describe("the website's voice socket", () => {
  it("gives back the final words, whatever take id the server put beside them", async () => {
    const { take, socket } = await dictating();

    socket.says(JSON.stringify({ type: "transcript.final", text: "Draft a note to Acme" }));

    await expect(take.stop()).resolves.toBe("Draft a note to Acme");
  });

  it("an error in a code this app doesn't know fails the take", async () => {
    const { take, socket } = await dictating();

    socket.says(JSON.stringify({ type: "error", code: "quota_exceeded" }));

    await expect(take.stop()).rejects.toThrow();
  });

  it("passes over a frame that isn't JSON or isn't a transcript, and the take goes on", async () => {
    const { take, socket } = await dictating();

    socket.says("{ not json");
    socket.says(JSON.stringify({ type: "transcript.partial", text: "Draft" }));
    socket.says(JSON.stringify({ type: "take.moved" }));
    socket.says(JSON.stringify({ type: "transcript.final", take_id: "t", text: "Draft it" }));

    await expect(take.stop()).resolves.toBe("Draft it");
  });

  it("a final whose words aren't text is no words: the take fails when the server closes", async () => {
    const { take, socket } = await dictating();

    socket.says(JSON.stringify({ type: "transcript.final", text: 5 }));
    socket.close();

    await expect(take.stop()).rejects.toThrow("Atlas stopped listening.");
  });
});
