// Full-duplex live voice call client over WS /voice/call: captures 16 kHz mono PCM16 from the
// microphone, plays back 24 kHz mono PCM16 from the engine gaplessly, handles barge-in, mute,
// live voice settings updates, and typed-note forwarding on both Desktop and Self-Hosted Web UI.
import {
  VOICE_CALL_INPUT_SAMPLE_RATE,
  VOICE_CALL_OUTPUT_SAMPLE_RATE,
  type VoiceCallBargeIn,
  type VoiceCallEnd,
  type VoiceCallEnded,
  type VoiceCallError,
  type VoiceCallErrorCode,
  type VoiceCallInterrupted,
  type VoiceCallMute,
  type VoiceCallReady,
  type VoiceCallStart,
  type VoiceCallStateKind,
  type VoiceCallText,
  type VoiceCallUpdateSettings,
  type VoiceCallWork,
} from "../../contract/generated";
import { DEFAULT_AUDIO, recordingMicrophones } from "../../shared/audio-preferences";
import type { EngineClient } from "../../shared/engine-client";
import { isRecord, readJson } from "../../shared/narrow";
import { loudness } from "./level";
import { openMicrophone } from "./open-microphone";
import { Pcm16Chunker } from "./pcm16";
import { type Cancel, after } from "./timers";

export const VOICE_CALL_SPEEDS = [0.75, 1, 1.25, 1.5] as const;

type CaptureMessage =
  { kind: "audio"; takeId: string; pcm: Float32Array } | { kind: "drained"; takeId: string };

interface VoiceCallConnectionOptions {
  callId: string;
  sessionId?: string | null | undefined;
  resolveSessionId?: (() => Promise<string | null>) | undefined;
  voice?: string | null | undefined;
  speed?: number | null | undefined;
  language?: string | null | undefined;
  greet?: boolean | undefined;
}

export type VoiceCallClientEvent =
  | { kind: "ready"; ready: VoiceCallReady }
  | { kind: "state"; state: VoiceCallStateKind }
  | { kind: "work"; work: VoiceCallWork }
  | { kind: "interrupted"; event: VoiceCallInterrupted }
  | { kind: "error"; error: VoiceCallError }
  | { kind: "ended"; ended: VoiceCallEnded }
  | { kind: "close"; reason?: string | undefined }
  | { kind: "input_level"; level: number }
  | { kind: "output_level"; level: number };

export interface VoiceCallSettingsPatch {
  voice?: string | null | undefined;
  speed?: number | null | undefined;
  language?: string | null | undefined;
}

export interface VoiceCallConnection {
  readonly callId: string;
  readonly sessionId: string;
  setMuted(muted: boolean): void;
  updateSettings(patch: VoiceCallSettingsPatch): void;
  sendText(text: string, asSpoken?: boolean): void;
  end(): Promise<VoiceCallEnded | null>;
  abort(): void;
}

const OPEN_TIMEOUT_MS = 6_000;
const END_WAIT_TIMEOUT_MS = 500;
const PLAYBACK_LEAD_SEC = 0.012;
const BARGE_IN_BASE_THRESHOLD = 0.26;
const BARGE_IN_ECHO_RATIO = 0.65;
const BARGE_IN_SUSTAINED_MS = 220;
const BARGE_IN_GRACE_MS = 180;
const BARGE_IN_COOLDOWN_MS = 600;

const VALID_STATES: ReadonlySet<string> = new Set<VoiceCallStateKind>([
  "connecting",
  "listening",
  "thinking",
  "speaking",
  "muted",
  "ended",
]);

const VALID_ERROR_CODES: ReadonlySet<string> = new Set<VoiceCallErrorCode>([
  "bad_request",
  "session_not_found",
  "call_already_active",
  "stt_unavailable",
  "tts_unavailable",
  "model_error",
]);

function workletAssetUrl(): string {
  const env = (import.meta as { env?: { BASE_URL?: unknown } }).env;
  const base = typeof env?.BASE_URL === "string" && env.BASE_URL ? env.BASE_URL : "./";
  return `${base.endsWith("/") ? base : `${base}/`}pcm-capture.js`;
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function parseStateKind(value: unknown): VoiceCallStateKind | null {
  if (typeof value !== "string" || !VALID_STATES.has(value)) return null;
  switch (value) {
    case "connecting":
    case "listening":
    case "thinking":
    case "speaking":
    case "muted":
    case "ended":
      return value;
    default:
      return null;
  }
}

function parseErrorCode(value: unknown): VoiceCallErrorCode {
  if (typeof value === "string" && VALID_ERROR_CODES.has(value)) {
    switch (value) {
      case "bad_request":
      case "session_not_found":
      case "call_already_active":
      case "stt_unavailable":
      case "tts_unavailable":
      case "model_error":
        return value;
      default:
        break;
    }
  }
  return "model_error";
}

function parseReady(raw: Record<string, unknown>): VoiceCallReady {
  return {
    type: "ready",
    call_id: asString(raw.call_id),
    session_id: asString(raw.session_id),
    teammate_id: typeof raw.teammate_id === "string" ? raw.teammate_id : null,
    agent_name: asString(raw.agent_name),
    sample_rate_in: asNumber(raw.sample_rate_in, VOICE_CALL_INPUT_SAMPLE_RATE),
    sample_rate_out: asNumber(raw.sample_rate_out, VOICE_CALL_OUTPUT_SAMPLE_RATE),
    tts_backend: asString(raw.tts_backend),
    voice: asString(raw.voice),
    speed: asNumber(raw.speed, 1),
  };
}

function parseInterrupted(raw: Record<string, unknown>): VoiceCallInterrupted {
  return {
    type: "interrupted",
    item_id: asString(raw.item_id),
    heard_ms: asNumber(raw.heard_ms, 0),
    heard_text: asString(raw.heard_text),
  };
}

function parseWork(raw: Record<string, unknown>): VoiceCallWork | null {
  const status = raw.status === "started" || raw.status === "landed" ? raw.status : null;
  if (!status) return null;
  return {
    type: "work",
    status,
    summary: asString(raw.summary),
  };
}

function parseError(raw: Record<string, unknown>): VoiceCallError {
  return {
    type: "error",
    code: parseErrorCode(raw.code),
    message: asString(raw.message, "Voice chat ran into an error."),
  };
}

function parseEnded(raw: Record<string, unknown>): VoiceCallEnded {
  return {
    type: "ended",
    call_id: asString(raw.call_id),
    duration_ms: asNumber(raw.duration_ms, 0),
    turns_count: asNumber(raw.turns_count, 0),
  };
}

/** Gapless 24 kHz mono Int16 PCM player with exact playback cursor tracking for barge-in. */
export class Pcm24Player {
  private context: AudioContext | null = null;
  private sampleRate: number;
  private readonly createContext: (sampleRate: number) => AudioContext;
  private readonly onOutputLevel: ((level: number) => void) | undefined;
  private readonly activeSources = new Set<AudioBufferSourceNode>();
  private nextTime = 0;
  private utteranceStartCtxTime: number | null = null;
  private totalScheduledSec = 0;
  private closed = false;

  constructor({
    sampleRate = VOICE_CALL_OUTPUT_SAMPLE_RATE,
    createContext = (rate) => new AudioContext({ sampleRate: rate }),
    onOutputLevel,
  }: {
    sampleRate?: number | undefined;
    createContext?: ((sampleRate: number) => AudioContext) | undefined;
    onOutputLevel?: ((level: number) => void) | undefined;
  } = {}) {
    this.sampleRate = sampleRate;
    this.createContext = createContext;
    this.onOutputLevel = onOutputLevel;
  }

  /** Prime the AudioContext inside a user gesture so browser autoplay never blocks reply audio. */
  async prepare(sampleRate?: number): Promise<void> {
    if (this.closed) return;
    if (sampleRate && sampleRate > 0 && sampleRate !== this.sampleRate && !this.context) {
      this.sampleRate = sampleRate;
    }
    const ctx = this.ensureContext();
    if (ctx.state === "suspended") {
      await ctx.resume().catch(() => undefined);
    }
  }

  setSampleRate(sampleRate: number): void {
    if (sampleRate > 0 && sampleRate !== this.sampleRate) {
      this.sampleRate = sampleRate;
    }
  }

  private ensureContext(): AudioContext {
    if (!this.context) {
      this.context = this.createContext(this.sampleRate);
    }
    return this.context;
  }

  enqueue(pcmBuffer: ArrayBuffer): void {
    if (this.closed || pcmBuffer.byteLength < 2) return;
    const sampleCount = Math.floor(pcmBuffer.byteLength / 2);
    if (sampleCount === 0) return;

    const ctx = this.ensureContext();
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => undefined);
    }

    const pcm = new Int16Array(pcmBuffer, 0, sampleCount);
    const floats = new Float32Array(sampleCount);
    for (let i = 0; i < sampleCount; i += 1) {
      floats[i] = (pcm[i] ?? 0) / 32768;
    }
    this.onOutputLevel?.(loudness(floats));

    const buffer = ctx.createBuffer(1, sampleCount, this.sampleRate);
    buffer.copyToChannel(floats, 0);

    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);

    const now = ctx.currentTime;
    const startAt = Math.max(now + PLAYBACK_LEAD_SEC, this.nextTime);
    if (this.utteranceStartCtxTime === null) {
      this.utteranceStartCtxTime = startAt;
      this.totalScheduledSec = 0;
    }
    this.nextTime = startAt + buffer.duration;
    this.totalScheduledSec += buffer.duration;

    this.activeSources.add(source);
    source.onended = () => {
      this.activeSources.delete(source);
      if (this.activeSources.size === 0) {
        this.utteranceStartCtxTime = null;
        this.totalScheduledSec = 0;
        this.nextTime = 0;
        this.onOutputLevel?.(0);
      }
    };
    source.start(startAt);
  }

  isPlaying(): boolean {
    if (this.closed || !this.context || this.activeSources.size === 0) return false;
    return this.context.currentTime < this.nextTime;
  }

  /** Approximate milliseconds of the current assistant utterance already played to the speaker. */
  heardMs(): number {
    if (!this.context || this.utteranceStartCtxTime === null) return 0;
    const elapsedSec = Math.max(0, this.context.currentTime - this.utteranceStartCtxTime);
    const clampedSec = Math.min(this.totalScheduledSec, elapsedSec);
    return Math.max(0, Math.round(clampedSec * 1000));
  }

  /** Immediately stop all queued and playing audio chunks (used for barge-in and teardown). */
  stop(): void {
    for (const source of Array.from(this.activeSources)) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // Already ended.
      }
      try {
        source.disconnect();
      } catch {
        // Already disconnected.
      }
    }
    this.activeSources.clear();
    this.nextTime = 0;
    this.utteranceStartCtxTime = null;
    this.totalScheduledSec = 0;
    this.onOutputLevel?.(0);
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    this.stop();
    const ctx = this.context;
    this.context = null;
    void ctx?.close();
  }
}

class VoiceCallMicrophone {
  private closed = false;
  private muted = false;

  private constructor(
    private readonly context: AudioContext,
    private readonly stream: MediaStream,
    private readonly source: MediaStreamAudioSourceNode,
    private readonly capture: AudioWorkletNode,
    private readonly chunker: Pcm16Chunker,
    private readonly onFrameLevel: (level: number, durationMs: number) => void,
  ) {
    this.capture.port.onmessage = ({ data }: MessageEvent<CaptureMessage>) => {
      if (data.kind !== "audio" || this.closed) return;
      if (this.muted) {
        this.onFrameLevel(0, 0);
        return;
      }
      this.chunker.push(data.pcm);
      const durationMs = (data.pcm.length / VOICE_CALL_INPUT_SAMPLE_RATE) * 1000;
      this.onFrameLevel(loudness(data.pcm), durationMs);
    };
  }

  static async open(
    send: (pcm: ArrayBuffer) => void,
    onFrameLevel: (level: number, durationMs: number) => void,
    active: () => boolean,
  ): Promise<VoiceCallMicrophone> {
    const audioApi = (
      window as { atlas?: { audio?: { read: () => Promise<typeof DEFAULT_AUDIO> } } }
    ).atlas?.audio;
    const preferences = await (audioApi?.read().catch(() => DEFAULT_AUDIO) ??
      Promise.resolve(DEFAULT_AUDIO));
    const stream = await openMicrophone({
      order: recordingMicrophones({ preferences }),
      active,
    });
    let context: AudioContext | undefined;
    try {
      context = new AudioContext({ sampleRate: VOICE_CALL_INPUT_SAMPLE_RATE });
      if (context.state === "suspended") await context.resume();
      await context.audioWorklet.addModule(workletAssetUrl());
      const capture = new AudioWorkletNode(context, "pcm-capture");
      const chunker = new Pcm16Chunker(send);
      const source = context.createMediaStreamSource(stream);
      const instance = new VoiceCallMicrophone(
        context,
        stream,
        source,
        capture,
        chunker,
        onFrameLevel,
      );
      capture.port.postMessage({ kind: "start", takeId: "voice-call" });
      source.connect(capture);
      return instance;
    } catch (error) {
      for (const track of stream.getTracks()) track.stop();
      void context?.close();
      throw error;
    }
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    if (muted) this.onFrameLevel(0, 0);
  }

  close(): void {
    if (this.closed) return;
    this.closed = true;
    this.source.disconnect?.();
    this.capture.disconnect?.();
    for (const track of this.stream.getTracks()) track.stop();
    void this.context.close();
    this.onFrameLevel(0, 0);
  }
}

function openSocket(socket: WebSocket): Promise<WebSocket> {
  socket.binaryType = "arraybuffer";
  return new Promise((resolve, reject) => {
    let settled = false;
    const cancelTimeout = after(OPEN_TIMEOUT_MS, () => {
      if (settled) return;
      settled = true;
      socket.close();
      reject(new Error("Could not connect to live voice chat."));
    });
    socket.onopen = () => {
      if (settled) return;
      settled = true;
      cancelTimeout();
      resolve(socket);
    };
    socket.onerror = () => {
      if (settled) return;
      settled = true;
      cancelTimeout();
      reject(new Error("Could not connect to live voice chat."));
    };
  });
}

function sendJson(
  socket: WebSocket,
  frame:
    | VoiceCallStart
    | VoiceCallMute
    | VoiceCallBargeIn
    | VoiceCallText
    | VoiceCallUpdateSettings
    | VoiceCallEnd,
): void {
  if (socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(frame));
  }
}

/** Open a full-duplex live voice call session over `engine`'s /voice/call WebSocket. */
export async function startVoiceCallConnection(
  engine: EngineClient,
  options: VoiceCallConnectionOptions,
  onEvent: (event: VoiceCallClientEvent) => void = () => undefined,
): Promise<VoiceCallConnection> {
  const target = await engine.voiceCallSocket();
  if (!target) throw new Error("Voice chat is unavailable right now.");

  let closed = false;
  let started = false;
  let muted = false;
  let loudMs = 0;
  let lastOutputLevel = 0;
  let lastBargeInAt = 0;
  let endWaitCancel: Cancel | undefined;
  let resolveEnded: ((ended: VoiceCallEnded | null) => void) | null = null;
  let endedReceipt: VoiceCallEnded | null = null;

  const player = new Pcm24Player({
    sampleRate: VOICE_CALL_OUTPUT_SAMPLE_RATE,
    onOutputLevel: (level) => {
      lastOutputLevel = level;
      onEvent({ kind: "output_level", level });
    },
  });
  void player.prepare();

  let socketRef: WebSocket | null = null;

  const handleMicLevel = (level: number, durationMs: number) => {
    onEvent({ kind: "input_level", level });
    if (closed || muted || !started || !player.isPlaying()) {
      loudMs = 0;
      return;
    }
    const heardMs = player.heardMs();
    if (heardMs < BARGE_IN_GRACE_MS) {
      loudMs = 0;
      return;
    }
    const threshold = Math.max(BARGE_IN_BASE_THRESHOLD, lastOutputLevel * BARGE_IN_ECHO_RATIO);
    if (level >= threshold) {
      loudMs += durationMs;
      const now = Date.now();
      if (loudMs >= BARGE_IN_SUSTAINED_MS && now - lastBargeInAt >= BARGE_IN_COOLDOWN_MS) {
        lastBargeInAt = now;
        loudMs = 0;
        player.stop();
        if (socketRef) sendJson(socketRef, { type: "barge_in", heard_ms: heardMs });
      }
    } else {
      loudMs = 0;
    }
  };

  let mic: VoiceCallMicrophone;
  try {
    mic = await VoiceCallMicrophone.open(
      (pcm) => {
        if (!closed && started && !muted && socketRef && socketRef.readyState === WebSocket.OPEN) {
          socketRef.send(pcm);
        }
      },
      handleMicLevel,
      () => !closed,
    );
  } catch (error) {
    closed = true;
    player.close();
    throw error;
  }

  const resolvedSessionId = options.sessionId ?? (await options.resolveSessionId?.()) ?? null;
  if (!resolvedSessionId) {
    closed = true;
    mic.close();
    player.close();
    throw new Error("Could not open a chat session for voice chat.");
  }

  const rawSocket = new WebSocket(target.url, target.protocols);
  socketRef = rawSocket;
  let socket: WebSocket;
  try {
    socket = await openSocket(rawSocket);
  } catch (error) {
    closed = true;
    mic.close();
    player.close();
    rawSocket.close();
    throw error;
  }

  const cleanup = (notifyClose: boolean, closeReason?: string) => {
    if (closed) return;
    closed = true;
    endWaitCancel?.();
    endWaitCancel = undefined;
    mic.close();
    player.close();
    if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
      socket.close();
    }
    if (resolveEnded) {
      const done = resolveEnded;
      resolveEnded = null;
      done(endedReceipt);
    }
    if (notifyClose) onEvent({ kind: "close", reason: closeReason });
  };

  socket.onmessage = (event: MessageEvent) => {
    if (closed) return;
    if (event.data instanceof ArrayBuffer) {
      player.enqueue(event.data);
      return;
    }
    if (typeof Blob !== "undefined" && event.data instanceof Blob) {
      void event.data.arrayBuffer().then((buf) => {
        if (!closed) player.enqueue(buf);
      });
      return;
    }
    if (typeof event.data !== "string") return;
    const parsed = readJson(event.data);
    if (!isRecord(parsed) || typeof parsed.type !== "string") return;

    switch (parsed.type) {
      case "ready": {
        const ready = parseReady(parsed);
        if (typeof ready.sample_rate_out === "number" && ready.sample_rate_out > 0) {
          player.setSampleRate(ready.sample_rate_out);
        }
        onEvent({ kind: "ready", ready });
        break;
      }
      case "state": {
        const nextState = parseStateKind(parsed.state);
        if (nextState) onEvent({ kind: "state", state: nextState });
        break;
      }
      case "interrupted": {
        player.stop();
        onEvent({ kind: "interrupted", event: parseInterrupted(parsed) });
        break;
      }
      case "work": {
        const work = parseWork(parsed);
        if (work) onEvent({ kind: "work", work });
        break;
      }
      case "error": {
        onEvent({ kind: "error", error: parseError(parsed) });
        break;
      }
      case "ended": {
        endedReceipt = parseEnded(parsed);
        onEvent({ kind: "ended", ended: endedReceipt });
        cleanup(true);
        break;
      }
      default:
        break;
    }
  };

  socket.onclose = () => {
    cleanup(true);
  };

  socket.onerror = () => {
    cleanup(true, "Voice connection closed unexpectedly.");
  };

  const startFrame: VoiceCallStart = {
    type: "start",
    call_id: options.callId,
    session_id: resolvedSessionId,
    ...(options.voice ? { voice: options.voice } : {}),
    ...(typeof options.speed === "number" ? { speed: options.speed } : {}),
    ...(options.language ? { language: options.language } : {}),
    greet: options.greet ?? true,
  };
  sendJson(socket, startFrame);
  started = true;

  return {
    callId: options.callId,
    sessionId: resolvedSessionId,
    setMuted(nextMuted: boolean) {
      if (closed) return;
      muted = nextMuted;
      mic.setMuted(nextMuted);
      sendJson(socket, { type: "mute", muted: nextMuted });
    },
    updateSettings(patch: VoiceCallSettingsPatch) {
      if (closed) return;
      sendJson(socket, {
        type: "settings",
        ...(patch.voice !== undefined ? { voice: patch.voice } : {}),
        ...(patch.speed !== undefined ? { speed: patch.speed } : {}),
        ...(patch.language !== undefined ? { language: patch.language } : {}),
      });
    },
    sendText(text: string, asSpoken = false) {
      if (closed || !text.trim()) return;
      sendJson(socket, { type: "text", text, as_spoken: asSpoken });
    },
    end(): Promise<VoiceCallEnded | null> {
      if (closed) return Promise.resolve(endedReceipt);
      player.stop();
      mic.close();
      sendJson(socket, { type: "end" });
      return new Promise<VoiceCallEnded | null>((resolve) => {
        resolveEnded = resolve;
        endWaitCancel = after(END_WAIT_TIMEOUT_MS, () => {
          cleanup(true);
        });
      });
    },
    abort() {
      cleanup(true);
    },
  };
}
