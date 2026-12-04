// The engine's WebSocket JSON-RPC (/ws): typed requests, session and profile events, heartbeat,
// reconnect and replay of what a dropped connection missed. The connection's lifecycle is declared
// in chat-socket.ts and moved only by `move`.
import {
  CONNECT_TIMEOUT_MS,
  type ConnectionState,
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
import { FirstOpen } from "./first-open";
import { FollowedSessions } from "./followed-sessions";
import { isRecord, readJson } from "./narrow";
import { type Redial, redialWait } from "./redial";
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

export type { ConnectionState } from "./chat-socket";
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

/** The engine's socket URL (ws:// or wss://) and the rep's bearer token. */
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
/** The params `request` takes: a method that changes something has none, but words naming the
 * fix, so type checking fails a component that sends one without its request key. */
type PlainParams<M extends RpcMethod> = M extends KeyedMethod
  ? `${M} changes something: send it with engine.once("${M}", …), which adds its request key`
  : RpcMethods[M]["params"];

export type EventOf<T extends EventType> = Extract<SessionEvent, { type: T }>;
export type ProfileEventOf<T extends ProfileEventType> = Extract<ProfileEvent, { type: T }>;

/** How a step goes when not as an intent of its own: `under` the key of the `command` it is a
 * step of, or `fresh`, under a key of its own each time, for a request that makes something new
 * on every call and is never asked about again (a new chat for a first message). */
type Alone = { under: RequestKey } | { fresh: true };

/** An intent the user may still cancel while it waits for the first socket: once `cancel` aborts,
 * it is refused and never sent, its key never taken. */
type Cancellable = { cancel: AbortSignal };

export interface EngineClientOptions {
  /** Asked before every connect, so a reconnect picks up changed settings. */
  address: () => Promise<EngineAddress | null>;
  /** Where request keys are kept (`request-keys.ts`); in memory when left out. */
  keyStore?: KeyStore | null;
  /** A number in [0, 1) that spreads the waits before a dial; Math.random unless a test fixes it. */
  random?: () => number;
}

const REQUEST_TIMEOUT_MS = 30_000;
/** Methods the engine answers only when their work ends, however long it takes, and bounds or
 * carries to that end itself: no answer time, so a slow one is never taken for one that failed
 * (Forget everything on thousands of chats, ESO-213; the check of the user's own model server,
 * minutes for a model on a computer without a graphics card). The heartbeat and a lost socket
 * still end the wait. */
const ANSWERED_WHEN_DONE: ReadonlySet<RpcMethod> = new Set<RpcMethod>([
  "rep.forget",
  "model_key.save",
]);
/** Methods the engine runs again under their key while their outcome is unknown, so one that
 * broke (-32603) keeps its key and pressing again finishes it
 * (docs/adr/2026-11-09-one-request-key-per-user-intent.md). */
const RUNS_AGAIN: ReadonlySet<RpcMethod> = new Set(RUN_AGAIN_WHEN_UNKNOWN);
/** How long a check (`checkNow`) waits for the socket's answer before replacing it. */
const CHECK_DEADLINE_MS = 3_000;
const LOST = "Lost the connection to Atlas.";

interface Pending {
  resolve: (result: RpcSuccess["result"]) => void;
  reject: (error: EngineError) => void;
  timer: ReturnType<typeof setTimeout> | undefined;
}

/** What a method's answer tells the client about where a session's events start. */
type Followers = {
  [M in RpcMethod]?: (params: RpcMethods[M]["params"], result: RpcMethods[M]["result"]) => void;
};

const isEventOf = <T extends EventType>(event: SessionEvent, type: T): event is EventOf<T> =>
  event.type === type;

const isProfileEventOf = <T extends ProfileEventType>(
  event: ProfileEvent,
  type: T,
): event is ProfileEventOf<T> => event.type === type;

/**
 * One connection to the engine, kept up from `start()` until `close()` (both idempotent; `close()`
 * says `closed`, and `start()` again connects afresh): a dropped socket is dialled again after a
 * wait (`redialWait`), and a socket the engine says nothing on for 60 s, its pings unanswered, is
 * dropped and dialled again, as is one that answers nothing within a check's few seconds
 * (`checkNow`). `reachable()` and a check cut a wait short. A request made after `start()` and
 * before its first socket opens, however many dials that takes, is sent once it does (a window's pages read as
 * they open, and the website's first sockets are often turned away); one made while not open
 * otherwise, or held while the first socket didn't open within `FIRST_OPEN_MS` or until the user
 * signed out (`endHold`), and requests in
 * flight when the socket drops, reject with an `EngineError` whose code is null.
 *
 * The client follows every session it creates or resumes. After a reconnect it asks the engine
 * for each one's missed events (`session.events.since`), which also attaches the new socket,
 * and dispatches them in order; no event of a session is dispatched twice or out of turn
 * (`FollowedSessions`: one that comes ahead waits for the catch-up). When the engine
 * can't replay a session exactly (it restarted, or no longer keeps events that far back),
 * `onStale` listeners hear its id and reload it (`session.resume`, then `session.history`).
 *
 * Profile events (news about the whole profile, such as `rolodex.changed`)
 * carry no session and are never replayed: whoever listens reads again after a reconnect anyway.
 */
export class EngineClient {
  private readonly address: EngineClientOptions["address"];
  private readonly random: () => number;
  /** Where the connection stands; changed only by `move`. */
  private link: Link = { kind: "unstarted" };
  private current: ConnectionState = says(this.link);
  private nextId = 0;
  private readonly pending = new Map<number, Pending>();
  /** The way to a start's first socket, from `start()` until it opens or gives up. */
  private readonly firstOpen = new FirstOpen();
  private readonly listeners = new Set<(event: SessionEvent) => void>();
  private readonly profileListeners = new Set<(event: ProfileEvent) => void>();
  private readonly stateListeners = new Set<(state: ConnectionState) => void>();
  private readonly staleListeners = new Set<(sessionId: string) => void>();
  private readonly followed = new FollowedSessions();
  private readonly keys: RequestKeys;
  /** Whether this connection's engine takes request keys, once asked (`keysTaken`). */
  private taken: Promise<boolean> | null = null;
  /** Whether a check of the open socket is waiting for its answer (`checkNow`). */
  private checking = false;
  /** The methods this connection's engine refused newer params for (`requestNewer`). */
  private readonly older = new Set<RpcMethod>();
  private readonly landedListeners = new Set<() => void>();
  /** Creating or resuming a session tells where its events start for this client. */
  private readonly followers: Followers = {
    "session.create": (_, result) => this.follow(result.session_id, result.epoch, 0),
    "compose.submit": (_, result) =>
      this.follow(result.session_id, result.epoch, result.latest_seq),
    "session.resume": (params, result) =>
      this.follow(params.session_id, result.epoch, result.latest_seq),
  };

  constructor({ address, keyStore = null, random = Math.random }: EngineClientOptions) {
    this.address = address;
    this.random = random;
    this.keys = new RequestKeys(keyStore);
  }

  get state(): ConnectionState {
    return this.current;
  }

  start(): void {
    if (this.link.kind !== "unstarted" && this.link.kind !== "stopped") return;
    this.firstOpen.begin();
    void this.dial({ says: "connecting", reconnect: false, failures: 0 });
  }

  close(): void {
    if (this.link.kind !== "stopped") this.move({ kind: "stopped" });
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

  /** Told each time `pressHeld` changes. */
  onPressHeld(listener: (held: boolean) => void): () => void {
    return this.firstOpen.onPressHeld(listener);
  }

  /** Atlas looks reachable again (the network came back, or the server answered its sign-in
   * check): a dial waiting its turn goes now (within 250 ms), its failures forgotten, rather than
   * after a wait that grew while Atlas was out of reach. */
  reachable(): void {
    if (this.link.kind !== "waiting") return;
    this.redial("network-returned", { reconnect: this.link.reconnect, failures: 0 });
  }

  /**
   * Check the connection now, for a moment it may have died without a close: the computer woke
   * from sleep, the network came back or changed, the window came to the front. The open socket
   * is pinged, and one that sends nothing within a few seconds is dropped and dialled again at
   * once, its failures forgotten; one that sends anything (its answer may wait behind a large
   * reply) is kept, as the heartbeat keeps it. A dial waiting its turn goes now, its failures
   * kept, so an engine that's down isn't asked again and again at the shortest wait. A check
   * already going takes a second call; a socket still opening is left to its own limit.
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
    // Answered, or failed for any other reason (a socket lost dials again by itself), it is over.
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

  /** Send a request with `params` some engines don't know yet, else with `older`: an engine from
   * before them (a release of the desktop before the engine's, or the engine rolled back) refuses
   * a field its strict check doesn't know (`INVALID_PARAMS`), so the request goes again the old
   * way, and goes that way for the rest of this connection. */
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
   * Send a request that changes something, under the request key of the user's intent (the
   * method and these params): pressed again while it is going, sent again from another window,
   * or after its answer was lost (a dropped connection, no answer in time), it goes under the
   * same key, so the engine carries it out once and answers each with the first answer. Answers
   * and rejects as `command` does. `alone` sends it as a step instead (`Alone`), answering and
   * rejecting as `request` does, but a step done before with its answer gone rejects
   * `STEP_ANSWER_GONE`. An engine from before request keys gets none (`keysTaken`). `cancel`
   * lets the user cancel it while it waits for the first socket (`Cancellable`).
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
      return this.call(method, sent, (result) => this.followers[method]?.(sent, result));
    };
    if (alone === undefined || "cancel" in alone)
      return this.command(method, params, send, {
        runsAgain: RUNS_AGAIN.has(method),
        cancel: alone?.cancel,
      });
    if ("fresh" in alone) return send(new RequestKey(crypto.randomUUID()));
    // Only the command's own end is the intent done: a step done before with its answer gone
    // leaves the command nothing to go on with, so it fails, never answered as done.
    return send(alone.under).catch((error: unknown) => {
      if (error instanceof EngineError && error.code === RPC_ERROR_CODES.ALREADY_ANSWERED)
        throw new Error(STEP_ANSWER_GONE);
      throw error;
    });
  }

  /**
   * Carry out one user intent, named `name` with `params`, made of one request or several
   * (`run`, handed the intent's request key): pressed again while it is going, or after its
   * answer was lost, it goes under the same key, so the engine answers as it first did. Once
   * connected again, the Client asks whether each lost one landed (`request.status`) instead of
   * sending it again. `repeatMs`: pressed again that soon after its answer, it goes under the
   * same key, so the engine answers it as the first (for an intent that makes something new
   * each time, where a quick second press is never meant).
   *
   * Done before a restart, its answer gone (`ALREADY_ANSWERED`), it answers `ALREADY_DONE` (a
   * step of it done before fails instead, `STEP_ANSWER_GONE`, and its key goes); cut
   * off by a restart (`OUTCOME_UNKNOWN`), it rejects saying so (`UNSURE`). Either way the key
   * stays for its hold, so pressing again is answered the same and never runs it again, and
   * every page reads again to show what is there. `runsAgain`, for a method the engine runs
   * again while its outcome is unknown (`RUN_AGAIN_WHEN_UNKNOWN`): one that broke keeps its key
   * too, so pressing again finishes it.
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
    // Made on the way to the first socket, it is pressed once that opens: its key is taken then.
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
        if (code === RPC_ERROR_CODES.INTERNAL_ERROR && runsAgain) {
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

  /** Whether the engine on this connection takes request keys: an engine from before them has
   * no `request.status` and refuses `request_key`, so `once` sends without one (a release of
   * the desktop before the engine's, or the engine rolled back). Asked once per connection; a
   * probe that fails any other way (no answer in time, a dropped socket) leaves it unknown, so
   * the request waiting on it fails with that error and the next one asks again. */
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

  /** Every event of one type, from any session. */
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

  /** Every profile event of one type, such as `rolodex.changed`. */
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

  onState(listener: (state: ConnectionState) => void): () => void {
    this.stateListeners.add(listener);
    return () => this.stateListeners.delete(listener);
  }

  /** Where the Screen opens with `ticket` (from `screen.open`): the engine's /screen, with the
   * rep's token riding as a subprotocol, as on /ws. Null when the desktop isn't set up. */
  async screenSocket(ticket: string): Promise<{ url: string; protocols: string[] } | null> {
    const address = await this.address().catch(() => null);
    if (!address) return null;
    return {
      url: address.url.replace(/\/ws$/, `/screen?ticket=${encodeURIComponent(ticket)}`),
      protocols: clientProtocols(address.token),
    };
  }

  /** A followed session whose missed events can't be replayed: whoever shows it reloads it. */
  onStale(listener: (sessionId: string) => void): () => void {
    this.staleListeners.add(listener);
    return () => this.staleListeners.delete(listener);
  }

  /**
   * Send a request; `answered` runs as its answer arrives, before any later frame is handled,
   * so what it records holds for the events that follow the answer.
   */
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
      // A correction answers only after the active tool finishes and the run stores it
      // (`waitForRun`), and some work only once it ends (`ANSWERED_WHEN_DONE`); every other
      // request, a new message included, answers in time.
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

  /** Replay what each followed session missed while the socket was down. */
  private catchUp(socket: Socket): void {
    for (const [sessionId, epoch, seq] of this.followed.places()) {
      const params = { session_id: sessionId, epoch, last_seen: seq };
      this.call("session.events.since", params, (result) => this.replay(sessionId, result)).catch(
        (error: unknown) => {
          // A dropped socket replays again on the next connect.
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

  /** Ask for the engine's address, then dial it; every way out lands in a state: no server is
   * not set up, a socket that can't be made waits to dial again. */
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
    let socket: WebSocket;
    try {
      // Browser-style sockets can't send headers, so the token rides as a subprotocol.
      socket = new WebSocket(address.url, clientProtocols(address.token));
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
    socket.addEventListener("message", (message: MessageEvent) => {
      if (this.link.kind === "open" && this.link.socket === socket)
        this.receive(this.link, message.data);
    });
    socket.addEventListener("close", (event) => {
      if (!mine()) return;
      if (this.link.kind !== "open") this.redial("failed", { reconnect, failures: failures + 1 });
      else if (closedByTheEngine(event)) this.redial("closed", { reconnect: true, failures: 0 });
      else this.redial("failed", { reconnect: true, failures: 1 });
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

  /** Ask whether each request whose answer was lost landed, never sending it again. One that
   * was refused is let go, so pressing again runs it afresh. One the engine hasn't received keeps
   * its key, since the socket it went on may still bring it: pressing again runs it once. One
   * that was done, or whose outcome the engine can't know, keeps its key for its hold, so
   * pressing again then is answered the same (`command`) and never runs it again; after the
   * hold, a press is a new intent. Either way the page that shows it reads again. */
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
      // The contract's error body has no `data` field yet (V7), so it is read as sent.
      const { code, message } = frame.error;
      pending.reject(new EngineError(code, message, Reflect.get(frame.error, "data")));
    } else pending.resolve(frame.result);
  }

  /** Hand an event to the listeners once its turn comes (`FollowedSessions.take`). */
  private dispatch(event: SessionEvent): void {
    this.emit(this.followed.take(event));
  }

  private emit(events: SessionEvent[]): void {
    for (const event of events) for (const listener of [...this.listeners]) listener(event);
  }

  /** Any frame proves the engine alive; a ping unanswered while it has said nothing for
   * `SILENT_MS` does not, and the socket is dropped and dialled again. Checked at each beat, by
   * the clock, so a timer that fires late never drops a socket whose answer is on its way. */
  private beat(): void {
    const link = this.link;
    if (link.kind !== "open") return;
    const now = Date.now();
    if (link.pingedAt > link.heardAt && now - link.heardAt >= SILENT_MS) {
      this.redial("failed", { reconnect: true, failures: 1 });
      return;
    }
    link.pingedAt = now;
    this.request("ping", {}).catch(() => undefined);
  }

  /** The socket open now, if one is. */
  private openSocket(): Socket | null {
    return this.link.kind === "open" ? this.link.socket : null;
  }

  /** Wait, then dial again: how long depends on why (`redialWait`). */
  private redial(why: Redial, tries: { reconnect: boolean; failures: number }): void {
    const retry = setTimeout(
      () => this.dialAgainNow(tries),
      redialWait(why, tries.failures, this.random),
    );
    this.move({ kind: "waiting", retry, ...tries });
  }

  /** Dial again now, letting go of the socket or the wait the connection has (`checkNow`). */
  private dialAgainNow(tries: { reconnect: boolean; failures: number }): void {
    void this.dial({ ...tries, says: tries.reconnect ? "reconnecting" : "connecting" });
  }

  /** The one place the connection changes state: only by a declared move (`MOVES`), letting go
   * of what the state it leaves held (its timers, its socket; requests owed on an open socket
   * fail), and telling listeners when what it says changes. */
  private move(next: Link): void {
    const from = this.link;
    if (!MOVES[from.kind].includes(next.kind))
      throw new Error(`The chat socket can't move from ${from.kind} to ${next.kind}.`);
    this.link = next;
    leave(from, next);
    if (from.kind === "open") this.failPending();
    if (next.kind === "open" || next.kind === "stopped" || next.kind === "not-set-up")
      this.firstOpen.end(next.kind === "open");
    const state = says(next);
    if (state === this.current) return;
    this.current = state;
    for (const listener of [...this.stateListeners]) listener(state);
  }

  /** Fail every request owed on a socket that is gone. */
  private failPending(): void {
    for (const [id, pending] of this.pending) {
      clearTimeout(pending.timer);
      pending.reject(new EngineError(null, LOST));
      this.pending.delete(id);
    }
  }
}
