// One stream of the Mac's tunnel: a TCP connection from this Mac to a public site on a web port,
// carried as tunnel frames (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).
// The host is resolved once, the stream refused unless every address it resolves to is public,
// and each resolved address tried in order, never resolving again. Each direction sends only
// within the other end's credit: what the site sends waits (its socket paused) for the cloud
// computer's grants, and the Mac grants back what it has written to the site. A stream nothing
// crosses for IDLE_MS is closed.
import type { Socket } from "node:net";
import { type Frame, INITIAL_CREDIT, MAX_DATA, type Reason } from "./frames";
import { isPublicAddress } from "./public-address";

const WEB_PORTS = new Set([80, 443]);

/** How long a stream may carry no bytes either way before it is closed: Chrome's own limit for
 * keeping a used connection idle, so nothing a page still wants is cut. */
export const IDLE_MS = 5 * 60_000;

export interface SitePorts {
  /** Every address `host` resolves to on this Mac; rejects when it resolves to none. */
  resolve(host: string): Promise<string[]>;
  /** A TCP connection to exactly `address` on `port`, allowed to half-close. */
  connect(address: string, port: number): Socket;
}

/** The tunnel as one stream sees it. */
export interface StreamLine {
  say(frame: Frame): void;
  /** `stream` is over: the tunnel forgets it. */
  finished(stream: SiteStream): void;
}

/** A frame the cloud computer sends on a stream already open. */
export type StreamFrame = Exclude<Frame, { type: "ping" | "pong" | "open" }>;

export class SiteStream {
  private socket: Socket | null = null;
  private opened = false;
  private over = false;
  /** What this Mac may still send before the cloud computer grants more. */
  private credit = INITIAL_CREDIT;
  /** What the cloud computer may still send before this Mac grants more. */
  private window = INITIAL_CREDIT;
  /** The site's bytes waiting for credit. */
  private readonly waiting: Uint8Array[] = [];
  private siteEnded = false;
  private ourClose = false;
  private theirClose = false;
  private idle: ReturnType<typeof setTimeout> | undefined;

  constructor(
    readonly id: number,
    private readonly ports: SitePorts,
    private readonly line: StreamLine,
  ) {
    this.crossed();
  }

  /** Opens the stream to `host` on `port`, answering `opened` or the reason it couldn't. */
  async open(host: string, port: number): Promise<void> {
    if (!WEB_PORTS.has(port)) return this.fail("refused_port");
    let addresses: string[];
    try {
      addresses = await this.ports.resolve(host);
    } catch {
      addresses = [];
    }
    if (this.over) return;
    if (addresses.length === 0) return this.fail("resolve_failed");
    if (!addresses.every(isPublicAddress)) return this.fail("refused_address");
    this.connect(addresses, port, 0);
  }

  /** One frame from the cloud computer on this stream. */
  heard(frame: StreamFrame): void {
    switch (frame.type) {
      case "data":
        return this.write(frame.data);
      case "close":
        if (!this.opened || this.theirClose) return this.fail("protocol_error");
        this.theirClose = true;
        this.socket?.end();
        return;
      case "credit":
        this.credit += frame.bytes;
        return this.flush();
      case "error":
        return this.forget();
      case "opened":
        return this.fail("protocol_error");
    }
  }

  /** The stream ends here without a word: its connection closes. */
  forget(): void {
    this.finish();
    this.socket?.destroy();
  }

  private fail(reason: Reason): void {
    this.forget();
    this.line.say({ type: "error", stream: this.id, reason });
  }

  private finish(): void {
    if (!this.over) this.line.finished(this);
    this.over = true;
    clearTimeout(this.idle);
  }

  /** Connects to `addresses[next]`, falling to the next address while none has connected. */
  private connect(addresses: string[], port: number, next: number): void {
    const socket = this.ports.connect(addresses[next] ?? "", port);
    this.socket = socket;
    socket.on("connect", () => {
      this.opened = true;
      this.line.say({ type: "opened", stream: this.id });
    });
    socket.on("data", (chunk: Buffer) => {
      this.waiting.push(new Uint8Array(chunk.buffer, chunk.byteOffset, chunk.byteLength));
      this.flush();
    });
    socket.on("end", () => {
      this.siteEnded = true;
      this.flush();
    });
    socket.on("error", () => undefined);
    socket.on("close", () => {
      if (this.over || this.socket !== socket) return;
      if (!this.opened && next + 1 < addresses.length) {
        return this.connect(addresses, port, next + 1);
      }
      // Both ways closed in order is the stream finishing; anything else broke it.
      if (this.siteEnded && this.theirClose) {
        if (this.ourClose) this.finish();
        return;
      }
      this.socket = null;
      this.fail(this.opened ? "connection_lost" : "connect_failed");
    });
  }

  private write(data: Uint8Array): void {
    const socket = this.socket;
    if (!this.opened || this.theirClose || !socket) return this.fail("protocol_error");
    if (data.length > this.window) return this.fail("credit_exceeded");
    this.window -= data.length;
    this.crossed();
    const written = data.length;
    // Copied: the frame's bytes are a view into the message, which isn't kept.
    socket.write(Uint8Array.from(data), () => {
      if (this.over || written === 0) return;
      this.window += written;
      this.line.say({ type: "credit", stream: this.id, bytes: written });
    });
  }

  private flush(): void {
    for (let next = this.waiting[0]; next && this.credit > 0; next = this.waiting[0]) {
      const piece = next.subarray(0, Math.min(this.credit, MAX_DATA));
      this.credit -= piece.length;
      if (piece.length === next.length) this.waiting.shift();
      else this.waiting[0] = next.subarray(piece.length);
      this.crossed();
      this.line.say({ type: "data", stream: this.id, data: piece });
    }
    if (this.waiting.length) {
      this.socket?.pause();
      return;
    }
    if (this.siteEnded && !this.ourClose) {
      this.ourClose = true;
      this.line.say({ type: "close", stream: this.id });
      // Finished both ways; its socket closes once what it still writes to the site is written.
      if (this.theirClose) this.finish();
    } else if (!this.siteEnded) this.socket?.resume();
  }

  /** Bytes crossed the stream: its idle time starts again. */
  private crossed(): void {
    clearTimeout(this.idle);
    this.idle = setTimeout(() => {
      if (!this.over) this.fail("idle_timeout");
    }, IDLE_MS);
  }
}
