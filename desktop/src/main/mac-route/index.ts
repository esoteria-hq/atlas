// Routing the cloud computer's browsing through this Mac, wired to Electron: the switch the
// window reads and flips through `window.atlas.mac` (on a Mac alone), stored with this Device, and
// the traffic line on Node's own WebSocket, resolver and TCP sockets in main.
import { lookup } from "node:dns/promises";
import { connect } from "node:net";
import { answer } from "../answer";
import { macEdge } from "../../preload/edges/mac";
import { readConnection } from "../connection";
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

/** A real binary WebSocket behind the traffic line's port. */
function trafficSocket(url: string, protocols: string[], events: TrafficEvents): TrafficSocket {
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
