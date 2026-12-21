// One take's voice socket (atlas/api/voice_ws.py): frames out, transcript events in.
import WsWebSocket, { type RawData } from "ws";
import { clientProtocols } from "../../shared/client-version";
import {
  type DictateFrame,
  FINAL_TEXT_WITHIN_MS,
  type TakeOutcome,
  type TranscriptFinal,
  type TranscriptPartial,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { type Connection, socketUrl } from "../connection";
import { mainWebSocketAgent } from "../network";
import type { OpenVoice, VoiceHandlers, VoiceTake } from "./take";

interface VoiceSocket {
  readonly readyState: number;
  send(frame: string | ArrayBuffer): void;
  close(): void;
}

function textOf(data: RawData): string {
  if (typeof data === "string") return data;
  if (Buffer.isBuffer(data)) return data.toString("utf8");
  if (Array.isArray(data)) return Buffer.concat(data).toString("utf8");
  return Buffer.from(data).toString("utf8");
}

function openVoiceSocket(
  url: string,
  protocols: string[],
  handlers: { onOpen(): void; onText(text: string): void; onLost(): void },
): VoiceSocket {
  const agent = mainWebSocketAgent();
  if (agent) {
    const ws = new WsWebSocket(url, protocols, { agent });
    ws.binaryType = "arraybuffer";
    ws.on("open", handlers.onOpen);
    ws.on("message", (data, isBinary) => {
      if (!isBinary) handlers.onText(textOf(data));
    });
    ws.on("close", handlers.onLost);
    ws.on("error", handlers.onLost);
    return {
      get readyState() {
        return ws.readyState;
      },
      send: (frame) => ws.send(frame),
      close: () => {
        if (ws.readyState === WsWebSocket.CONNECTING) ws.terminate();
        else if (ws.readyState === WsWebSocket.OPEN) ws.close();
      },
    };
  }
  const socket = new WebSocket(url, protocols);
  socket.binaryType = "arraybuffer";
  socket.onopen = handlers.onOpen;
  socket.onmessage = (message) => {
    if (typeof message.data === "string") handlers.onText(message.data);
  };
  socket.onclose = handlers.onLost;
  socket.onerror = handlers.onLost;
  return socket;
}

type VoiceEvent =
  TranscriptPartial | Pick<TranscriptFinal, "type" | "text"> | { type: "failure"; code: string };

export function voiceOpener(
  connection: () => Connection | null,
  path: "/voice/dictate" | "/voice/compose" = "/voice/dictate",
): OpenVoice {
  return (start, handlers) => {
    const server = connection();
    if (!server) return failedTake(handlers);
    return new SocketVoiceTake(server, path, start, handlers);
  };
}

const CONNECT_TIMEOUT_MS = 5_000;

class SocketVoiceTake implements VoiceTake {
  private readonly socket: VoiceSocket;
  private readonly queued: (string | ArrayBuffer)[] = [];
  private awaitingFinal:
    { resolve: (text: string) => void; reject: (error: Error) => void } | undefined;
  private finalText: string | undefined;
  /** Gives up on a stalled handshake before the user finishes speaking. */
  private connectDue: ReturnType<typeof setTimeout> | undefined;
  /** Gives up on the final text: restarted by each word of progress the engine sends meanwhile. */
  private finalDue: ReturnType<typeof setTimeout> | undefined;
  private done = false;

  constructor(
    server: Connection,
    path: string,
    start: { takeId: string; app: string | null },
    private readonly handlers: VoiceHandlers,
  ) {
    // Browser-style sockets can't send headers, so the token rides as a subprotocol.
    this.socket = openVoiceSocket(socketUrl(server, path), clientProtocols(server.token), {
      onOpen: () => {
        clearTimeout(this.connectDue);
        for (const frame of this.queued.splice(0)) this.socket.send(frame);
      },
      onText: (text) => {
        const event = voiceEventOf(text);
        if (event) this.event(event);
      },
      onLost: () => this.lost(),
    });
    if (this.socket.readyState === WsWebSocket.CONNECTING) {
      this.connectDue = setTimeout(() => {
        if (this.done || this.socket.readyState !== WsWebSocket.CONNECTING) return;
        this.socket.close();
        this.lost();
      }, CONNECT_TIMEOUT_MS);
    }
    this.frame({ type: "start", take_id: start.takeId, app: start.app });
  }

  sendAudio(pcm: ArrayBuffer): void {
    this.send(pcm);
  }

  stop(): Promise<string> {
    if (this.finalText !== undefined) return Promise.resolve(this.finalText);
    return new Promise<string>((resolve, reject) => {
      this.awaitingFinal = { resolve, reject };
      this.waitForFinal();
      this.frame({ type: "stop" });
    });
  }

  cancel(): void {
    this.done = true;
    clearTimeout(this.connectDue);
    clearTimeout(this.finalDue);
    this.awaitingFinal?.reject(new Error("cancelled"));
    this.frame({ type: "cancel" });
    this.socket.close();
  }

  reportOutcome(outcome: TakeOutcome): void {
    this.done = true;
    this.frame({ type: "outcome", outcome });
  }

  /** The engine says each part it hears, so a long take (a Retry) waits per part, not in all. */
  private waitForFinal(): void {
    clearTimeout(this.finalDue);
    this.finalDue = setTimeout(() => {
      this.done = true;
      this.awaitingFinal?.reject(new Error("no final text in time"));
      this.handlers.onFailure("stt_unavailable");
      this.socket.close();
    }, FINAL_TEXT_WITHIN_MS);
  }

  private event(event: VoiceEvent): void {
    clearTimeout(this.connectDue);
    if (this.awaitingFinal && event.type === "transcript.partial") this.waitForFinal();
    if (event.type === "transcript.partial") {
      if (typeof event.heard_ms === "number" && !event.text)
        this.handlers.onHeard?.(event.heard_ms, event.voice_checked === true);
      else this.handlers.onPartial(event.text);
    } else if (event.type === "transcript.final") {
      clearTimeout(this.finalDue);
      this.finalText = event.text;
      this.awaitingFinal?.resolve(event.text);
    } else {
      clearTimeout(this.finalDue);
      this.done = true;
      this.awaitingFinal?.reject(new Error(event.code));
      this.handlers.onFailure(event.code);
    }
  }

  private lost(): void {
    clearTimeout(this.connectDue);
    if (this.done || this.finalText !== undefined) return;
    this.done = true;
    clearTimeout(this.finalDue);
    this.awaitingFinal?.reject(new Error("disconnected"));
    this.handlers.onFailure("disconnected");
  }

  private frame(frame: DictateFrame): void {
    this.send(JSON.stringify(frame));
  }

  private send(frame: string | ArrayBuffer): void {
    if (this.socket.readyState === WsWebSocket.OPEN) this.socket.send(frame);
    else if (this.socket.readyState === WsWebSocket.CONNECTING) this.queued.push(frame);
  }
}

function voiceEventOf(text: string): VoiceEvent | null {
  const event = readJson(text);
  if (event === undefined) return null;
  const fields: Record<string, unknown> = isRecord(event) ? event : {};
  const { type, code } = fields;
  const words = fields["text"];
  if (type === "status") return null;
  if (type === "transcript.partial") {
    const heard = fields["heard_ms"];
    if (typeof words !== "string") return null;
    if (typeof heard !== "number") return { type, text: words };
    return fields["voice_checked"] === true
      ? { type, text: words, heard_ms: heard, voice_checked: true }
      : { type, text: words, heard_ms: heard };
  }
  if (type === "transcript.final" && typeof words === "string") return { type, text: words };
  return { type: "failure", code: typeof code === "string" ? code : "unreadable" };
}

function failedTake(handlers: VoiceHandlers): VoiceTake {
  queueMicrotask(() => handlers.onFailure("not_connected"));
  return {
    sendAudio: () => undefined,
    stop: () => Promise.reject(new Error("not_connected")),
    cancel: () => undefined,
    reportOutcome: () => undefined,
  };
}
