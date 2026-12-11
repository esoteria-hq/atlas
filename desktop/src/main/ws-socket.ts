// Main-process WebSocket helpers using `ws` with RFC 7692 permessage-deflate enabled.
import WsWebSocket, { type RawData } from "ws";
import type { Socket } from "../shared/chat-socket";
import type { LineSocket, SocketEvents } from "./device/line";
import { mainWebSocketAgent } from "./network";

function textOf(data: RawData): string {
  if (typeof data === "string") return data;
  if (Buffer.isBuffer(data)) return data.toString("utf8");
  if (Array.isArray(data)) return Buffer.concat(data).toString("utf8");
  return Buffer.from(data).toString("utf8");
}

function closeQuietly(ws: WsWebSocket): void {
  if (ws.readyState === WsWebSocket.CONNECTING) ws.terminate();
  else if (ws.readyState === WsWebSocket.OPEN) ws.close();
}

/** Adapter over `ws` implementing EngineClient's `Socket` with `perMessageDeflate: true`. */
class DeflatedSocket implements Socket {
  private readonly ws: WsWebSocket;

  constructor(url: string, protocols: string[]) {
    const agent = mainWebSocketAgent();
    this.ws = new WsWebSocket(url, protocols, {
      perMessageDeflate: true,
      ...(agent ? { agent } : {}),
    });
    // Suppress EventEmitter uncaught errors; `ws` always emits "close" after "error".
    this.ws.on("error", () => undefined);
  }

  send(data: string): void {
    this.ws.send(data);
  }

  close(): void {
    closeQuietly(this.ws);
  }

  addEventListener(type: "open", listener: () => void): void;
  addEventListener(type: "message", listener: (event: { data: unknown }) => void): void;
  addEventListener(type: "close", listener: (event: { code?: number }) => void): void;
  addEventListener(
    type: "open" | "message" | "close",
    listener:
      (() => void) | ((event: { data: unknown }) => void) | ((event: { code?: number }) => void),
  ): void {
    if (type === "open") {
      this.ws.on("open", () => listener({ data: undefined }));
    } else if (type === "message") {
      this.ws.on("message", (data, isBinary) => {
        if (!isBinary) listener({ data: textOf(data) });
      });
    } else {
      this.ws.on("close", (code) => listener({ data: undefined, code }));
    }
  }
}

/** Opens a JSON/text main-process WebSocket for `EngineClient` with `perMessageDeflate: true`. */
export function openDeflatedSocket(url: string, protocols: string[]): Socket {
  return new DeflatedSocket(url, protocols);
}

/** Opens the `/device` main-process WebSocket with `perMessageDeflate: true`. */
export function openDeflatedLineSocket(
  url: string,
  protocols: string[],
  events: SocketEvents,
): LineSocket {
  const agent = mainWebSocketAgent();
  const ws = new WsWebSocket(url, protocols, {
    perMessageDeflate: true,
    ...(agent ? { agent } : {}),
  });
  ws.on("open", () => events.open());
  ws.on("message", (data, isBinary) => {
    if (!isBinary) events.message(textOf(data));
  });
  // Suppress EventEmitter uncaught errors; `ws` always emits "close" after "error".
  ws.on("error", () => undefined);
  ws.on("close", () => events.closed());
  return { send: (text) => ws.send(text), close: () => closeQuietly(ws) };
}
