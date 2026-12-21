// Desktop inline dictation over the active engine's /voice/dictate WebSocket: captures 16 kHz mono
// PCM16 chunks via pcm-capture.js, streams live transcript.partial updates into the composer, and
// returns the final transcript on stop.
import { FINAL_TEXT_WITHIN_MS, type VoiceStatus } from "../../contract/generated";
import { DEFAULT_AUDIO, recordingMicrophones } from "../../shared/audio-preferences";
import type { EngineClient } from "../../shared/engine-client";
import { isRecord, readJson } from "../../shared/narrow";
import { DOWNLOAD_FAILURES } from "../../shared/speech-failures";
import { loudness } from "./level";
import { openMicrophone } from "./open-microphone";
import { Pcm16Chunker } from "./pcm16";
import { type Cancel, after } from "./timers";

type CaptureMessage =
  { kind: "audio"; takeId: string; pcm: Float32Array } | { kind: "drained"; takeId: string };

interface InlineDictateTake {
  stop(): Promise<string>;
  cancel(): void;
}

interface InlineDictateCallbacks {
  onPartial?: ((text: string) => void) | undefined;
  onLevel?: ((level: number) => void) | undefined;
  onStatus?: ((status: VoiceStatus["status"]) => void) | undefined;
  onError?: ((message: string) => void) | undefined;
}

const DRAIN_TIMEOUT_MS = 150;
const OPEN_TIMEOUT_MS = 5_000;

/** Start one inline dictation take against `engine`'s /voice/dictate socket. */
export async function startInlineDictate(
  engine: EngineClient,
  callbacks: InlineDictateCallbacks = {},
): Promise<InlineDictateTake> {
  const target = await engine.dictateSocket();
  if (!target) throw new Error("Atlas can't hear right now.");

  let settled = false;
  let closing = false;
  let started = false;
  let mic: InlineMicrophone | null = null;
  let cancelFinalWait: Cancel | undefined;
  let failTake: ((message: string) => void) | undefined;
  const queuedAudio: ArrayBuffer[] = [];

  const rawSocket = new WebSocket(target.url, target.protocols);
  const openingSocket = openSocket(rawSocket);
  const openingMic = InlineMicrophone.open(
    (pcm) => {
      if (started && rawSocket.readyState === WebSocket.OPEN) rawSocket.send(pcm);
      else if (!closing && !settled) queuedAudio.push(pcm);
    },
    callbacks.onLevel,
    () => !closing && !settled,
  );

  let socket: WebSocket;
  try {
    [socket, mic] = await Promise.all([openingSocket, openingMic]);
  } catch (error) {
    closing = true;
    void openingMic.then((opened) => opened.close(false)).catch(() => undefined);
    rawSocket.close();
    throw error;
  }

  const resetFinalWait = () => {
    cancelFinalWait?.();
    cancelFinalWait = after(FINAL_TEXT_WITHIN_MS, () => {
      failTake?.("Atlas can't hear right now.");
      socket.close();
    });
  };

  const final = new Promise<string>((resolve, reject) => {
    const fail = (message: string) => {
      if (settled) return;
      settled = true;
      cancelFinalWait?.();
      cancelFinalWait = undefined;
      mic?.close(false);
      reject(new Error(message));
      if (!closing) callbacks.onError?.(message);
    };
    failTake = fail;
    socket.onmessage = (message: MessageEvent<string>) => {
      const event = readJson(message.data);
      if (!isRecord(event)) return;
      const { type, text, code, status } = event;
      if (type === "status" && (status === "warming" || status === "listening")) {
        if (!closing && !settled) callbacks.onStatus?.(status);
      } else if (type === "transcript.partial") {
        if (closing && !settled) resetFinalWait();
        if (typeof text === "string" && text.trim() && !closing && !settled)
          callbacks.onPartial?.(text);
      } else if (type === "transcript.final" && typeof text === "string") {
        if (!settled) {
          settled = true;
          cancelFinalWait?.();
          cancelFinalWait = undefined;
          resolve(text);
        }
      } else if (type === "error") {
        fail(failureWords(code) || "Atlas can't hear right now.");
      }
    };
    socket.onclose = () => fail("Atlas stopped listening.");
  });
  // Only a stop waits for the words; a cancelled or errored take rejects them unheard.
  final.catch(() => undefined);

  const takeId = crypto.randomUUID();
  socket.send(JSON.stringify({ type: "start", take_id: takeId, app: "Atlas" }));
  started = true;
  for (const pcm of queuedAudio.splice(0)) {
    if (socket.readyState === WebSocket.OPEN) socket.send(pcm);
  }

  return {
    stop: async () => {
      closing = true;
      await mic.drainAndClose();
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "stop" }));
      if (!settled) resetFinalWait();
      try {
        const words = await final;
        if (socket.readyState === WebSocket.OPEN)
          socket.send(JSON.stringify({ type: "outcome", outcome: words ? "typed" : "empty" }));
        return words;
      } finally {
        cancelFinalWait?.();
        cancelFinalWait = undefined;
        socket.close();
      }
    },
    cancel: () => {
      closing = true;
      cancelFinalWait?.();
      cancelFinalWait = undefined;
      mic.close(false);
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "cancel" }));
      socket.close();
    },
  };
}

function openSocket(socket: WebSocket): Promise<WebSocket> {
  socket.binaryType = "arraybuffer";
  return new Promise((resolve, reject) => {
    let done = false;
    const cancelTimeout = after(OPEN_TIMEOUT_MS, () => {
      if (done) return;
      done = true;
      socket.close();
      reject(new Error("Atlas can't hear right now."));
    });
    socket.onopen = () => {
      if (done) return;
      done = true;
      cancelTimeout();
      resolve(socket);
    };
    socket.onerror = () => {
      if (done) return;
      done = true;
      cancelTimeout();
      reject(new Error("Atlas can't hear right now."));
    };
  });
}

class InlineMicrophone {
  private closed = false;
  private onDrained: (() => void) | null = null;

  private constructor(
    private readonly context: AudioContext,
    private readonly stream: MediaStream,
    private readonly source: MediaStreamAudioSourceNode,
    private readonly capture: AudioWorkletNode,
    private readonly chunker: Pcm16Chunker,
    private readonly onLevel: ((level: number) => void) | undefined,
  ) {
    this.capture.port.onmessage = ({ data }: MessageEvent<CaptureMessage>) => {
      if (data.kind === "drained") {
        this.finishDrain();
        return;
      }
      if (data.kind !== "audio" || this.closed) return;
      this.chunker.push(data.pcm);
      this.onLevel?.(loudness(data.pcm));
    };
  }

  static async open(
    send: (pcm: ArrayBuffer) => void,
    onLevel: ((level: number) => void) | undefined,
    active: () => boolean,
  ): Promise<InlineMicrophone> {
    const preferences = await (window.atlas.audio?.read().catch(() => DEFAULT_AUDIO) ??
      Promise.resolve(DEFAULT_AUDIO));
    const stream = await openMicrophone({
      order: recordingMicrophones({ preferences }),
      active,
    });
    let context: AudioContext | undefined;
    try {
      context = new AudioContext({ sampleRate: 16_000 });
      if (context.state === "suspended") await context.resume();
      await context.audioWorklet.addModule("./pcm-capture.js");
      const capture = new AudioWorkletNode(context, "pcm-capture");
      const chunker = new Pcm16Chunker(send);
      const source = context.createMediaStreamSource(stream);
      const instance = new InlineMicrophone(context, stream, source, capture, chunker, onLevel);
      capture.port.postMessage({ kind: "start", takeId: "inline" });
      source.connect(capture);
      return instance;
    } catch (error) {
      for (const track of stream.getTracks()) track.stop();
      void context?.close();
      throw error;
    }
  }

  private finishDrain(): void {
    this.onDrained?.();
    this.onDrained = null;
  }

  async drainAndClose(): Promise<void> {
    if (this.closed) return;
    await new Promise<void>((resolve) => {
      const done = () => {
        cancelTimer();
        this.onDrained = null;
        resolve();
      };
      const cancelTimer = after(DRAIN_TIMEOUT_MS, done);
      this.onDrained = done;
      this.capture.port.postMessage({ kind: "drain", takeId: "inline" });
    });
    this.close(true);
  }

  close(flush = true): void {
    if (this.closed) return;
    this.closed = true;
    this.onDrained = null;
    if (flush) this.chunker.flush();
    this.source.disconnect?.();
    this.capture.disconnect?.();
    for (const track of this.stream.getTracks()) track.stop();
    void this.context.close();
    this.onLevel?.(0);
  }
}

function failureWords(code: unknown): string {
  if (code === "stt_unavailable") return "Atlas can't hear right now.";
  if (code === "stt_key_refused") return "Your speech key didn't work.";
  return Object.entries(DOWNLOAD_FAILURES).find(([known]) => known === code)?.[1] ?? "";
}
