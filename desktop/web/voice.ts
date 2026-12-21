// The website's own voice: the browser's microphone, 16 kHz mono in 50 ms PCM16 chunks, sent on
// the website's own address to the engine's /voice/dictate or /voice/compose (the cookie carries
// its key), as main does for the desktop. A Dictate take gives back the words; a Compose press
// hands them to the window's own listener (compose.onHeard), which works the page as Compose over
// Atlas's window does (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md).
import type {
  Hearing,
  HeardOutcome,
  VoiceBridge,
  VoiceStatusKind,
  VoiceTake,
} from "../src/preload/bridge";
import { loudness } from "../src/renderer/lib/level";
import { Pcm16Chunker } from "../src/renderer/lib/pcm16";
import { clientProtocols } from "../src/shared/client-version";
import { isRecord, readJson } from "../src/shared/narrow";
import { DOWNLOAD_FAILURES } from "../src/shared/speech-failures";

type Heard = (hearing: Hearing) => Promise<HeardOutcome>;

/** What src/renderer/public/pcm-capture.js posts back. */
type CaptureMessage =
  { kind: "audio"; takeId: string; pcm: Float32Array } | { kind: "drained"; takeId: string };

/** `heard`: the window's Compose listener now, if it set one. */
export function webVoice(heard: () => Heard | null): VoiceBridge {
  return {
    dictate: (onLevel, onPartial, onStatus) =>
      take("dictate", onLevel, onPartial, onStatus, async (text) => text),
    compose: (onLevel) =>
      take("compose", onLevel, undefined, undefined, async (words): Promise<HeardOutcome> => {
        if (!words.trim()) return { kind: "refused", notice: "Atlas didn't hear anything." };
        const listener = heard();
        return listener ? listener({ words, dropped: () => false }) : { kind: "unhandled" };
      }),
  };
}

async function take<T>(
  kind: "dictate" | "compose",
  onLevel: ((level: number) => void) | undefined,
  onPartial: ((text: string) => void) | undefined,
  onStatus: ((status: VoiceStatusKind) => void) | undefined,
  then: (words: string) => Promise<T>,
): Promise<VoiceTake<T>> {
  const socket = await opened(
    new WebSocket(location.origin.replace(/^http/, "ws") + `/voice/${kind}`, clientProtocols("")),
  );
  const takeId = crypto.randomUUID();
  socket.send(JSON.stringify({ type: "start", take_id: takeId, app: "Atlas website" }));
  let mic: Microphone;
  try {
    mic = await Microphone.open((pcm) => socket.send(pcm), onLevel);
  } catch (error) {
    socket.close();
    throw error;
  }
  const final = new Promise<string>((resolve, reject) => {
    socket.onmessage = (message: MessageEvent<string>) => {
      const event = readJson(message.data);
      if (!isRecord(event)) return;
      const { type, text, code, status } = event;
      if (type === "status" && (status === "warming" || status === "listening")) onStatus?.(status);
      else if (type === "transcript.partial" && typeof text === "string" && text.trim())
        onPartial?.(text);
      else if (type === "transcript.final" && typeof text === "string") resolve(text);
      else if (type === "error") reject(new Error(failure(code)));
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
        if (kind === "dictate")
          socket.send(JSON.stringify({ type: "outcome", outcome: words ? "typed" : "empty" }));
        return await then(words);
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

function opened(socket: WebSocket): Promise<WebSocket> {
  socket.binaryType = "arraybuffer";
  return new Promise((resolve, reject) => {
    socket.onopen = () => resolve(socket);
    socket.onerror = () => reject(new Error("Atlas can't hear right now."));
  });
}

/** One take of the browser's microphone. */
class Microphone {
  private constructor(
    private readonly context: AudioContext,
    private readonly stream: MediaStream,
    private readonly source: MediaStreamAudioSourceNode,
    private readonly capture: AudioWorkletNode,
    private readonly chunker: Pcm16Chunker,
    private readonly onLevel: ((level: number) => void) | undefined,
  ) {}

  static async open(
    send: (pcm: ArrayBuffer) => void,
    onLevel?: (level: number) => void,
  ): Promise<Microphone> {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    let context: AudioContext | undefined;
    try {
      // The browser resamples the mic to the context's rate: 16 kHz, as Deepgram expects.
      context = new AudioContext({ sampleRate: 16_000 });
      await context.audioWorklet.addModule(`${import.meta.env.BASE_URL}pcm-capture.js`);
      const capture = new AudioWorkletNode(context, "pcm-capture");
      const chunker = new Pcm16Chunker(send);
      capture.port.onmessage = ({ data }: MessageEvent<CaptureMessage>) => {
        if (data.kind !== "audio") return;
        chunker.push(data.pcm);
        onLevel?.(loudness(data.pcm));
      };
      // The worklet posts audio only for a take it was told of; a website take has one at a time.
      capture.port.postMessage({ kind: "start", takeId: "web" });
      const source = context.createMediaStreamSource(stream);
      source.connect(capture);
      return new Microphone(context, stream, source, capture, chunker, onLevel);
    } catch (error) {
      for (const track of stream.getTracks()) track.stop();
      void context?.close();
      throw error;
    }
  }

  /** `flush`: the last words live in the tail, so a stop sends it; a cancel doesn't. */
  close(flush = true): void {
    if (flush) this.chunker.flush();
    this.source.disconnect?.();
    this.capture.disconnect?.();
    for (const track of this.stream.getTracks()) track.stop();
    void this.context.close();
    this.onLevel?.(0);
  }
}

/** What the user is told for the engine's error `code`; nothing for one this app doesn't know. */
function failure(code: unknown): string {
  if (code === "stt_unavailable") return "Atlas can't hear right now.";
  if (code === "stt_key_refused") return "Your speech key didn't work.";
  return Object.entries(DOWNLOAD_FAILURES).find(([known]) => known === code)?.[1] ?? "";
}
