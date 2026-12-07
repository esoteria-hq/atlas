// The Mac's end of the tunnel: each stream the cloud computer opens becomes a TCP connection from
// this Mac to a public site (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).
import { decode, encode, type Frame } from "./frames";
import { SiteStream, type SitePorts, type StreamFrame } from "./site-stream";

export { IDLE_MS, type SitePorts } from "./site-stream";

/** The most streams this Mac carries at once: Chrome keeps at most 32 connections to one proxy, so
 * this carries four of its browsers at full stretch, far inside a Mac app's file handles. */
export const MAX_STREAMS = 128;

export interface RouteStreams {
  /** One message from the tunnel; throws FrameRefused (frames.ts) when it isn't a frame,
   * which ends the tunnel. */
  received(raw: Uint8Array): void;
  /** The tunnel is gone: every stream's connection closes. */
  end(): void;
}

export function carryStreams(ports: SitePorts, send: (frame: Uint8Array) => void): RouteStreams {
  const streams = new Map<number, SiteStream>();
  let highest = 0;
  let ended = false;
  const line = {
    say: (frame: Frame) => {
      if (!ended) send(encode(frame));
    },
    finished: (stream: SiteStream) => {
      streams.delete(stream.id);
    },
  };

  const open = (id: number, host: string, port: number) => {
    if (id <= highest) return line.say({ type: "error", stream: id, reason: "protocol_error" });
    highest = id;
    if (streams.size >= MAX_STREAMS) {
      return line.say({ type: "error", stream: id, reason: "too_many_streams" });
    }
    const stream = new SiteStream(id, ports, line);
    streams.set(id, stream);
    void stream.open(host, port);
  };

  const heard = (frame: StreamFrame) => {
    const stream = streams.get(frame.stream);
    if (stream) return stream.heard(frame);
    // A frame for a stream this end already finished crossed with its end; an unknown one is
    // the cloud computer's mistake.
    if (frame.stream > highest) {
      line.say({ type: "error", stream: frame.stream, reason: "protocol_error" });
    }
  };

  return {
    received: (raw) => {
      const frame = decode(raw);
      switch (frame.type) {
        case "ping":
          return line.say({ type: "pong", nonce: frame.nonce });
        case "pong":
          return;
        case "open":
          return open(frame.stream, frame.host, frame.port);
        case "opened":
        case "data":
        case "close":
        case "error":
        case "credit":
          return heard(frame);
      }
    },
    end: () => {
      ended = true;
      for (const stream of streams.values()) stream.forget();
    },
  };
}
