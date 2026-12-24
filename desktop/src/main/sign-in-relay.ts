// The sign-in relay: while the app uses Atlas on another computer, a sign-in through Esoteria's
// desktop app (Google, Microsoft, Slack) comes back to this computer's loopback, where the browser
// is and no engine listens. Main listens there, at a free port Linear has registered (8700 last)
// or else one the system picks, and hands each return of a consent page it opened on to that
// Atlas's root, which checks the state and exchanges the code as for a return of its own, and shows
// the browser that Atlas's page with its scripts off. An IT admin's return from Microsoft's admin
// link it answers itself
// (docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md).
// OpenRouter's no comes back without a state, so it goes on as a bare no while a page of
// OpenRouter's is open (docs/adr/2026-12-23-openrouter-connects-by-signing-in.md).
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { clientHeaders } from "../shared/client-version";
import { onThisComputer } from "../shared/where-atlas-runs";
import type { Connection } from "./connection";
import { RELAY_PAGE_POLICY, renderRelayPage } from "./sign-in-relay-page";

/** As long as the engine keeps a sign-in's link (`atlas.api.sign_ins`). */
const LINK_MS = 60 * 60_000;
/** The engine exchanges the code with the vendor before it answers. */
const HAND_ON_TIMEOUT_MS = 60_000;

/** How many ports the system picks before the relay gives up. */
const PICKS = 5;

/** The ports Esoteria's Linear app is registered at as `http://localhost:<port>`, which Linear
 * matches exactly (`atlas.native_connectors`). The relay tries them first, in order, so Linear
 * signs in through it too. 8700 is the installer's and comes last: the relay keeps its port until
 * the app quits, and an Atlas this computer starts later listens there. */
export const REGISTERED_PORTS: readonly number[] = [8701, 8702, 8703, 8704, 8705, 8700];

const EXPIRED = renderRelayPage({
  kind: "error",
  eyebrow: "Not connected",
  heading: "Sign-in link expired",
  text: "This link expired or was already used. Start again from Atlas.",
  hint: "You can close this tab.",
});
const UNREACHABLE = renderRelayPage({
  kind: "error",
  eyebrow: "Not connected",
  heading: "Atlas didn't answer",
  text: "Atlas on your other computer didn't answer, so it couldn't connect. Start again from Atlas.",
  hint: "You can close this tab.",
});
const APPROVED = renderRelayPage({
  kind: "connected",
  eyebrow: "Company approval",
  heading: "Approved",
  text: "Atlas is approved for your company. Your colleague can connect from Atlas now.",
  hint: "You can close this tab.",
});
const NOT_APPROVED = renderRelayPage({
  kind: "warning",
  eyebrow: "Company approval",
  heading: "Not approved",
  text: "Atlas isn't approved for your company, so your colleague can't connect it yet.",
  hint: "You can close this tab.",
});

export interface SignInRelayPorts {
  /** The Atlas the app connects to now (client.json). */
  connection(): Connection | null;
  fetch(url: string, init: RequestInit): Promise<Response>;
  now(): number;
  /** A line for the desktop's log; never with a code, a state or an ID. */
  log(line: string): void;
}

export interface SignInRelay {
  /** The port the relay takes returns at, listening from the first ask, while the app's Atlas is
   * a Self-hosted one on another computer; null where it runs on this computer or Esoteria's
   * server, whose sign-ins come back to it themselves. */
  port(): Promise<number | null>;
  /** Hand on the return of the sign-in whose consent page is `url` (by its state), once, within
   * the link's hour, to the Atlas the app connects to now. Nothing while the relay isn't
   * listening. */
  expect(url: string): void;
  stop(): void;
}

interface Listening {
  readonly servers: readonly Server[];
  readonly port: number;
}

interface Expected {
  readonly to: Connection;
  readonly until: number;
  readonly microsoft: boolean;
  /** Its page says no without the state, so a return with neither state nor code may be its. */
  readonly saysNoBare: boolean;
  readonly path: "/" | "/oauth/callback";
}

export function signInRelay(
  ports: SignInRelayPorts,
  tryFirst: readonly number[] = REGISTERED_PORTS,
): SignInRelay {
  const expected = new Map<string, Expected>();
  let listening: Promise<Listening> | null = null;
  /** Until when an IT admin's return is answered: a link after a Microsoft sign-in's return,
   * whose page may hand the user Microsoft's admin link. */
  let adminUntil = -Infinity;

  const handOn = async (request: IncomingMessage, response: ServerResponse): Promise<void> => {
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const port = request.socket.localPort;
    const host = request.headers.host;
    if (
      request.method !== "GET" ||
      (url.pathname !== "/" && url.pathname !== "/oauth/callback") ||
      (host !== `127.0.0.1:${port}` && host !== `localhost:${port}` && host !== `[::1]:${port}`)
    ) {
      send(response, 400, EXPIRED);
      return;
    }
    const said = url.searchParams;
    if (
      url.pathname === "/" &&
      said.get("admin_consent")?.toLowerCase() === "true" &&
      adminUntil >= ports.now()
    ) {
      // An IT admin back from Microsoft's admin link, whose state the app never opened. It carries
      // no code, so the relay says what Microsoft said and hands nothing on: an approval names
      // the company, a refusal its error. Anything else is turned away as an unknown return.
      const answer = said.get("error") ? NOT_APPROVED : said.get("tenant") ? APPROVED : null;
      if (answer !== null) {
        send(response, 200, answer);
        return;
      }
    }
    if (!said.has("state") && said.has("error")) {
      const refused = [...expected.values()].find(
        (each) => each.saysNoBare && each.until >= ports.now() && each.path === url.pathname,
      );
      if (refused) {
        // The sign-in stays: any page could send this, and the user may still approve.
        await answerFrom(refused, "?error=access_denied", response);
        return;
      }
    }
    const state = said.get("state") ?? "";
    const sign = expected.get(state);
    if (!sign || sign.until < ports.now() || sign.path !== url.pathname) {
      if (sign && sign.until < ports.now()) expected.delete(state);
      ports.log("[sign-in relay] a return no open sign-in expects was turned away");
      send(response, 400, EXPIRED);
      return;
    }
    expected.delete(state);
    if (sign.microsoft) adminUntil = ports.now() + LINK_MS;
    await answerFrom(sign, url.search, response);
  };

  const answerFrom = async (
    sign: Expected,
    search: string,
    response: ServerResponse,
  ): Promise<void> => {
    // A redirect would take the code to an address the user never chose.
    const answer = await ports
      .fetch(`${sign.to.serverUrl}${sign.path}${search}`, {
        headers: clientHeaders(sign.to.token),
        redirect: "error",
        signal: AbortSignal.timeout(HAND_ON_TIMEOUT_MS),
      })
      .catch((error: unknown) => {
        ports.log(`[sign-in relay] Atlas on the other computer didn't answer: ${why(error)}`);
        return null;
      });
    const body = answer ? await answer.text().catch(() => null) : null;
    if (answer === null || body === null) send(response, 502, UNREACHABLE);
    else send(response, answer.status, body);
  };

  const bind = (port: number, host: string) =>
    new Promise<Server>((resolve, reject) => {
      const server = createServer((request, response) => void handOn(request, response));
      server.once("error", reject);
      server.listen(port, host, () => resolve(server));
    });

  /** `port` (0: one the system picks) at both loopback addresses, as a browser may send
   * `localhost` to either, so another program holding it at `::1` can't take the return. A
   * computer with no IPv6 loopback has `127.0.0.1` alone. */
  const listenAt = async (port: number): Promise<Listening> => {
    const v4 = await bind(port, "127.0.0.1");
    const address = v4.address();
    const at = address !== null && typeof address !== "string" ? address.port : port;
    const v6 = await bind(at, "::1").catch((error: NodeJS.ErrnoException) => {
      if (error.code === "EADDRNOTAVAIL" || error.code === "EAFNOSUPPORT") return null;
      v4.close();
      throw error;
    });
    return { servers: v6 ? [v4, v6] : [v4], port: at };
  };

  const listen = async (): Promise<Listening> => {
    for (const port of tryFirst) {
      const taken = await listenAt(port).catch(() => null);
      if (taken) return taken;
    }
    // The system picks a port free at 127.0.0.1, which another program may hold at ::1.
    for (let tries = 1; ; tries++) {
      const picked = await listenAt(0).catch((error: unknown) => {
        if (tries === PICKS) throw error;
        return null;
      });
      if (picked) return picked;
    }
  };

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
      const parsed = URL.canParse(url) ? new URL(url) : null;
      const state = parsed?.searchParams.get("state") ?? null;
      if (!listening || !to || !parsed || !state) return;
      const now = ports.now();
      for (const [old, { until }] of expected) if (until < now) expected.delete(old);
      const microsoft = parsed.hostname === "login.microsoftonline.com";
      const saysNoBare = parsed.hostname === "openrouter.ai";
      const redirectUri =
        parsed.searchParams.get(saysNoBare ? "callback_url" : "redirect_uri") ?? "";
      const path =
        URL.canParse(redirectUri) && new URL(redirectUri).pathname === "/oauth/callback"
          ? "/oauth/callback"
          : "/";
      expected.set(state, { to, until: now + LINK_MS, microsoft, saysNoBare, path });
    },
    stop: () => {
      void listening
        ?.then(({ servers }) => {
          for (const server of servers) server.close();
        })
        .catch(() => undefined);
      listening = null;
      expected.clear();
      adminUntil = -Infinity;
    },
  };
}

/** Every page the browser gets here has its scripts off: it shows at this computer's loopback,
 * and the other computer's Atlas wrote it. */
function send(response: ServerResponse, status: number, body: string): void {
  response
    .writeHead(status, {
      "Content-Type": "text/html; charset=utf-8",
      "Content-Security-Policy": RELAY_PAGE_POLICY,
      "X-Content-Type-Options": "nosniff",
    })
    .end(body);
}

/** What went wrong reaching the other computer, by the error's kind and cause; a fetch's errors
 * name neither the address's query nor its key. */
function why(error: unknown): string {
  if (!(error instanceof Error)) return "unknown error";
  const cause = error.cause instanceof Error ? ` (${error.cause.message})` : "";
  return `${error.name}: ${error.message}${cause}`;
}
