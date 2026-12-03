// The model relay as Atlas's coding agent reaches it on this Mac: a forwarder on loopback in the
// app, one for each run of the job's OpenCode server, that takes its model calls with a key made
// for that run and sends them on to the engine's relay with the newest token the engine sent for the
// job (its start's, or a follow-up's). The token stays in the app's memory: nothing in the job's box
// (OpenCode, or the commands it runs) holds it, and a fresh one reaches the running coding agent at
// its next call (.scratch/coding-agents/issues/28-the-mac-box-holds.md).
import { randomBytes, timingSafeEqual } from "node:crypto";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import type { CodingRelay } from "../../contract/generated";

export interface RelayForwarder {
  /** What OpenCode is given as its relay: the forwarder's address, its key, and the API the
   * engine's relay takes the job's calls on. */
  relay: CodingRelay;
  /** Stops taking calls and ends those under way. */
  close(): Promise<void>;
}

/** Headers of a call the forwarder doesn't pass on: those of the connection itself, and the key
 * (as the Responses API or the Messages API sends it), which it replaces with the job's token. */
const NOT_PASSED = new Set([
  "host",
  "authorization",
  "x-api-key",
  "connection",
  "keep-alive",
  "content-length",
  "transfer-encoding",
  "upgrade",
  "te",
  "trailer",
  "proxy-authorization",
]);
/** Headers of the relay's answer it doesn't pass back: the connection's, and the encoding, which
 * `fetch` has already undone. */
const NOT_RETURNED = new Set([
  "connection",
  "keep-alive",
  "content-length",
  "transfer-encoding",
  "content-encoding",
]);

/** Where the forwarder sends a job's calls: the relay's address as the engine gave it, or, given
 * its path alone (an engine with no public address of its own: a Self-hosted Atlas), that path on
 * `engine`, the address this app reaches the engine at; null for a path while there is none. */
export function relayAddress(given: string, engine: string | null): string | null {
  if (/^https?:\/\//.test(given)) return given;
  return engine ? engine.replace(/\/+$/, "") + given : null;
}

/** A forwarder to the relay `current()` names with its token, read at each call; a call when it
 * names none is refused. */
export async function forwardRelay(current: () => CodingRelay | null): Promise<RelayForwarder> {
  const key = randomBytes(24).toString("base64url");
  const expected = Buffer.from(`Bearer ${key}`);
  const calls = new Set<AbortController>();
  const server = createServer((request, response) => {
    const apiKey = request.headers["x-api-key"];
    const given = Buffer.from(
      request.headers.authorization ?? (typeof apiKey === "string" ? `Bearer ${apiKey}` : ""),
    );
    if (given.length !== expected.length || !timingSafeEqual(given, expected)) {
      response.writeHead(401).end();
      return;
    }
    const relay = current();
    if (relay === null) {
      response.writeHead(503).end();
      return;
    }
    const call = new AbortController();
    calls.add(call);
    response.on("close", () => {
      call.abort();
      calls.delete(call);
    });
    void forward(request, response, relay, call.signal);
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  const address = server.address();
  const port = typeof address === "object" && address ? address.port : 0;
  return {
    relay: {
      base_url: `http://127.0.0.1:${port}`,
      token: key,
      wire: current()?.wire ?? "responses",
    },
    close: () =>
      new Promise((resolve) => {
        for (const call of calls) call.abort();
        server.close(() => resolve());
        server.closeAllConnections();
      }),
  };
}

/** One call sent on to the relay with the job's token, its answer streamed back as it comes. */
async function forward(
  request: IncomingMessage,
  response: ServerResponse,
  relay: CodingRelay,
  signal: AbortSignal,
): Promise<void> {
  try {
    const body = await bodyOf(request);
    const headers = new Headers();
    for (const [name, value] of Object.entries(request.headers)) {
      if (!NOT_PASSED.has(name) && typeof value === "string") headers.set(name, value);
    }
    headers.set("authorization", `Bearer ${relay.token}`);
    const method = request.method ?? "GET";
    const answer = await fetch(relay.base_url.replace(/\/$/, "") + (request.url ?? ""), {
      method,
      headers,
      ...(method === "GET" || method === "HEAD" ? {} : { body }),
      signal,
    });
    const returned: Record<string, string> = {};
    answer.headers.forEach((value, name) => {
      if (!NOT_RETURNED.has(name)) returned[name] = value;
    });
    response.writeHead(answer.status, returned);
    const reader = answer.body?.getReader();
    for (;;) {
      const read = reader ? await reader.read() : { done: true as const };
      if (read.done) break;
      response.write(read.value);
    }
    response.end();
  } catch (error) {
    if (signal.aborted) return;
    console.warn(`[coding-jobs] the model relay didn't answer a call: ${String(error)}`);
    if (!response.headersSent) response.writeHead(502);
    response.end();
  }
}

function bodyOf(request: IncomingMessage): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer) => chunks.push(chunk));
    request.on("end", () => resolve(Buffer.concat(chunks)));
    request.on("error", reject);
  });
}
