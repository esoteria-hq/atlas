// The engine's WebSocket JSON-RPC (/ws): typed requests, events, heartbeat, reconnect and replay;
// its lifecycle is declared in chat-socket.ts and moved only by `move`.
import {
  CONNECT_TIMEOUT_MS,
  type SocketConnectionState,
  HEARTBEAT_INTERVAL_MS,
  type Link,
  MOVES,
  SILENT_MS,
  type Socket,
  closedByTheEngine,
  leave,
  says,
} from "./chat-socket";
import { clientProtocols } from "./client-version";
import {
  ALREADY_DONE,
  type AlreadyDone,
  EngineError,
  NeverReceived,
  STEP_ANSWER_GONE,
  UNSURE,
} from "./engine-answers";
import { type EarlyEvents, hearingEarly, lastHeard } from "./early-events";
import { FirstOpen } from "./first-open";
import { FollowedSessions } from "./followed-sessions";
import { isRecord, readJson } from "./narrow";
import { doublingWait, FIRST_WAIT_MS, LONGEST_WAIT_MS, type Redial, redialWait } from "./redial";
import { type KeyStore, RequestKey, RequestKeys } from "./request-keys";
import {
  RPC_ERROR_CODES,
  RUN_AGAIN_WHEN_UNKNOWN,
  type EventType,
  type ProfileEvent,
  type ProfileEventType,
  type RpcMethod,
  type RpcMethods,
  type RpcRequest,
  type RpcSuccess,
  type ServerFrame,
  type SessionEvent,
  type SessionEventsSinceResult,
} from "../contract/generated";

export type { SocketConnectionState } from "./chat-socket";
export { FIRST_OPEN_MS } from "./first-open";
export {
  ALREADY_DONE,
  AlreadyDone,
  answerOf,
  DONE_BEFORE,
  EngineError,
  failureWords,
  NeverReceived,
  NotSentError,
  reason,
  STEP_ANSWER_GONE,
  UNSURE,
} from "./engine-answers";

/** The engine's socket URL (ws:// or wss://) and the user's bearer token. */
export interface EngineAddress {
  url: string;
  token: string;
}

/** The methods that change something: their params carry a request key, which `once` adds. */
export type KeyedMethod = {
  [M in RpcMethod]: string extends keyof RpcMethods[M]["params"]
    ? never
    : "request_key" extends keyof RpcMethods[M]["params"]
      ? M
      : never;
}[RpcMethod];
/** The methods that only read (or carry an id of their own): `request` sends them. */
export type PlainMethod = Exclude<RpcMethod, KeyedMethod>;
type PlainParams<M extends RpcMethod> = M extends KeyedMethod
  ? `${M} changes something: send it with engine.once("${M}", …), which adds its request key`
  : RpcMethods[M]["params"];

export type EventOf<T extends EventType> = Extract<SessionEvent, { type: T }>;
export type ProfileEventOf<T extends ProfileEventType> = Extract<ProfileEvent, { type: T }>;

type Alone = { under: RequestKey } | { fresh: true };

type Cancellable = { cancel: AbortSignal };

export interface EngineClientOptions {
  /** Asked before every connect, so a reconnect picks up changed settings. */
  address: () => Promise<EngineAddress | null>;
  /** Where request keys are kept (`request-keys.ts`); in memory when left out. */
  keyStore?: KeyStore | null;
  random?: () => number;
  /** Optional WebSocket factory; defaults to the global `WebSocket`. */
  openSocket?: (url: string, protocols: string[]) => Socket;
}

const REQUEST_TIMEOUT_MS = 30_000;
// The engine answers these only when their work ends; the heartbeat still ends the wait.
const ANSWERED_WHEN_DONE: ReadonlySet<RpcMethod> = new Set<RpcMethod>([
  "rep.forget",
  "model_key.save",
]);
/** Methods the engine runs again under their key while their outcome is unknown
 * (docs/adr/2026-11-09-one-request-key-per-user-intent.md). */
const RUNS_AGAIN: ReadonlySet<RpcMethod> = new Set(RUN_AGAIN_WHEN_UNKNOWN);
/** How long a check of the socket (`checkNow`) waits to hear anything before it dials again. */
export const CHECK_DEADLINE_MS = 3_000;
/** How long an open socket stays up before an abnormal drop resets the quick-drop backoff. */
const STABLE_OPEN_MS = 30_000;
const LOST = "Lost the connection to Atlas.";

interface Pending {
  resolve: (result: RpcSuccess["result"]) => void;
  reject: (error: EngineError) => void;
  timer: ReturnType<typeof setTimeout> | undefined;
}

type Followers = {
  [M in RpcMethod]?: (
    params: RpcMethods[M]["params"],
    result: RpcMethods[M]["result"],
    early?: EarlyEvents,
  ) => void;
};

const isEventOf = <T extends EventType>(event: SessionEvent, type: T): event is EventOf<T> =>
  event.type === type;

const isProfileEventOf = <T extends ProfileEventType>(
  event: ProfileEvent,
  type: T,
): event is ProfileEventOf<T> => event.type === type;

/**
 * One connection to the engine, kept up from `start()` until `close()` (both idempotent): a dropped
 * or silent socket is dialled again after `redialWait`. A request made before the first socket
 * opens is sent once it does (`FirstOpen`); one made while not open otherwise, and those in flight
 * when the socket drops, reject with an `EngineError` whose code is null.
 *
 * After a reconnect it replays each followed session's missed events in order, once each
 * (`FollowedSessions`); a session it can't replay exactly goes to `onStale` listeners. Profile
 * events are never replayed.
 */
export class EngineClient {
  private readonly address: EngineClientOptions["address"];
  private readonly random: () => number;
  private readonly socketOpener: (url: string, protocols: string[]) => Socket;
  private link: Link = { kind: "unstarted" };
  private current: SocketConnectionState = says(this.link);
  private nextId = 0;
  private readonly pending = new Map<number, Pending>();
  private readonly firstOpen = new FirstOpen();
  private readonly listeners = new Set<(event: SessionEvent) => void>();
  private readonly profileListeners = new Set<(event: ProfileEvent) => void>();
  private readonly stateListeners = new Set<(state: SocketConnectionState) => void>();
  private readonly staleListeners = new Set<(sessionId: string) => void>();
  private readonly followed = new FollowedSessions();
  private readonly keys: RequestKeys;
  private taken: Promise<boolean> | null = null;
  private checking = false;
  private nudgeFailures = 0;
  private lastNudgeAt = 0;
  private openedAt = 0;
  private quickDrops = 0;
  private readonly older = new Set<RpcMethod>();
  private readonly landedListeners = new Set<() => void>();
  private readonly followers: Followers = {
    "session.create": (_, result) => this.follow(result.session_id, result.epoch, 0),
    "compose.submit": (_, { session_id, epoch, latest_seq }, early) =>
      this.follow(session_id, epoch, lastHeard(early, session_id, latest_seq)),
    "session.resume": (params, result) =>
      this.follow(params.session_id, result.epoch, result.latest_seq),
  };

  constructor({
    address,
    keyStore = null,
    random = Math.random,
    openSocket = (url, protocols) => new WebSocket(url, protocols),
  }: EngineClientOptions) {
    this.address = address;
    this.random = random;
    this.socketOpener = openSocket;
    this.keys = new RequestKeys(keyStore);
  }

  get state(): SocketConnectionState {
    return this.current;
  }

  /** Holds initial requests while startup defers `start()` (e.g. during a self-hosted engine
   * update). `start()` keeps held requests and starts `FIRST_OPEN_MS`; `close()` refuses them. */
  holdStart(): void {
    if (this.link.kind !== "unstarted" && this.link.kind !== "stopped") return;
    this.firstOpen.hold();
  }

  start(): void {
    if (this.link.kind !== "unstarted" && this.link.kind !== "stopped") return;
    this.firstOpen.begin();
    void this.dial({ says: "connecting", reconnect: false, failures: 0 });
  }

  close(): void {
    if (this.link.kind !== "stopped") this.move({ kind: "stopped" });
    else this.firstOpen.end(false);
  }

  /** The user signed out: every request held for the first socket is refused, and none is held
   * until the next `start()`, so nothing they did before goes once a socket opens after. */
  endHold(): void {
    this.firstOpen.end(false);
  }

  /** Whether a press the user made on the way to the first socket waits for it now. */
  get pressHeld(): boolean {
    return this.firstOpen.pressHeld;
  }

  onPressHeld(listener: (held: boolean) => void): () => void {
    return this.firstOpen.onPressHeld(listener);
  }

  /** Atlas looks reachable again: a dial waiting its turn goes now, backing off repeated failed
   * nudges so intermittent health answers don't collapse the socket's backoff. */
  reachable(): void {
    if (this.link.kind !== "waiting") return;
    if (this.nudgeFailures > 0) {
      const wait = doublingWait({
        failures: this.nudgeFailures,
        firstMs: FIRST_WAIT_MS,
        longestMs: LONGEST_WAIT_MS,
      });
      if (Date.now() - this.lastNudgeAt < wait) return;
    }
    this.nudgeFailures += 1;
    this.lastNudgeAt = Date.now();
    this.redial("network-returned", {
      reconnect: this.link.reconnect,
      failures: this.link.failures,
    });
  }

  /**
   * Check the connection now, for a moment it may have died without a close (a wake, a network
   * change, the window to the front): an open socket that sends nothing within a few seconds is
   * dropped and dialled again at once; a dial waiting its turn goes now, its failures kept.
   */
  checkNow(): void {
    const link = this.link;
    if (link.kind === "waiting") {
      this.dialAgainNow({ reconnect: link.reconnect, failures: link.failures });
      return;
    }
    if (link.kind !== "open" || this.checking) return;
    this.checking = true;
    const asked = Date.now();
    const deadline = setTimeout(() => {
      this.checking = false;
      if (this.link !== link || link.heardAt > asked) return;
      this.dialAgainNow({ reconnect: true, failures: 0 });
    }, CHECK_DEADLINE_MS);
    const over = () => {
      clearTimeout(deadline);
      this.checking = false;
    };
    this.request("ping", {}).then(over, over);
  }

  /** Send a request. `waitForRun` lets it wait past the usual answer time: a correction is
   * answered only once the run's current tool finishes; heartbeat and socket loss still end it. */
  request<M extends RpcMethod>(
    method: M,
    params: PlainParams<M>,
    options?: { waitForRun?: boolean },
  ): Promise<RpcMethods[M]["result"]>;
  request<M extends PlainMethod>(
    method: M,
    params: RpcMethods[M]["params"],
    { waitForRun = false }: { waitForRun?: boolean } = {},
  ): Promise<RpcMethods[M]["result"]> {
    return this.call(
      method,
      params,
      (result) => this.followers[method]?.(params, result),
      waitForRun,
    );
  }

  /** Send a JSON-RPC request before its contract types are regenerated in a sibling branch. */
  async rawRequest(method: string, params: { [key: string]: unknown }): Promise<unknown> {
    if (this.link.kind !== "open") {
      await this.firstOpen.wait(false);
      return this.rawRequest(method, params);
    }
    const { socket } = this.link;
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new EngineError(null, "Atlas didn't answer in time."));
      }, REQUEST_TIMEOUT_MS);
      this.pending.set(id, {
        resolve: (result) => resolve(result),
        reject,
        timer,
      });
      socket.send(JSON.stringify({ jsonrpc: "2.0", id, method, params }));
    });
  }

  /** Send a request with `params` some engines don't know yet, else with `older`: an older engine
   * refuses an unknown field (`INVALID_PARAMS`), so it goes the old way for the rest of the
   * connection. */
  async requestNewer<M extends PlainMethod>(
    method: M,
    params: RpcMethods[M]["params"],
    older: RpcMethods[M]["params"],
  ): Promise<RpcMethods[M]["result"]> {
    const send = (sent: RpcMethods[M]["params"]) =>
      this.call(method, sent, (result) => this.followers[method]?.(sent, result));
    if (this.older.has(method)) return send(older);
    try {
      return await send(params);
    } catch (error) {
      if (!(error instanceof EngineError) || error.code !== RPC_ERROR_CODES.INVALID_PARAMS)
        throw error;
      this.older.add(method);
      return send(older);
    }
  }

  /**
   * Send a request that changes something, under the request key of the user's intent: pressed
   * again, sent from another window, or after its answer was lost, it goes under the same key, so
   * the engine carries it out once. `alone` sends it as a step instead (`Alone`); a step done
   * before with its answer gone rejects `STEP_ANSWER_GONE`. `cancel` cancels it while it waits for
   * the first socket.
   */
  once<M extends KeyedMethod>(
    method: M,
    params: RpcMethods[M]["params"],
    cancellable?: Cancellable,
  ): Promise<RpcMethods[M]["result"] | AlreadyDone>;
  once<M extends KeyedMethod>(
    method: M,
    params: RpcMethods[M]["params"],
    alone: Alone,
  ): Promise<RpcMethods[M]["result"]>;
  once<M extends KeyedMethod>(
    method: M,
    params: RpcMethods[M]["params"],
    alone?: Alone | Cancellable,
  ): Promise<RpcMethods[M]["result"] | AlreadyDone> {
    const send = async ({ value }: RequestKey) => {
      const sent = (await this.keysTaken()) ? { ...params, request_key: value } : params;
      const ask = (early?: EarlyEvents) =>
        this.call(method, sent, (result) => this.followers[method]?.(sent, result, early));
      return method === "compose.submit"
        ? hearingEarly((listener) => this.onEvent(listener), ask)
        : ask();
    };
    if (alone === undefined || "cancel" in alone)
      return this.command(method, params, send, {
        runsAgain: RUNS_AGAIN.has(method),
        ...(alone?.cancel !== undefined && { cancel: alone.cancel }),
      });
    if ("fresh" in alone) return send(new RequestKey(crypto.randomUUID()));
    return send(alone.under).catch((error: unknown) => {
      if (error instanceof EngineError && error.code === RPC_ERROR_CODES.ALREADY_ANSWERED)
        throw new Error(STEP_ANSWER_GONE);
      throw error;
    });
  }

  /**
   * Carry out one user intent, `name` with `params`, made of one request or several (`run`, handed
   * the intent's key): pressed again while going, or after its answer was lost, it goes under the
   * same key; once connected again the Client asks whether a lost one landed (`request.status`)
   * instead of sending it again. `repeatMs`: a press again that soon after the first is the same
   * intent.
   *
   * Done before a restart with its answer gone, it answers `ALREADY_DONE`; cut off by a restart, it
   * rejects `UNSURE`. Either way the key stays for its hold, so pressing again never runs it again.
   * `runsAgain`: one that broke or ended not finished keeps its key too, so pressing again finishes
   * it.
   */
  command<T>(
    name: string,
    params: unknown,
    run: (key: RequestKey) => Promise<T>,
    {
      repeatMs = 0,
      runsAgain = false,
      cancel,
    }: { repeatMs?: number; runsAgain?: boolean; cancel?: AbortSignal } = {},
  ): Promise<T | AlreadyDone> {
    if (this.link.kind !== "open")
      return this.firstOpen
        .wait(true, cancel)
        .then(() => this.command(name, params, run, { repeatMs, runsAgain }));
    const ticket = this.keys.keyFor(name, params);
    return run(ticket.key).then(
      (result) => {
        this.keys.settled(ticket, repeatMs);
        return result;
      },
      (error: unknown) => {
        if (error instanceof NeverReceived) {
          this.keys.unreceived(ticket);
          throw error;
        }
        const code = error instanceof EngineError ? error.code : undefined;
        if (code === null) {
          this.keys.lost(ticket);
          throw error;
        }
        if (code === RPC_ERROR_CODES.ALREADY_ANSWERED) {
          this.keys.landed(ticket);
          this.landed();
          return ALREADY_DONE;
        }
        if (code === RPC_ERROR_CODES.OUTCOME_UNKNOWN) {
          this.keys.landed(ticket);
          this.landed();
          throw new EngineError(code, UNSURE);
        }
        const unfinished =
          code === RPC_ERROR_CODES.INTERNAL_ERROR || code === RPC_ERROR_CODES.NOT_FINISHED;
        if (unfinished && runsAgain) {
          this.keys.landed(ticket);
          this.landed();
          throw error;
        }
        this.keys.settled(ticket);
        throw error;
      },
    );
  }

  /** A request whose answer was lost turned out, once connected again, to have landed (or may
   * have): whoever shows what it changed reads again. */
  onLanded(listener: () => void): () => void {
    this.landedListeners.add(listener);
    return () => this.landedListeners.delete(listener);
  }

  private landed(): void {
    for (const listener of [...this.landedListeners]) listener();
  }

  private keysTaken(): Promise<boolean> {
    if (this.taken) return this.taken;
    const probe: Promise<boolean> = this.call(
      "request.status",
      { request_key: crypto.randomUUID() },
      () => undefined,
    ).then(
      () => true,
      (error: unknown) => {
        if (error instanceof EngineError && error.code === RPC_ERROR_CODES.METHOD_NOT_FOUND)
          return false;
        if (this.taken === probe) this.taken = null;
        throw error;
      },
    );
    this.taken = probe;
    return probe;
  }

  on<T extends EventType>(type: T, listener: (event: EventOf<T>) => void): () => void {
    return this.listen((event) => {
      if (isEventOf(event, type)) listener(event);
    });
  }

  /** Every event of every session, in the order the engine sent them. */
  onEvent(listener: (event: SessionEvent) => void): () => void {
    return this.listen(listener);
  }

  /** Every event of one session, in the order the engine sent them. */
  onSession(sessionId: string, listener: (event: SessionEvent) => void): () => void {
    return this.listen((event) => {
      if (event.session_id === sessionId) listener(event);
    });
  }

  onProfileEvent<T extends ProfileEventType>(
    type: T,
    listener: (event: ProfileEventOf<T>) => void,
  ): () => void {
    const heard = (event: ProfileEvent) => {
      if (isProfileEventOf(event, type)) listener(event);
    };
    this.profileListeners.add(heard);
    return () => this.profileListeners.delete(heard);
  }

  /** Every profile event the engine sends, including sibling-branch types before codegen. */
  onAnyProfileEvent(listener: (event: ProfileEvent) => void): () => void {
    this.profileListeners.add(listener);
    return () => this.profileListeners.delete(listener);
  }

  onState(listener: (state: SocketConnectionState) => void): () => void {
    this.stateListeners.add(listener);
    return () => this.stateListeners.delete(listener);
  }

  /** Where the Screen opens with `ticket`: the engine's /screen, the user's token riding as a
   * subprotocol; null when the desktop isn't set up. */
  async screenSocket(ticket: string): Promise<{ url: string; protocols: string[] } | null> {
    const address = await this.address().catch(() => null);
    if (!address) return null;
    return {
      url: address.url.replace(/\/ws$/, `/screen?ticket=${encodeURIComponent(ticket)}`),
      protocols: clientProtocols(address.token),
    };
  }

  /** Where inline dictation opens: the engine's /voice/dictate, the user's token riding as a
   * subprotocol; null when the desktop isn't set up. */
  async dictateSocket(): Promise<{ url: string; protocols: string[] } | null> {
    const address = await this.address().catch(() => null);
    if (!address) return null;
    return {
      url: address.url.replace(/\/ws$/, "/voice/dictate"),
      protocols: clientProtocols(address.token),
    };
  }

  /** Where live two-way voice chat opens: the engine's /voice/call, with the user's token riding
   * as a subprotocol on desktop (or cookie auth on self-hosted web). */
  async voiceCallSocket(): Promise<{ url: string; protocols: string[] } | null> {
    const address = await this.address().catch(() => null);
    if (!address) return null;
    return {
      url: address.url.replace(/\/ws$/, "/voice/call"),
      protocols: clientProtocols(address.token),
    };
  }

  /** A followed session whose missed events can't be replayed: whoever shows it reloads it. */
  onStale(listener: (sessionId: string) => void): () => void {
    this.staleListeners.add(listener);
    return () => this.staleListeners.delete(listener);
  }

  private call<M extends RpcMethod>(
    method: M,
    params: RpcMethods[M]["params"],
    answered: (result: RpcMethods[M]["result"]) => void,
    waitForRun = false,
  ): Promise<RpcMethods[M]["result"]> {
    if (this.link.kind !== "open")
      return this.firstOpen.wait(false).then(() => this.call(method, params, answered, waitForRun));
    const { socket } = this.link;
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      const timer =
        waitForRun || ANSWERED_WHEN_DONE.has(method)
          ? undefined
          : setTimeout(() => {
              this.pending.delete(id);
              reject(new EngineError(null, "Atlas didn't answer in time."));
            }, REQUEST_TIMEOUT_MS);
      const settle = (result: RpcSuccess["result"]) => {
        // JSON-RPC pairs an answer to its request by id, which TypeScript can't express.
        const answer = result as RpcMethods[M]["result"];
        try {
          answered(answer);
        } finally {
          resolve(answer);
        }
      };
      this.pending.set(id, { resolve: settle, reject, timer });
      const request: RpcRequest<M> = { jsonrpc: "2.0", id, method, params };
      socket.send(JSON.stringify(request));
    });
  }

  private follow(sessionId: string, epoch: string, seq: number): void {
    this.emit(this.followed.follow(sessionId, epoch, seq));
  }

  private catchUp(socket: Socket): void {
    for (const [sessionId, epoch, seq] of this.followed.places()) {
      const params = { session_id: sessionId, epoch, last_seen: seq };
      this.call("session.events.since", params, (result) => this.replay(sessionId, result)).catch(
        (error: unknown) => {
          if (this.openSocket() !== socket) return;
          if (error instanceof EngineError && error.code !== null) this.followed.forget(sessionId);
          this.stale(sessionId);
        },
      );
    }
  }

  private replay(
    sessionId: string,
    { events, truncated, epoch, latest_seq }: SessionEventsSinceResult,
  ) {
    if (truncated) {
      this.follow(sessionId, epoch, latest_seq);
      this.stale(sessionId);
      return;
    }
    for (const event of events) this.dispatch(event);
  }

  private stale(sessionId: string): void {
    for (const listener of [...this.staleListeners]) listener(sessionId);
  }

  private listen(listener: (event: SessionEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private async dial(tries: Omit<Extract<Link, { kind: "asking" }>, "kind">): Promise<void> {
    const asking: Link = { kind: "asking", ...tries };
    this.move(asking);
    const address = await this.address().catch(() => null);
    if (this.link !== asking) return;
    const { reconnect, failures } = tries;
    if (!address) {
      const retry = setTimeout(
        () => void this.dial({ says: "not-set-up", reconnect, failures: failures + 1 }),
        redialWait("failed", failures + 1, this.random),
      );
      this.move({ kind: "not-set-up", reconnect, failures: failures + 1, retry });
      return;
    }
    let socket: Socket;
    try {
      // Browser-style sockets can't send headers, so the token rides as a subprotocol.
      socket = this.socketOpener(address.url, clientProtocols(address.token));
    } catch {
      this.redial("failed", { reconnect, failures: failures + 1 });
      return;
    }
    const mine = () => "socket" in this.link && this.link.socket === socket;
    const giveUp = setTimeout(() => {
      if (mine()) this.redial("failed", { reconnect, failures: failures + 1 });
    }, CONNECT_TIMEOUT_MS);
    this.move({ kind: "dialling", socket, giveUp, reconnect, failures });
    socket.addEventListener("open", () => {
      if (this.link.kind === "dialling" && this.link.socket === socket) this.opened(socket);
    });
    socket.addEventListener("message", (message) => {
      if (this.link.kind === "open" && this.link.socket === socket)
        this.receive(this.link, message.data);
    });
    socket.addEventListener("close", (event) => {
      if (!mine()) return;
      if (this.link.kind !== "open") this.redial("failed", { reconnect, failures: failures + 1 });
      else if (closedByTheEngine(event)) {
        this.quickDrops = 0;
        this.redial("closed", { reconnect: true, failures: 0 });
      } else {
        const quick = Date.now() - this.openedAt < STABLE_OPEN_MS;
        this.quickDrops = quick ? this.quickDrops + 1 : 0;
        this.redial("failed", { reconnect: true, failures: Math.max(1, this.quickDrops - 1) });
      }
    });
  }

  private opened(socket: Socket): void {
    this.taken = null;
    this.older.clear();
    const beat = setInterval(() => this.beat(), HEARTBEAT_INTERVAL_MS);
    this.move({ kind: "open", socket, beat, heardAt: Date.now(), pingedAt: 0 });
    this.catchUp(socket);
    void this.askLost();
  }

  private async askLost(): Promise<void> {
    const lost = this.keys.lostKeys();
    if (lost.length === 0 || !(await this.keysTaken().catch(() => false))) return;
    for (const ticket of lost) {
      this.call("request.status", { request_key: ticket.key.value }, () => undefined).then(
        ({ outcome }) => {
          switch (outcome) {
            case "done":
            case "unknown":
              this.keys.landed(ticket);
              this.landed();
              break;
            case "refused":
              this.keys.settled(ticket);
              break;
            case "not_received":
              this.keys.unreceived(ticket);
              break;
            default: {
              const _exhaustive: never = outcome;
              return _exhaustive;
            }
          }
        },
        () => undefined,
      );
    }
  }

  private receive(link: Extract<Link, { kind: "open" }>, data: unknown): void {
    if (typeof data !== "string") return;
    link.heardAt = Date.now();
    const parsed = readJson(data);
    if (!isRecord(parsed)) return;
    // A generated interface has no index signature, so the record is asserted as an object.
    const fields: object = parsed;
    // eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion -- the wire contract: the engine sends only ServerFrame, validated by its Pydantic models; generated.ts guards only the gateway's answers, since a guard that wrongly refused a frame would stop the app
    const frame = fields as ServerFrame;
    if ("method" in frame) {
      if ("session_id" in frame.params) this.dispatch(frame.params);
      else for (const listener of [...this.profileListeners]) listener(frame.params);
      return;
    }
    const pending = typeof frame.id === "number" ? this.pending.get(frame.id) : undefined;
    if (!pending || typeof frame.id !== "number") return;
    this.pending.delete(frame.id);
    clearTimeout(pending.timer);
    if ("error" in frame) {
      const { code, message } = frame.error;
      pending.reject(new EngineError(code, message, Reflect.get(frame.error, "data")));
    } else pending.resolve(frame.result);
  }

  private dispatch(event: SessionEvent): void {
    this.emit(this.followed.take(event));
  }

  private emit(events: SessionEvent[]): void {
    for (const event of events) for (const listener of [...this.listeners]) listener(event);
  }

  private beat(): void {
    const link = this.link;
    if (link.kind !== "open") return;
    const now = Date.now();
    if (link.pingedAt > link.heardAt && now - link.heardAt >= SILENT_MS) {
      this.redial("failed", { reconnect: true, failures: 1 });
      return;
    }
    if (now - link.heardAt < HEARTBEAT_INTERVAL_MS) return;
    link.pingedAt = now;
    this.request("ping", {}).catch(() => undefined);
  }

  private openSocket(): Socket | null {
    return this.link.kind === "open" ? this.link.socket : null;
  }

  private redial(why: Redial, tries: { reconnect: boolean; failures: number }): void {
    const retry = setTimeout(
      () => this.dialAgainNow(tries),
      redialWait(why, tries.failures, this.random),
    );
    this.move({ kind: "waiting", retry, ...tries });
  }

  private dialAgainNow(tries: { reconnect: boolean; failures: number }): void {
    void this.dial({ ...tries, says: tries.reconnect ? "reconnecting" : "connecting" });
  }

  private move(next: Link): void {
    const from = this.link;
    if (!MOVES[from.kind].includes(next.kind))
      throw new Error(`The chat socket can't move from ${from.kind} to ${next.kind}.`);
    this.link = next;
    if (next.kind === "open") {
      this.nudgeFailures = 0;
      this.lastNudgeAt = 0;
      this.openedAt = Date.now();
    } else if (next.kind === "stopped") {
      this.nudgeFailures = 0;
      this.lastNudgeAt = 0;
      this.quickDrops = 0;
    }
    leave(from, next);
    if (from.kind === "open") this.failPending();
    if (next.kind === "open" || next.kind === "stopped" || next.kind === "not-set-up")
      this.firstOpen.end(next.kind === "open");
    const state = says(next);
    if (state === this.current) return;
    this.current = state;
    for (const listener of [...this.stateListeners]) listener(state);
  }

  private failPending(): void {
    for (const [id, pending] of this.pending) {
      clearTimeout(pending.timer);
      pending.reject(new EngineError(null, LOST));
      this.pending.delete(id);
    }
  }
}
