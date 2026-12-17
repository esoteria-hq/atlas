// Dictation inside a chat box: click the mic to talk, click again to type the words in. The same
// on the desktop and the website, and never through the capsule: the website's own voice
// (window.atlas.voice) where there is one, else this window's microphone streamed straight to the
// engine's /voice/dictate, as main's voice socket does for the keys (main/dictate/voice.ts).
import { useEffect, useRef, useState } from "react";
import { FINAL_TEXT_WITHIN_MS } from "../../../contract/generated";
import {
  DEFAULT_AUDIO,
  type MicrophoneChoice,
  recordingMicrophones,
} from "../../../shared/audio-preferences";
import { clientProtocols } from "../../../shared/client-version";
import { isRecord, readJson } from "../../../shared/narrow";
import { DOWNLOAD_FAILURES } from "../../../shared/speech-failures";
import { attempt } from "../../lib/attempt";
import { loudness } from "../../lib/level";
import { Pcm16Chunker } from "../../lib/pcm16";
import { after } from "../../lib/timers";
import { toast } from "../toast";

type DictateStatus = "idle" | "starting" | "listening" | "finishing";

interface InlineDictate {
  status: DictateStatus;
  /** The mic's loudness now, 0 to 1, in tenths so a quiet room doesn't redraw the box. */
  level: number;
  /** The words heard so far in this take, as the engine revises them. */
  partial: string;
  error: string | null;
  /** Idle: starts listening. Listening: stops and types the words in. */
  toggle: () => void;
  /** Drops the take unheard. */
  cancel: () => void;
}

/** One take: `stop` ends it and gives the words, `cancel` drops it (as the website's voice). */
interface VoiceTake<T> {
  stop(): Promise<T>;
  cancel(): void;
}

/** What src/renderer/public/pcm-capture.js posts back. */
type CaptureMessage =
  { kind: "audio"; takeId: string; pcm: Float32Array } | { kind: "drained"; takeId: string };

interface Listeners {
  onLevel: (level: number) => void;
  onPartial: (words: string) => void;
  /** The take ended on its own before a stop: the engine refused it or the socket went. */
  onFailure: (message: string) => void;
}

const CANT_HEAR = "Atlas can't hear right now.";
const COMPOSER_APP = "Atlas composer";

export function useInlineDictate({
  onTranscript,
}: {
  onTranscript: (text: string) => void;
}): InlineDictate {
  const [status, setStatus] = useState<DictateStatus>("idle");
  const [level, setLevel] = useState(0);
  const [partial, setPartial] = useState("");
  const [error, setError] = useState<string | null>(null);
  const take = useRef<VoiceTake<string> | null>(null);
  // Counts takes, so an answer for one cancelled or replaced meanwhile is dropped.
  const generation = useRef(0);

  // The microphone, the AudioContext and the socket outlive the box unless it lets them go.
  useEffect(
    () => () => {
      generation.current += 1;
      take.current?.cancel();
      take.current = null;
    },
    [],
  );

  const settle = () => {
    setStatus("idle");
    setLevel(0);
    setPartial("");
  };

  const fail = (message: string) => {
    setError(message);
    toast(message);
  };

  const start = async () => {
    const mine = ++generation.current;
    setError(null);
    setPartial("");
    setStatus("starting");
    const listeners: Listeners = {
      onLevel: (next) => {
        if (generation.current === mine) setLevel(Math.round(next * 10) / 10);
      },
      onPartial: (words) => {
        if (generation.current === mine) setPartial(words);
      },
      onFailure: (message) => {
        if (generation.current !== mine) return;
        generation.current += 1;
        take.current?.cancel();
        take.current = null;
        settle();
        fail(message);
      },
    };
    const opened = await attempt(openTake(listeners));
    if (generation.current !== mine) {
      if (opened.ok) opened.value.cancel();
      return;
    }
    if (!opened.ok) {
      settle();
      fail(messageOf(opened.error));
      return;
    }
    take.current = opened.value;
    setStatus("listening");
  };

  const stop = async () => {
    const going = take.current;
    if (!going) return;
    const mine = generation.current;
    take.current = null;
    setStatus("finishing");
    const heard = await attempt(going.stop());
    if (generation.current !== mine) return;
    generation.current += 1;
    settle();
    if (!heard.ok) {
      fail(messageOf(heard.error));
      return;
    }
    const text = heard.value.trim();
    if (text) onTranscript(text);
  };

  const cancel = () => {
    generation.current += 1;
    take.current?.cancel();
    take.current = null;
    settle();
  };

  const toggle = () => {
    if (status === "idle") void start();
    else if (status === "listening") void stop();
    else if (status === "starting") cancel();
  };

  return { status, level, partial, error, toggle, cancel };
}

/** The website's own voice where the window has one; else this window's mic to the engine. */
function openTake(listeners: Listeners): Promise<VoiceTake<string>> {
  const voice = window.atlas.voice;
  if (voice) return voice.dictate(listeners.onLevel);
  return openEngineTake(listeners);
}

async function openEngineTake(listeners: Listeners): Promise<VoiceTake<string>> {
  const server = await window.atlas.connection();
  if (!server) throw new Error("Atlas isn't connected.");
  const socket = await opened(
    new WebSocket(
      server.serverUrl.replace(/^http/, "ws") + "/voice/dictate",
      clientProtocols(server.token),
    ),
  );
  const takeId = crypto.randomUUID();
  socket.send(JSON.stringify({ type: "start", take_id: takeId, app: COMPOSER_APP }));
  let ended = false;
  let stopping = false;
  const end = (message: string) => {
    if (ended) return;
    ended = true;
    if (!stopping) listeners.onFailure(message);
  };
  let resolveFinal: (text: string) => void = () => undefined;
  let rejectFinal: (error: Error) => void = () => undefined;
  const final = new Promise<string>((resolve, reject) => {
    resolveFinal = resolve;
    rejectFinal = reject;
  });
  // Only a stop waits for the words; a cancelled take's closing socket rejects them unheard.
  final.catch(() => undefined);
  socket.onmessage = (message: MessageEvent<unknown>) => {
    if (typeof message.data !== "string") return;
    const event = readJson(message.data);
    if (!isRecord(event)) return;
    const { type, text, code } = event;
    if (type === "transcript.partial" && typeof text === "string") {
      if (text) listeners.onPartial(text);
    } else if (type === "transcript.final" && typeof text === "string") {
      ended = true;
      resolveFinal(text);
    } else if (type === "error") {
      const words = failure(code);
      rejectFinal(new Error(words));
      end(words);
    }
  };
  socket.onclose = () => {
    rejectFinal(new Error("Atlas stopped listening."));
    end("Atlas stopped listening.");
  };
  let mic: Microphone;
  try {
    mic = await Microphone.open({
      send: (pcm) => {
        if (socket.readyState === WebSocket.OPEN) socket.send(pcm);
      },
      onLevel: listeners.onLevel,
    });
  } catch (error) {
    ended = true;
    socket.close();
    throw error;
  }
  return {
    stop: async () => {
      stopping = true;
      mic.close();
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "stop" }));
      const due = after(FINAL_TEXT_WITHIN_MS, () => rejectFinal(new Error(CANT_HEAR)));
      const heard = await attempt(final);
      due();
      if (heard.ok && socket.readyState === WebSocket.OPEN)
        socket.send(
          JSON.stringify({ type: "outcome", outcome: heard.value.trim() ? "typed" : "empty" }),
        );
      socket.close();
      if (!heard.ok) throw heard.error;
      return heard.value;
    },
    cancel: () => {
      stopping = true;
      ended = true;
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
    socket.onerror = () => reject(new Error(CANT_HEAR));
  });
}

/** One take of this window's microphone: the user's chosen one where Settings names it. */
class Microphone {
  private constructor(
    private readonly context: AudioContext,
    private readonly stream: MediaStream,
    private readonly chunker: Pcm16Chunker,
    private readonly onLevel: (level: number) => void,
  ) {}

  static async open({
    send,
    onLevel,
  }: {
    send: (pcm: ArrayBuffer) => void;
    onLevel: (level: number) => void;
  }): Promise<Microphone> {
    const preferences = await (window.atlas.audio?.read() ?? Promise.resolve(DEFAULT_AUDIO)).catch(
      () => DEFAULT_AUDIO,
    );
    const stream = await chosenMicrophone(recordingMicrophones({ preferences }));
    let context: AudioContext | undefined;
    try {
      // Chromium resamples the mic to the context's rate: 16 kHz, as the engine expects.
      context = new AudioContext({ sampleRate: 16_000 });
      await context.audioWorklet.addModule("./pcm-capture.js");
      const capture = new AudioWorkletNode(context, "pcm-capture");
      const chunker = new Pcm16Chunker(send);
      capture.port.onmessage = ({ data }: MessageEvent<CaptureMessage>) => {
        if (data.kind !== "audio") return;
        chunker.push(data.pcm);
        onLevel(loudness(data.pcm));
      };
      // The worklet posts audio only for a take it was told of; the box has one at a time.
      capture.port.postMessage({ kind: "start", takeId: "composer" });
      if (context.state === "suspended") await context.resume();
      context.createMediaStreamSource(stream).connect(capture);
      return new Microphone(context, stream, chunker, onLevel);
    } catch (error) {
      for (const track of stream.getTracks()) track.stop();
      void context?.close();
      throw error;
    }
  }

  /** `flush`: the last words live in the tail, so a stop sends it; a cancel doesn't. */
  close(flush = true): void {
    if (flush) this.chunker.flush();
    for (const track of this.stream.getTracks()) track.stop();
    void this.context.close();
    this.onLevel(0);
  }
}

/** The first microphone in the user's order that opens; a named one only where it is plugged in,
 * never silently another. A refused permission ends the search. */
async function chosenMicrophone(order: readonly MicrophoneChoice[]): Promise<MediaStream> {
  const media = navigator.mediaDevices;
  let devices: MediaDeviceInfo[] | null = null;
  for (const choice of order) {
    let deviceId: string | undefined;
    if (choice.kind === "device") {
      devices ??= await media.enumerateDevices().catch(() => []);
      const named = devices.filter(
        (device) =>
          device.kind === "audioinput" &&
          device.deviceId !== "default" &&
          device.deviceId !== "communications" &&
          device.label === choice.name,
      );
      deviceId = named.length === 1 ? named[0]?.deviceId : undefined;
      if (!deviceId) continue;
    }
    const opened = await attempt(
      media.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          ...(deviceId && { deviceId: { exact: deviceId } }),
        },
      }),
    );
    if (opened.ok) return opened.value;
    const refused =
      opened.error instanceof Error &&
      ["NotAllowedError", "SecurityError"].includes(opened.error.name);
    if (refused) throw opened.error;
  }
  throw new Error("no_microphone");
}

/** What the user is told for the engine's error `code`. */
function failure(code: unknown): string {
  if (code === "stt_unavailable") return CANT_HEAR;
  if (code === "stt_key_refused") return "Your speech key didn't work.";
  return Object.entries(DOWNLOAD_FAILURES).find(([known]) => known === code)?.[1] ?? CANT_HEAR;
}

function messageOf(error: unknown): string {
  if (error instanceof Error) {
    if (error.name === "NotAllowedError" || error.name === "SecurityError")
      return "Atlas can't use the microphone. Allow it in your system settings, then try again.";
    if (error.message === "no_microphone") return "Atlas can't find a microphone.";
    if (error.message) return error.message;
  }
  return CANT_HEAR;
}
