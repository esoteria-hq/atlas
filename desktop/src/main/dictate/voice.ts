// One take's voice socket (atlas/api/voice_ws.py): frames out, transcript events in.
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
import type { OpenVoice, VoiceHandlers, VoiceTake } from "./take";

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

class SocketVoiceTake implements VoiceTake {
  private readonly socket: WebSocket;
  private readonly queued: (string | ArrayBuffer)[] = [];
  private awaitingFinal:
    { resolve: (text: string) => void; reject: (error: Error) => void } | undefined;
  private finalText: string | undefined;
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
    this.socket = new WebSocket(socketUrl(server, path), clientProtocols(server.token));
    this.socket.binaryType = "arraybuffer";
    this.socket.onopen = () => {
      for (const frame of this.queued.splice(0)) this.socket.send(frame);
    };
    this.socket.onmessage = (message) => {
      if (typeof message.data !== "string") return;
      const event = voiceEventOf(message.data);
      if (event) this.event(event);
    };
    this.socket.onclose = () => this.lost();
    this.socket.onerror = () => this.lost();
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
    if (this.socket.readyState === WebSocket.OPEN) this.socket.send(frame);
    else if (this.socket.readyState === WebSocket.CONNECTING) this.queued.push(frame);
  }
}

function voiceEventOf(text: string): VoiceEvent | null {
  const event = readJson(text);
  if (event === undefined) return null;
  const fields: Record<string, unknown> = isRecord(event) ? event : {};
  const { type, code } = fields;
  const words = fields["text"];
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
