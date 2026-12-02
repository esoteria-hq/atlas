// The fake engine's request keys (atlas/api/request_keys.py): each request sent under a key is
// carried out once, the same key sent again answers as it first did, and request.status says
// whether one landed. The key is taken off the request before the fake's handlers see it. As an
// engine from before request keys (`takesKeys` false), it refuses a request carrying one and has
// no request.status. After a restart (`restarted`) it knows how each key ended but not its answer:
// one done is refused ALREADY_ANSWERED, one cut off midway OUTCOME_UNKNOWN, as the engine does.
// session.create makes the chat its key names, so its key stays on it and nothing is kept for it
// (`NAMED_BY_THEIR_KEY` in request_keys.py). Forget everything cut off, or broken, runs again
// under its key (`RUN_AGAIN_WHEN_UNKNOWN`).
import {
  RPC_ERROR_CODES,
  RUN_AGAIN_WHEN_UNKNOWN,
  type RpcFailure,
  type RpcMethod,
  type RpcRequest,
  type RpcSuccess,
} from "../../src/contract/generated";
import type { Exchange, Handler } from "./fake-approval-cards-engine";
import type { FakeSocket } from "./fake-socket";

type First = { result: RpcSuccess["result"] } | { error: RpcFailure["error"] };
type Outcome = "done" | "refused" | "unknown";

const NAMED_BY_THEIR_KEY: ReadonlySet<string> = new Set(["session.create"]);
const RUNS_AGAIN: ReadonlySet<RpcMethod> = new Set(RUN_AGAIN_WHEN_UNKNOWN);

export class FakeRequestKeys {
  private readonly first = new Map<string, First>();
  /** Keys accepted and not yet answered. */
  private readonly going = new Set<string>();
  /** How each key accepted before the last restart ended; its answer is gone. */
  private readonly before = new Map<string, Outcome>();
  /** Each request key the desktop sent, in order, a repeat included. */
  readonly sent: { method: string; key: string }[] = [];
  /** False: the engine is one from before request keys. */
  takesKeys = true;
  /** The chat each key named, as the engine derives it: the same after a restart. */
  private readonly chats = new Map<string, string>();

  /** The chat `session.create` makes under `key`: the one it named before, else `made()`. */
  chatNamed(key: string | null, made: () => string): string {
    const chat = (key === null ? undefined : this.chats.get(key)) ?? made();
    if (key !== null) this.chats.set(key, chat);
    return chat;
  }

  /** The engine restarted: what it answered is gone, how each key ended is kept. */
  restarted(): void {
    for (const [key, first] of this.first)
      this.before.set(key, "error" in first ? "refused" : "done");
    for (const key of this.going) this.before.set(key, "unknown");
    this.first.clear();
    this.going.clear();
  }

  /** The request with its key taken off, and the key; a request sent with none has none. */
  take(request: RpcRequest): { request: RpcRequest; key: string | null } {
    if (request.method === "request.status") return { request, key: null };
    const { request_key, ...params } = request.params as { request_key?: unknown };
    if (typeof request_key !== "string") return { request, key: null };
    this.sent.push({ method: request.method, key: request_key });
    if (NAMED_BY_THEIR_KEY.has(request.method) && this.takesKeys) return { request, key: null };
    return { request: { ...request, params: params as RpcRequest["params"] }, key: request_key };
  }

  /** Answer `request`, sent under `key` on `socket`: with the key's first answer when it has
   * one, else by `handle`, whose answer becomes the key's first. */
  answer(
    socket: FakeSocket,
    request: RpcRequest,
    key: string | null,
    handle: (exchange: Exchange<RpcMethod>) => void,
  ): void {
    const refuse = (code: number, message: string) =>
      socket.deliver({ jsonrpc: "2.0", id: request.id, error: { code, message } });
    if (!this.takesKeys && request.method === "request.status")
      return refuse(RPC_ERROR_CODES.METHOD_NOT_FOUND, "Unknown method 'request.status'.");
    if (!this.takesKeys && key !== null)
      return refuse(RPC_ERROR_CODES.INVALID_PARAMS, "request_key: Extra inputs are not permitted");
    const runsAgain = RUNS_AGAIN.has(request.method);
    const first = key === null ? undefined : this.first.get(key);
    if (first) return socket.deliver({ jsonrpc: "2.0", id: request.id, ...first });
    const before = key === null ? undefined : this.before.get(key);
    if (before === "done")
      return refuse(RPC_ERROR_CODES.ALREADY_ANSWERED, "Atlas already answered this.");
    if (before === "unknown" && !runsAgain)
      return refuse(RPC_ERROR_CODES.OUTCOME_UNKNOWN, "Atlas stopped before it could say.");
    if (before === "refused")
      return refuse(RPC_ERROR_CODES.INVALID_PARAMS, "Atlas turned this down before it restarted.");
    if (key !== null) this.going.add(key);
    const kept = (answer: First) => {
      const broke = "error" in answer && answer.error.code === RPC_ERROR_CODES.INTERNAL_ERROR;
      if (key !== null && runsAgain && broke) this.before.set(key, "unknown");
      else if (key !== null) {
        if (!this.first.has(key)) this.first.set(key, answer);
        this.before.delete(key);
      }
      if (key !== null) this.going.delete(key);
      socket.deliver({ jsonrpc: "2.0", id: request.id, ...answer });
    };
    handle({ socket, answer: (result) => kept({ result }), refuse: (error) => kept({ error }) });
  }

  readonly handlers: { "request.status": Handler<"request.status"> } = {
    "request.status": ({ request_key }, { answer }) => {
      const first = this.first.get(request_key);
      const before = this.before.get(request_key);
      if (before) return answer({ outcome: before });
      if (!first) return answer({ outcome: "not_received" });
      answer({ outcome: "error" in first ? "refused" : "done" });
    },
  };
}
