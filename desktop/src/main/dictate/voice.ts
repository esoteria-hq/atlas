// One take's voice socket (atlas/api/voice_ws.py), /voice/dictate or /voice/compose: frames out,
// transcript events in.
import { clientProtocols } from "../../shared/client-version";
import type {
  DictateFrame,
  TakeOutcome,
  TranscriptFinal,
  TranscriptPartial,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { type Connection, socketUrl } from "../connection";
import type { OpenVoice, VoiceHandlers, VoiceTake } from "./take";

/** How long a released take waits for the server's final text. */
const FINAL_TEXT_MS = 4_000;

/** What main reads off the socket: the words so far, the final words (whatever take id the
 * server put beside them), or anything else, which fails the take with the code it carries. */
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
      setTimeout(() => reject(new Error("no final text in time")), FINAL_TEXT_MS);
      this.frame({ type: "stop" });
    });
  }

  cancel(): void {
    this.done = true;
    this.frame({ type: "cancel" });
    this.socket.close();
  }

  reportOutcome(outcome: TakeOutcome): void {
    this.done = true;
    this.frame({ type: "outcome", outcome });
  }

  private event(event: VoiceEvent): void {
    if (event.type === "transcript.partial") {
      this.handlers.onPartial(event.text);
    } else if (event.type === "transcript.final") {
      this.finalText = event.text;
      this.awaitingFinal?.resolve(event.text);
    } else {
      this.done = true;
      this.awaitingFinal?.reject(new Error(event.code));
      this.handlers.onFailure(event.code);
    }
  }

  private lost(): void {
    if (this.done || this.finalText !== undefined) return;
    this.done = true;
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

/** The event a frame is; null for a frame that isn't JSON, or a partial without words, which
 * leave the take going. An error in a code this app doesn't know fails the take with that code. */
function voiceEventOf(text: string): VoiceEvent | null {
  const event = readJson(text);
  if (event === undefined) return null;
  const fields: Record<string, unknown> = isRecord(event) ? event : {};
  const { type, code } = fields;
  const words = fields["text"];
  if (type === "transcript.partial")
    return typeof words === "string" ? { type, text: words } : null;
  if (type === "transcript.final" && typeof words === "string") return { type, text: words };
  return { type: "failure", code: typeof code === "string" ? code : "unreadable" };
}

/** Atlas isn't connected to a server: the take fails as soon as it begins. */
function failedTake(handlers: VoiceHandlers): VoiceTake {
  queueMicrotask(() => handlers.onFailure("not_connected"));
  return {
    sendAudio: () => undefined,
    stop: () => Promise.reject(new Error("not_connected")),
    cancel: () => undefined,
    reportOutcome: () => undefined,
  };
}
