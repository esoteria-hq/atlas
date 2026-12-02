// The Mac route's tunnel frames: their one binary layout, encoded and decoded. The layout is in
// docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md and pinned by
// cloud_computer/tests/tunnel_frames.json, which the cloud computer's codec
// (cloud_computer/cloud_computer/tunnel_frames.py) passes too. Every frame is a one-byte type and
// a four-byte big-endian stream id, then that type's fields.

/** The most bytes one `data` frame carries. */
export const MAX_DATA = 64 * 1024;

/** The `data` bytes each end may send on a new stream before the other grants `credit`. */
export const INITIAL_CREDIT = 256 * 1024;

const MAX_HOST = 253;
const MAX_UINT32 = 0xffff_ffff;

/** Every reason an `error` frame can give, in code order from 1; codes are never reused. */
export const REASONS = [
  "refused_port",
  "refused_address",
  "resolve_failed",
  "connect_failed",
  "too_many_streams",
  "idle_timeout",
  "connection_lost",
  "credit_exceeded",
  "protocol_error",
] as const;

export type Reason = (typeof REASONS)[number];

/**
 * `open` asks the Mac to connect a stream to a host (a DNS name or a bare IP literal) and port;
 * `opened` says it did; `data` is at most MAX_DATA bytes against the sender's credit; `close`
 * says the sender sends no more (a stream ends once both ends have closed); `error` ends it at
 * once both ways; `credit` lets the other end send that many more bytes; `ping` asks for a
 * `pong` with the same nonce.
 */
export type Frame =
  | { type: "open"; stream: number; host: string; port: number }
  | { type: "opened"; stream: number }
  | { type: "data"; stream: number; data: Uint8Array }
  | { type: "close"; stream: number }
  | { type: "error"; stream: number; reason: Reason }
  | { type: "credit"; stream: number; bytes: number }
  | { type: "ping"; nonce: number }
  | { type: "pong"; nonce: number };

/** Bytes that aren't a frame, or a frame the layout can't carry. */
export class FrameRefused extends Error {}

const KINDS = ["open", "opened", "data", "close", "error", "credit", "ping", "pong"] as const;
const HEADER = 5;
// DNS names and bare IP literals; nothing that could be read as anything else.
const HOST = new RegExp(`^[A-Za-z0-9._:-]{1,${MAX_HOST}}$`);

/** The frame's bytes; throws FrameRefused for a field the layout can't carry. */
export function encode(frame: Frame): Uint8Array {
  switch (frame.type) {
    case "open": {
      if (!HOST.test(frame.host) || !inRange(frame.port, 1, 0xffff)) {
        throw new FrameRefused("open needs a plain host of 1-253 characters and a port");
      }
      const out = framed(frame, 3 + frame.host.length);
      new DataView(out.buffer).setUint16(HEADER, frame.port);
      out[HEADER + 2] = frame.host.length;
      out.set(new TextEncoder().encode(frame.host), HEADER + 3);
      return out;
    }
    case "opened":
    case "close":
      return framed(frame, 0);
    case "data": {
      if (frame.data.length > MAX_DATA)
        throw new FrameRefused(`data carries at most ${MAX_DATA} bytes`);
      const out = framed(frame, frame.data.length);
      out.set(frame.data, HEADER);
      return out;
    }
    case "error": {
      const code = REASONS.indexOf(frame.reason) + 1;
      if (code === 0) throw new FrameRefused(`no such reason: ${String(frame.reason)}`);
      const out = framed(frame, 1);
      out[HEADER] = code;
      return out;
    }
    case "credit": {
      if (!inRange(frame.bytes, 1, MAX_UINT32))
        throw new FrameRefused("credit grants 1 to 2^32-1 bytes");
      const out = framed(frame, 4);
      new DataView(out.buffer).setUint32(HEADER, frame.bytes);
      return out;
    }
    case "ping":
    case "pong": {
      if (!inRange(frame.nonce, 0, MAX_UINT32)) throw new FrameRefused("a nonce is 32 bits");
      const out = framed(frame, 4);
      new DataView(out.buffer).setUint32(HEADER, frame.nonce);
      return out;
    }
  }
}

/**
 * The one frame `raw` holds, whole; throws FrameRefused if it holds anything else. A `data`
 * frame's bytes are a view into `raw`, not a copy.
 */
export function decode(raw: Uint8Array): Frame {
  if (raw.length < HEADER) throw new FrameRefused("shorter than a frame header");
  const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const code = view.getUint8(0);
  const type = KINDS[code - 1];
  const stream = view.getUint32(1);
  const body = raw.subarray(HEADER);
  if (type === "ping" || type === "pong") {
    if (stream !== 0 || body.length !== 4) {
      throw new FrameRefused("ping and pong are stream 0 and a 32-bit nonce");
    }
    return { type, nonce: view.getUint32(HEADER) };
  }
  if (stream === 0) throw new FrameRefused("stream 0 carries only ping and pong");
  switch (type) {
    case "open":
      return decodeOpen(stream, body);
    case "opened":
    case "close":
      if (body.length !== 0) throw new FrameRefused("this frame carries nothing after its header");
      return { type, stream };
    case "data":
      if (body.length > MAX_DATA) throw new FrameRefused(`data carries at most ${MAX_DATA} bytes`);
      return { type, stream, data: body };
    case "error": {
      const reason = body.length === 1 ? REASONS[view.getUint8(HEADER) - 1] : undefined;
      if (reason === undefined) throw new FrameRefused("error needs one known reason");
      return { type, stream, reason };
    }
    case "credit": {
      const bytes = body.length === 4 ? view.getUint32(HEADER) : 0;
      if (bytes === 0) throw new FrameRefused("credit needs a byte count of at least one");
      return { type, stream, bytes };
    }
    case undefined:
      throw new FrameRefused(`no such frame type: ${code}`);
    default: {
      const _exhaustive: never = type;
      return _exhaustive;
    }
  }
}

function decodeOpen(stream: number, body: Uint8Array): Frame {
  if (body.length < 3) throw new FrameRefused("open needs a port and a host");
  const view = new DataView(body.buffer, body.byteOffset, body.byteLength);
  const port = view.getUint16(0);
  const host = new TextDecoder().decode(body.subarray(3));
  if (body.length - 3 !== view.getUint8(2) || port === 0 || !HOST.test(host)) {
    throw new FrameRefused("open needs a plain host of 1-253 characters and a port");
  }
  return { type: "open", stream, host, port };
}

/** A frame's header, then room for `size` bytes of its fields. */
function framed(frame: Frame, size: number): Uint8Array {
  const stream = "stream" in frame ? frame.stream : 0;
  if ("stream" in frame && !inRange(stream, 1, MAX_UINT32)) {
    throw new FrameRefused("a stream id is 1 to 2^32-1");
  }
  const out = new Uint8Array(HEADER + size);
  out[0] = KINDS.indexOf(frame.type) + 1;
  new DataView(out.buffer).setUint32(1, stream);
  return out;
}

function inRange(value: number, low: number, high: number): boolean {
  return Number.isInteger(value) && value >= low && value <= high;
}
