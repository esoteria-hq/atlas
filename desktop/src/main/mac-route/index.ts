// Routing the cloud computer's browsing through this Mac, wired to Electron and Node's own
// WebSocket, resolver and TCP sockets.
import { lookup } from "node:dns/promises";
import { connect } from "node:net";
import WsWebSocket, { type RawData } from "ws";
import { answer } from "../answer";
import { macEdge } from "../../preload/edges/mac";
import { readConnection } from "../connection";
import { mainWebSocketAgent } from "../network";
import { type MacRoute, routeThroughThisMac, type TrafficEvents, type TrafficSocket } from "./line";

interface StoredSwitch {
  read(): boolean;
  write(on: boolean): void;
}

/** The switch and its line; null off a Mac, where the window shows no switch. */
export function startMacRoute(stored: StoredSwitch): MacRoute | null {
  if (process.platform !== "darwin") {
    answer(macEdge, {
      route: () => null,
      switchRoute: () => null,
    });
    return null;
  }
  const route = routeThroughThisMac({
    connection: readConnection,
    open: trafficSocket,
    read: stored.read,
    write: stored.write,
    resolve: async (host) =>
      (await lookup(host, { all: true, verbatim: true })).map((found) => found.address),
    connect: (address, port) => connect({ host: address, port, allowHalfOpen: true }),
  });
  answer(macEdge, {
    route: () => route.on(),
    switchRoute: (_event, on: boolean) => route.switchTo(on === true),
  });
  return route;
}

function bytesOf(data: RawData): Uint8Array {
  if (Buffer.isBuffer(data)) return new Uint8Array(data.buffer, data.byteOffset, data.byteLength);
  if (Array.isArray(data)) return new Uint8Array(Buffer.concat(data));
  return new Uint8Array(data);
}

function trafficSocket(url: string, protocols: string[], events: TrafficEvents): TrafficSocket {
  const agent = mainWebSocketAgent();
  if (agent) {
    const socket = new WsWebSocket(url, protocols, { agent });
    socket.binaryType = "arraybuffer";
    socket.on("open", () => events.open());
    socket.on("message", (data, isBinary) => {
      events.message(isBinary ? bytesOf(data) : new Uint8Array());
    });
    socket.on("error", () => undefined);
    socket.on("close", (code) => events.closed(code));
    return {
      send: (data) => socket.send(data),
      close: (code, reason) => {
        if (socket.readyState === WsWebSocket.CONNECTING) socket.terminate();
        else if (socket.readyState === WsWebSocket.OPEN) socket.close(code, reason);
      },
    };
  }
  const socket = new WebSocket(url, protocols);
  socket.binaryType = "arraybuffer";
  socket.onopen = () => events.open();
  socket.onmessage = (message) => {
    // A text message is never a frame; an empty one is refused as one.
    events.message(
      message.data instanceof ArrayBuffer ? new Uint8Array(message.data) : new Uint8Array(),
    );
  };
  socket.onclose = (closed) => events.closed(closed.code);
  return {
    send: (data) => socket.send(data),
    close: (code, reason) => socket.close(code, reason),
  };
}
