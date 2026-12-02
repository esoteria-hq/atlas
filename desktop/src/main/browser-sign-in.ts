// Signing this computer in through the rep's browser (RFC 8252; the gateway's half is
// atlas/gateway/desktop_sign_in.py): a loopback address on 127.0.0.1, open only while it waits,
// a PKCE challenge, and the one-time code the browser brings back traded with the verifier for
// this computer's own desktop key, which `save` keeps (client.json). The rep's browser is where
// they sign in with Google or Microsoft and say yes for this computer.
import { createHash, randomBytes } from "node:crypto";
import { createServer, type Server } from "node:http";
import type { BrowserSignIn, SignInProvider } from "../preload/bridge";
import { isRecord } from "../shared/narrow";

export interface BrowserSignInPorts {
  /** Opens the rep's own browser at a page of the rep's server. */
  open(url: string): Promise<void>;
  /** Keeps the server and this computer's new key. */
  save(serverUrl: string, key: string): void;
  /** What the rep calls this computer: the Devices list names it so. */
  name(): Promise<string>;
  /** How long to wait for the browser; five minutes when not given. */
  waitMs?: number;
  /** The provider the rep chose in the app, so the browser goes straight to its sign-in. */
  provider?: SignInProvider;
  signal?: AbortSignal;
}

const PATH = "/atlas-signed-in";
const WAIT_MS = 5 * 60_000;
// Once signed in, the browser goes on to the Plan's page told it came from the app: paying there
// for an Account with no Plan yet, else "You're signed in, head back to the app". One visit.
const AFTER = "/plan?from=app";

export async function signInThroughBrowser(
  serverUrl: string,
  ports: BrowserSignInPorts,
): Promise<BrowserSignIn> {
  const verifier = randomBytes(48).toString("base64url");
  const state = randomBytes(16).toString("base64url");
  const challenge = createHash("sha256").update(verifier).digest("base64url");
  const loopback = await listen(`${serverUrl}${AFTER}`);
  try {
    const address = loopback.server.address();
    if (address === null || typeof address === "string") return "failed";
    const back = `http://127.0.0.1:${address.port}${PATH}`;
    const query = new URLSearchParams({ challenge, return: back, state, name: await ports.name() });
    if (ports.provider) query.set("provider", ports.provider);
    await ports.open(`${serverUrl}/desktop/authorize?${query}`);
    const code = await loopback.code(state, ports.waitMs ?? WAIT_MS, ports.signal);
    if (code === null) return "cancelled";
    const traded = await fetch(`${serverUrl}/desktop/token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ code, verifier, return: back }).toString(),
      signal: AbortSignal.timeout(15_000),
    }).catch(() => null);
    const answer: unknown = traded?.ok ? await traded.json() : null;
    const key = isRecord(answer) ? answer["key"] : undefined;
    if (typeof key !== "string" || !key) return "failed";
    ports.save(serverUrl, key);
    return "signed-in";
  } finally {
    loopback.server.close();
  }
}

/** A loopback server whose `code` resolves with the first code brought back with `state`, or
 * null once the wait runs out or is cancelled; the browser that brought it goes on to `after`. */
async function listen(after: string): Promise<{
  server: Server;
  code(state: string, waitMs: number, signal?: AbortSignal): Promise<string | null>;
}> {
  let hand: ((code: string | null) => void) | undefined;
  let expected = "";
  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const code = url.searchParams.get("code");
    if (url.pathname !== PATH || !code || url.searchParams.get("state") !== expected) {
      response.writeHead(400, { "Content-Type": "text/plain" }).end("Not this sign-in.");
      return;
    }
    response.writeHead(303, { Location: after }).end();
    hand?.(code);
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    server,
    code: (state, waitMs, signal) =>
      new Promise((resolve) => {
        // A cancel while the browser was opening has already fired; no listener would hear it.
        if (signal?.aborted) return resolve(null);
        expected = state;
        const timer = setTimeout(() => resolve(null), waitMs);
        const stop = () => {
          clearTimeout(timer);
          resolve(null);
        };
        signal?.addEventListener("abort", stop, { once: true });
        hand = (code) => {
          clearTimeout(timer);
          signal?.removeEventListener("abort", stop);
          resolve(code);
        };
      }),
  };
}
