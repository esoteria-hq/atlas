// The sign-in relay: while the app uses Atlas on another computer, a sign-in through Esoteria's
// desktop app (Google, Microsoft, Slack) comes back to this computer's loopback, where the browser
// is and no engine listens. Main listens there on a port the system picks and hands each return of
// a consent page it opened on to that Atlas's root, which checks the state and exchanges the code
// as for a return of its own
// (docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md).
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { clientHeaders } from "../shared/client-version";
import { onThisComputer } from "../shared/where-atlas-runs";
import type { Connection } from "./connection";

/** As long as the engine keeps a sign-in's link (`atlas.api.sign_ins`). */
const LINK_MS = 10 * 60_000;
/** The engine exchanges the code with the vendor before it answers. */
const HAND_ON_TIMEOUT_MS = 60_000;

const EXPIRED = page("This link expired or was already used. Start again from Atlas.");
const UNREACHABLE = page(
  "Atlas on your other computer didn't answer, so it couldn't connect. Start again from Atlas.",
);

export interface SignInRelayPorts {
  /** The Atlas the app connects to now (client.json). */
  connection(): Connection | null;
  fetch(url: string, init: RequestInit): Promise<Response>;
  now(): number;
}

export interface SignInRelay {
  /** The port the relay takes returns at, listening from the first ask, while the app's Atlas is
   * a Self-hosted one on another computer; null where it runs on this computer or Esoteria's
   * server, whose sign-ins come back to it themselves. */
  port(): Promise<number | null>;
  /** Hand on the return of the sign-in whose consent page is `url` (by its state), once, within
   * the link's 10 minutes, to the Atlas the app connects to now. Nothing while the relay isn't
   * listening. */
  expect(url: string): void;
  stop(): void;
}

interface Expected {
  readonly to: Connection;
  readonly until: number;
}

export function signInRelay(ports: SignInRelayPorts): SignInRelay {
  const expected = new Map<string, Expected>();
  let listening: Promise<{ server: Server; port: number }> | null = null;

  const handOn = async (request: IncomingMessage, response: ServerResponse): Promise<void> => {
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const state = url.searchParams.get("state") ?? "";
    const sign = expected.get(state);
    expected.delete(state);
    if (request.method !== "GET" || url.pathname !== "/" || !sign || sign.until < ports.now()) {
      send(response, 400, EXPIRED);
      return;
    }
    const answer = await ports
      .fetch(`${sign.to.serverUrl}/${url.search}`, {
        headers: clientHeaders(sign.to.token),
        signal: AbortSignal.timeout(HAND_ON_TIMEOUT_MS),
      })
      .catch(() => null);
    const body = answer ? await answer.text().catch(() => null) : null;
    if (answer === null || body === null) send(response, 502, UNREACHABLE);
    else send(response, answer.status, body);
  };

  const listen = () =>
    new Promise<{ server: Server; port: number }>((resolve, reject) => {
      const server = createServer((request, response) => void handOn(request, response));
      server.once("error", reject);
      server.listen(0, "127.0.0.1", () => {
        const address = server.address();
        if (address === null || typeof address === "string") reject(new Error("no port"));
        else resolve({ server, port: address.port });
      });
    });

  return {
    port: async () => {
      const to = ports.connection();
      if (!to?.selfHosted || onThisComputer(to.serverUrl)) return null;
      listening ??= listen();
      try {
        return (await listening).port;
      } catch {
        listening = null;
        return null;
      }
    },
    expect: (url) => {
      const to = ports.connection();
      const state = URL.canParse(url) ? new URL(url).searchParams.get("state") : null;
      if (!listening || !to || !state) return;
      const now = ports.now();
      for (const [old, { until }] of expected) if (until < now) expected.delete(old);
      expected.set(state, { to, until: now + LINK_MS });
    },
    stop: () => {
      void listening?.then(({ server }) => server.close()).catch(() => undefined);
      listening = null;
      expected.clear();
    },
  };
}

function send(response: ServerResponse, status: number, body: string): void {
  response.writeHead(status, { "Content-Type": "text/html; charset=utf-8" }).end(body);
}

/** The browser's page when the relay answers itself, in the look of the engine's
 * (`atlas.sign_in_return.Page`). */
function page(text: string): string {
  return (
    "<!doctype html><html><head><meta charset='utf-8'><title>Atlas</title>" +
    "<meta name='viewport' content='width=device-width, initial-scale=1'>" +
    "<style>body{font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;" +
    "padding:0 1rem;color:#1a1a1a;overflow-wrap:anywhere}</style></head>" +
    `<body><h1>Not connected</h1><p>${text}</p></body></html>`
  );
}
