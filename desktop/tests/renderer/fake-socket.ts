// One stand-in WebSocket the desktop opens to the fake engine: it opens, carries frames and closes
// a microtask later.
import type { ProfileEvent, RpcRequest, ServerFrame } from "../../src/contract/generated";
import type { Socket } from "../../src/shared/chat-socket";

/** What a socket tells the engine it belongs to: each request, and that it is gone; whether the
 * engine turns new sockets away, as a server that's down or refuses the token does; and what it
 * makes of each value as a frame goes on the wire (a `JSON.stringify` replacer). */
export interface SocketPeer {
  readonly refusing: boolean;
  /** While set, a new socket stays opening until it settles, as behind a slow network. */
  readonly opening?: Promise<void> | null;
  receive(socket: FakeSocket, request: RpcRequest): void;
  forget(socket: FakeSocket): void;
  readonly onTheWire?: (key: string, value: unknown) => unknown;
}

/**
 * One socket the desktop opened. Opens on the next microtask like a real one; frames the
 * engine sends arrive on the next microtask too, so a test lets them land inside `act`.
 */
export class FakeSocket extends EventTarget {
  declare addEventListener: EventTarget["addEventListener"] & Socket["addEventListener"];
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  readyState = FakeSocket.CONNECTING;
  readonly protocols: string[];

  constructor(
    readonly url: string,
    protocols: string | string[] | undefined,
    private readonly engine: SocketPeer,
  ) {
    super();
    this.protocols = protocols === undefined ? [] : [protocols].flat();
    const open = () => {
      if (this.readyState !== FakeSocket.CONNECTING) return;
      if (this.engine.refusing) return this.lose();
      this.readyState = FakeSocket.OPEN;
      this.dispatchEvent(new Event("open"));
    };
    const opening = engine.opening;
    if (opening) void opening.then(() => queueMicrotask(open));
    else queueMicrotask(open);
  }

  send(data: string): void {
    if (this.readyState !== FakeSocket.OPEN) throw new Error("send on a socket that isn't open");
    this.engine.receive(this, JSON.parse(data) as RpcRequest);
  }

  close(): void {
    this.lose();
  }

  /** Engine → desktop. */
  deliver(frame: ServerFrame): void {
    queueMicrotask(() => {
      if (this.readyState !== FakeSocket.OPEN) return;
      const data = JSON.stringify(frame, this.engine.onTheWire);
      this.dispatchEvent(new MessageEvent("message", { data }));
    });
  }

  /** The connection is gone, whoever ended it; `code` is the close code the engine gave when it
   * closed it (1000, 1001, 1012), none when the network lost it. */
  lose(code?: number): void {
    if (this.readyState === FakeSocket.CLOSED) return;
    this.readyState = FakeSocket.CLOSED;
    this.engine.forget(this);
    const closed = Object.assign(new Event("close"), code === undefined ? {} : { code });
    queueMicrotask(() => this.dispatchEvent(closed));
  }
}

/** A WebSocket class, constructed as the renderer constructs one. */
export type SocketClass = new (url: string, protocols?: string | string[]) => FakeSocket;

/** The WebSocket class the renderer constructs for `engine`: each socket joins its `sockets`, and
 * the engine's pages hear it `opened`. */
export function socketClassFor(
  engine: SocketPeer & { sockets: FakeSocket[]; pages: { opened(socket: FakeSocket): void } },
): SocketClass {
  return class extends FakeSocket {
    constructor(url: string, protocols?: string | string[]) {
      super(url, protocols, engine);
      engine.sockets.push(this);
      engine.pages.opened(this);
    }
  };
}

export function tellEach(sockets: readonly FakeSocket[], params: ProfileEvent): void {
  for (const socket of sockets) socket.deliver({ jsonrpc: "2.0", method: "event", params });
}
