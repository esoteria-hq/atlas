// Desktop inline dictation over the active engine's /voice/dictate WebSocket: captures 16 kHz mono
// PCM16 chunks via pcm-capture.js and returns the final transcript on stop, matching web/voice.ts.
import type { EngineClient } from "../../shared/engine-client";
import { isRecord, readJson } from "../../shared/narrow";
import { DOWNLOAD_FAILURES } from "../../shared/speech-failures";
import { loudness } from "./level";
import { Pcm16Chunker } from "./pcm16";

type CaptureMessage =
  { kind: "audio"; takeId: string; pcm: Float32Array } | { kind: "drained"; takeId: string };

interface InlineDictateTake {
  stop(): Promise<string>;
  cancel(): void;
}

/** Start one inline dictation take against `engine`'s /voice/dictate socket. */
export async function startInlineDictate(
  engine: EngineClient,
  onLevel?: (level: number) => void,
): Promise<InlineDictateTake> {
  const target = await engine.dictateSocket();
  if (!target) throw new Error("Atlas can't hear right now.");
  const socket = await openSocket(new WebSocket(target.url, target.protocols));
  const takeId = crypto.randomUUID();
  socket.send(JSON.stringify({ type: "start", take_id: takeId, app: "Atlas" }));
  let mic: InlineMicrophone;
  try {
    mic = await InlineMicrophone.open((pcm) => socket.send(pcm), onLevel);
  } catch (error) {
    socket.close();
    throw error;
  }
  const final = new Promise<string>((resolve, reject) => {
    socket.onmessage = (message: MessageEvent<string>) => {
      const event = readJson(message.data);
      if (!isRecord(event)) return;
      const { type, text, code } = event;
      if (type === "transcript.final" && typeof text === "string") resolve(text);
      else if (type === "error") reject(new Error(failureWords(code)));
    };
    socket.onclose = () => reject(new Error("Atlas stopped listening."));
  });
  // Only a stop waits for the words; a cancelled take's closing socket rejects them unheard.
  final.catch(() => undefined);
  return {
    stop: async () => {
      mic.close();
      socket.send(JSON.stringify({ type: "stop" }));
      try {
        const words = await final;
        socket.send(JSON.stringify({ type: "outcome", outcome: words ? "typed" : "empty" }));
        return words;
      } finally {
        socket.close();
      }
    },
    cancel: () => {
      mic.close(false);
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "cancel" }));
      socket.close();
    },
  };
}

function openSocket(socket: WebSocket): Promise<WebSocket> {
  socket.binaryType = "arraybuffer";
  return new Promise((resolve, reject) => {
    socket.onopen = () => resolve(socket);
    socket.onerror = () => reject(new Error("Atlas can't hear right now."));
  });
}

class InlineMicrophone {
  private constructor(
    private readonly context: AudioContext,
    private readonly stream: MediaStream,
    private readonly chunker: Pcm16Chunker,
    private readonly onLevel: ((level: number) => void) | undefined,
  ) {}

  static async open(
    send: (pcm: ArrayBuffer) => void,
    onLevel?: (level: number) => void,
  ): Promise<InlineMicrophone> {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    let context: AudioContext | undefined;
    try {
      context = new AudioContext({ sampleRate: 16_000 });
      await context.audioWorklet.addModule("./pcm-capture.js");
      const capture = new AudioWorkletNode(context, "pcm-capture");
      const chunker = new Pcm16Chunker(send);
      capture.port.onmessage = ({ data }: MessageEvent<CaptureMessage>) => {
        if (data.kind !== "audio") return;
        chunker.push(data.pcm);
        onLevel?.(loudness(data.pcm));
      };
      capture.port.postMessage({ kind: "start", takeId: "inline" });
      context.createMediaStreamSource(stream).connect(capture);
      return new InlineMicrophone(context, stream, chunker, onLevel);
    } catch (error) {
      for (const track of stream.getTracks()) track.stop();
      void context?.close();
      throw error;
    }
  }

  close(flush = true): void {
    if (flush) this.chunker.flush();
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
