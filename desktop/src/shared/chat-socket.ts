// The chat socket's lifecycle, declared once (docs/adr/2026-11-10-every-lifecycle-is-declared-once.md):
// every state the engine client's connection can be in, the moves between them, and what each
// says to its listeners. How long it waits before dialling again is the rule every line to Atlas
// keeps (redial.ts); a socket silent for 60 s is dropped (Grok Bot's stall watchdog).
import { CLOSED_BY_THE_ENGINE } from "./redial";

/** What the connection says it is: `not-set-up`, main has no server for Atlas (no client.json)
 * and the client keeps asking; `closed`, before `start()` and after `close()`. */
export const CONNECTION_STATES = [
  "connecting",
  "open",
  "reconnecting",
  "not-set-up",
  "closed",
] as const;
export type ConnectionState = (typeof CONNECTION_STATES)[number];

/** Whether a value another process sent is a socket's state. */
export function isConnectionState(value: unknown): value is ConnectionState {
  return CONNECTION_STATES.some((state) => state === value);
}

type Timer = ReturnType<typeof setTimeout>;

/** Since the last `start()`: whether the socket was ever open (it then says `reconnecting`, not
 * `connecting`), and how many tries in a row failed since it was last open. */
interface Tries {
  reconnect: boolean;
  failures: number;
}

/** The engine's socket, as much of a browser WebSocket as the client uses. */
export type Socket = Pick<WebSocket, "send" | "close" | "addEventListener">;

/**
 * Where the connection stands. `unstarted`: made to connect, before `start()` (it says
 * `connecting`, as it will once started; a request made now is refused at once, since only a
 * start holds one for its first socket); `stopped`: after `close()`.
 * `asking`: asking for the engine's address (`says` keeps what it said
 * before, so a client still not set up doesn't flicker to `connecting` while it asks again);
 * `dialling`: a socket on its way, given up on after `CONNECT_TIMEOUT_MS`; `open`: pinging every
 * `HEARTBEAT_INTERVAL_MS`, heard from at `heardAt`, last pinged at `pingedAt`; `waiting`: the
 * wait before the next dial.
 */
export type Link =
  | { kind: "unstarted" }
  | { kind: "stopped" }
  | ({ kind: "asking"; says: ConnectionState } & Tries)
  | ({ kind: "not-set-up"; retry: Timer } & Tries)
  | ({ kind: "dialling"; socket: Socket; giveUp: Timer } & Tries)
  | {
      kind: "open";
      socket: Socket;
      beat: ReturnType<typeof setInterval>;
      heardAt: number;
      pingedAt: number;
    }
  | ({ kind: "waiting"; retry: Timer } & Tries);

export type LinkKind = Link["kind"];

/** Every move the connection may make; `move` refuses any other as the caller's mistake. A
 * `waiting` link moves to `waiting` when the network returns and its wait is cut short, and to
 * `asking` at once when a check finds it waiting; an `open` one moves to `asking` at once when a
 * check finds its socket hung (`EngineClient.checkNow`). */
export const MOVES: { readonly [K in LinkKind]: readonly LinkKind[] } = {
  unstarted: ["asking", "stopped"],
  stopped: ["asking"],
  asking: ["dialling", "not-set-up", "waiting", "stopped"],
  "not-set-up": ["asking", "stopped"],
  dialling: ["open", "waiting", "stopped"],
  open: ["waiting", "asking", "stopped"],
  waiting: ["asking", "waiting", "stopped"],
};

/** What a link says to whoever listens to the connection. */
export function says(link: Link): ConnectionState {
  switch (link.kind) {
    case "unstarted":
      return "connecting";
    case "stopped":
      return "closed";
    case "open":
      return "open";
    case "not-set-up":
      return "not-set-up";
    case "asking":
      return link.says;
    case "dialling":
    case "waiting":
      return link.reconnect ? "reconnecting" : "connecting";
    default: {
      const _exhaustive: never = link;
      return _exhaustive;
    }
  }
}

/** A link's timers and socket, let go when it moves on; a socket the next link keeps (a dial that
 * opened) stays open. */
export function leave(link: Link, next: Link): void {
  switch (link.kind) {
    case "unstarted":
    case "stopped":
    case "asking":
      return;
    case "not-set-up":
    case "waiting":
      clearTimeout(link.retry);
      return;
    case "dialling":
      clearTimeout(link.giveUp);
      if (!("socket" in next && next.socket === link.socket)) link.socket.close();
      return;
    case "open":
      clearInterval(link.beat);
      link.socket.close();
      return;
    default: {
      const _exhaustive: never = link;
      return _exhaustive;
    }
  }
}

export const HEARTBEAT_INTERVAL_MS = 15_000;
/** An open socket the engine has said nothing on for this long, a ping unanswered, is dropped
 * and dialled again (Grok Bot's stall watchdog). */
export const SILENT_MS = 60_000;
export const CONNECT_TIMEOUT_MS = 15_000;

/** Whether a socket's close event is the engine closing it, rather than the network losing it. */
export function closedByTheEngine(event: Event): boolean {
  return "code" in event && typeof event.code === "number" && CLOSED_BY_THE_ENGINE.has(event.code);
}
