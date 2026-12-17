// Atlas Context MCP bridge on this computer: a loopback HTTP forwarder in the app that holds
// the engine's MCP endpoint and job bearer token outside the sandbox, handing the sandboxed
// coding harness a throwaway loopback URL and local bearer key.
import { randomBytes, timingSafeEqual } from "node:crypto";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import type { CodingMcpBridge } from "../../contract/generated";
import { mainFetch } from "../network";

interface McpForwarder {
  /** What the coding harness is given as its Atlas MCP server: loopback `/mcp` URL and local
   * key. */
  mcp: CodingMcpBridge;
  /** Stops taking calls and aborts those in flight. */
  close(): Promise<void>;
}

const NOT_PASSED = new Set([
  "host",
  "authorization",
  "connection",
  "keep-alive",
  "content-length",
  "transfer-encoding",
  "upgrade",
  "te",
  "trailer",
  "origin",
  "cookie",
  "cookie2",
  "set-cookie",
]);

function canForwardHeader(name: string): boolean {
  const lower = name.toLowerCase();
  return !NOT_PASSED.has(lower) && !lower.startsWith("sec-") && !lower.startsWith("proxy-");
}

const NOT_RETURNED = new Set([
  "connection",
  "keep-alive",
  "content-length",
  "transfer-encoding",
  "content-encoding",
]);

/** Resolves an engine MCP URL (absolute or engine-relative path) against the connected engine
 * URL. */
export function mcpAddress(given: string, engine: string | null): string | null {
  if (/^https?:\/\//.test(given)) return given;
  return engine ? engine.replace(/\/+$/, "") + given : null;
}

/** Starts a loopback HTTP forwarder to the MCP endpoint `current()` returns on each request. */
export async function forwardMcp(current: () => CodingMcpBridge | null): Promise<McpForwarder> {
  const key = randomBytes(24).toString("base64url");
  const expected = Buffer.from(`Bearer ${key}`);
  const calls = new Set<AbortController>();
  const server = createServer((request, response) => {
    const given = Buffer.from(request.headers.authorization ?? "");
    if (given.length !== expected.length || !timingSafeEqual(given, expected)) {
      response.writeHead(401).end();
      return;
    }
    const upstream = current();
    if (upstream === null) {
      response.writeHead(503).end();
      return;
    }
    const call = new AbortController();
    calls.add(call);
    response.on("close", () => {
      call.abort();
      calls.delete(call);
    });
    void forward(request, response, upstream, call.signal);
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  const address = server.address();
  const port = typeof address === "object" && address ? address.port : 0;
  return {
    mcp: {
      url: `http://127.0.0.1:${port}/mcp`,
      token: key,
    },
    close: () =>
      new Promise((resolve) => {
        for (const call of calls) call.abort();
        server.close(() => resolve());
        server.closeAllConnections();
      }),
  };
}

function targetUrl(upstreamUrl: string, rawPath: string): string {
  const base = upstreamUrl.replace(/\/+$/, "");
  if (!rawPath || rawPath === "/" || rawPath === "/mcp") return base;
  if (rawPath.startsWith("/mcp?")) return base + rawPath.slice(4);
  if (rawPath.startsWith("/mcp/")) return base + rawPath.slice(4);
  return base + rawPath;
}

async function forward(
  request: IncomingMessage,
  response: ServerResponse,
  upstream: CodingMcpBridge,
  signal: AbortSignal,
): Promise<void> {
  try {
    const body = await bodyOf(request);
    const headers = new Headers();
    for (const [name, value] of Object.entries(request.headers)) {
      if (canForwardHeader(name) && typeof value === "string") headers.set(name, value);
    }
    headers.set("authorization", `Bearer ${upstream.token}`);
    const method = request.method ?? "POST";
    const answer = await mainFetch(targetUrl(upstream.url, request.url ?? ""), {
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
    console.warn(`[coding-jobs] the Atlas MCP bridge didn't answer a call: ${String(error)}`);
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
