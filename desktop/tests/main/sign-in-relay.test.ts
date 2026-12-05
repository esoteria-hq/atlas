// The sign-in relay, as the user's browser reaches it: while the app uses Atlas on another
// computer, the return of a consent page the app opened goes on to that Atlas's root, once, with
// the app's key, and the browser shows what Atlas answered, its scripts off; anything else reaches
// nothing and leaves the sign-in waiting.
import { createServer, request as httpRequest, type Server } from "node:http";
import { afterEach, describe, expect, it } from "vitest";
import { signInRelay, type SignInRelay } from "../../src/main/sign-in-relay";
import type { Connection } from "../../src/main/connection";

const MAC_MINI: Connection = {
  serverUrl: "http://100.64.0.9:8700",
  token: "tok",
  selfHosted: true,
};
const STATE = `v1.dana.${"a".repeat(64)}`;
const CONSENT = `https://accounts.google.com/o/oauth2/v2/auth?client_id=x&state=${STATE}`;
const MICROSOFT = `https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=x&state=${STATE}`;
/** The admin link's state, which the engine mints and the app never opens. */
const ADMIN = `v1.dana.${"c".repeat(64)}`;

let relay: SignInRelay | null = null;
const servers: Server[] = [];
afterEach(() => {
  relay?.stop();
  for (const server of servers.splice(0)) server.close();
});

/** A request as a browser, or a page the user has open, could send it, by method and Host. */
function raw(port: number, path: string, { method = "GET", host = `127.0.0.1:${port}` } = {}) {
  return new Promise<{ status: number; text: string; csp: string }>((resolve, reject) => {
    const sent = httpRequest({ port, path, method, headers: { host } }, (answer) => {
      let text = "";
      answer.on("data", (chunk: Buffer) => (text += chunk.toString()));
      answer.on("end", () =>
        resolve({
          status: answer.statusCode ?? 0,
          text,
          csp: String(answer.headers["content-security-policy"]),
        }),
      );
    });
    sent.on("error", reject);
    sent.end();
  });
}

/** A server on this computer's loopback answering every request with `status` and `headers`. */
function stand(status: number, headers: Record<string, string> = {}) {
  const heard: string[] = [];
  const server = createServer((request, response) => {
    heard.push(request.url ?? "");
    response.writeHead(status, headers).end("<h1>Connected</h1>");
  });
  servers.push(server);
  return new Promise<{ url: string; heard: string[] }>((resolve, reject) =>
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (address === null || typeof address === "string") reject(new Error("no port"));
      else resolve({ url: `http://127.0.0.1:${address.port}`, heard });
    }),
  );
}

function world(connection: Connection | null = MAC_MINI) {
  const handedOn: { url: string; authorization: string | null }[] = [];
  const logged: string[] = [];
  const clock = { now: 1_000_000 };
  const engine = {
    answer: (): Promise<Response> =>
      Promise.resolve(new Response("<h1>Connected</h1>", { status: 200 })),
  };
  relay = signInRelay({
    connection: () => connection,
    fetch: (url, init) => {
      handedOn.push({ url, authorization: new Headers(init.headers).get("authorization") });
      return engine.answer();
    },
    now: () => clock.now,
    log: (line) => logged.push(line),
  });
  const browser = async (port: number, path: string) => {
    const page = await fetch(`http://127.0.0.1:${port}${path}`);
    return { status: page.status, text: await page.text() };
  };
  return { relay, handedOn, logged, clock, engine, browser };
}

async function listening(relay: SignInRelay): Promise<number> {
  const port = await relay.port();
  if (port === null) throw new Error("the relay should listen");
  return port;
}

describe("the sign-in relay", () => {
  it("hands the return of a page the app opened on to the other computer's Atlas, once", async () => {
    const { relay, handedOn, browser } = world();
    const port = await listening(relay);

    relay.expect(CONSENT);
    const first = await browser(port, `/?code=c-1&state=${STATE}&scope=email`);
    const again = await browser(port, `/?code=c-1&state=${STATE}&scope=email`);

    expect(first).toEqual({ status: 200, text: "<h1>Connected</h1>" });
    expect(handedOn).toEqual([
      {
        url: `http://100.64.0.9:8700/?code=c-1&state=${STATE}&scope=email`,
        authorization: "Bearer tok",
      },
    ]);
    expect(again.status).toBe(400);
    expect(again.text).toContain("expired or was already used");
  });

  it("hands on nothing the app didn't open: another state, another path, a page run out", async () => {
    const { relay, handedOn, clock, browser } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const unknown = await browser(port, `/?code=c-1&state=v1.dana.${"b".repeat(64)}`);
    const elsewhere = await browser(port, `/oauth/callback?code=c-1&state=${STATE}`);
    relay.expect(CONSENT);
    clock.now += 10 * 60_000 + 1;
    const late = await browser(port, `/?code=c-1&state=${STATE}`);

    expect([unknown.status, elsewhere.status, late.status]).toEqual([400, 400, 400]);
    expect(handedOn).toEqual([]);
  });

  it("leaves the sign-in waiting through another path, method or host with its state", async () => {
    const { relay, handedOn, browser } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const turnedAway = [
      await raw(port, `/oauth/callback?code=c-1&state=${STATE}`),
      await raw(port, `/?code=c-1&state=${STATE}`, { method: "POST" }),
      await raw(port, `/?code=c-1&state=${STATE}`, { host: `rebound.example:${port}` }),
    ];
    const real = await browser(port, `/?code=c-1&state=${STATE}`);

    expect(turnedAway.map((page) => page.status)).toEqual([400, 400, 400]);
    expect(real).toEqual({ status: 200, text: "<h1>Connected</h1>" });
    expect(handedOn).toHaveLength(1);
  });

  it("takes the return at localhost too, as Microsoft sends it", async () => {
    const { relay, handedOn } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const page = await raw(port, `/?code=c-1&state=${STATE}`, { host: `localhost:${port}` });

    expect(page.status).toBe(200);
    expect(handedOn).toHaveLength(1);
  });

  it("shows the other computer's page with its scripts off", async () => {
    const { relay } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const page = await raw(port, `/?code=c-1&state=${STATE}`);

    expect(page.status).toBe(200);
    expect(page.csp).toBe("default-src 'none'; style-src 'unsafe-inline'");
  });

  it("says so, and logs a line without the code or state, when the other Atlas doesn't answer", async () => {
    const { relay, engine, logged, browser } = world();
    const port = await listening(relay);
    engine.answer = () => Promise.reject(new TypeError("fetch failed"));
    relay.expect(CONSENT);

    const page = await browser(port, `/?code=c-1&state=${STATE}`);

    expect(page.status).toBe(502);
    expect(page.text).toContain("didn't answer");
    expect(logged).toHaveLength(1);
    expect(logged[0]).toContain("didn't answer");
    expect(logged[0]).not.toContain("c-1");
    expect(logged[0]).not.toContain(STATE);
  });

  it("never follows the other computer's Atlas when it answers with a redirect", async () => {
    const elsewhere = await stand(200);
    const other = await stand(302, { location: `${elsewhere.url}/?code=c-1&state=${STATE}` });
    const logged: string[] = [];
    // Named by another host: the relay listens only while Atlas runs on another computer.
    const away = other.url.replace("127.0.0.1", "other.test");
    relay = signInRelay({
      connection: () => ({ serverUrl: away, token: "tok", selfHosted: true }),
      fetch: (url, init) => fetch(url.replace("other.test", "127.0.0.1"), init),
      now: () => 0,
      log: (line) => logged.push(line),
    });
    const port = await listening(relay);
    relay.expect(CONSENT);

    const page = await raw(port, `/?code=c-1&state=${STATE}`);

    expect(page.status).toBe(502);
    expect(other.heard).toHaveLength(1);
    expect(elsewhere.heard).toEqual([]);
    expect(logged).toHaveLength(1);
  });

  it("tells an IT admin back from Microsoft's admin link whether they approved Atlas", async () => {
    const { relay, handedOn, browser } = world();
    const port = await listening(relay);
    relay.expect(MICROSOFT);
    await browser(port, `/?error=access_denied&error_description=AADSTS90094&state=${STATE}`);

    const approved = await browser(port, `/?admin_consent=True&tenant=contoso&state=${ADMIN}`);
    const refused = await browser(
      port,
      `/?admin_consent=True&error=consent_required&error_description=AADSTS65004&state=${ADMIN}`,
    );

    expect(approved.status).toBe(200);
    expect(approved.text).toContain("<h1>Approved</h1>");
    expect(approved.text).toContain("Atlas is approved for your company.");
    expect(refused.status).toBe(200);
    expect(refused.text).toContain("<h1>Not approved</h1>");
    expect(refused.text).not.toContain("Atlas is approved");
    expect(handedOn).toHaveLength(1);
  });

  it("turns away an admin's return no Microsoft sign-in led to, or one without a company", async () => {
    const { relay, handedOn, clock, browser } = world();
    const port = await listening(relay);
    const approved = `/?admin_consent=True&tenant=contoso&state=${ADMIN}`;

    const noSignIn = await browser(port, approved);
    relay.expect(CONSENT);
    await browser(port, `/?code=c-1&state=${STATE}`);
    const afterGoogle = await browser(port, approved);
    relay.expect(MICROSOFT);
    await browser(port, `/?error=access_denied&error_description=AADSTS90094&state=${STATE}`);
    const noCompany = await browser(port, `/?admin_consent=True&state=${ADMIN}`);
    clock.now += 10 * 60_000 + 1;
    const late = await browser(port, approved);

    for (const page of [noSignIn, afterGoogle, noCompany, late]) {
      expect(page.status).toBe(400);
      expect(page.text).toContain("expired or was already used");
    }
    expect(handedOn).toHaveLength(2);
  });

  it("doesn't listen where Atlas runs on this computer or Esoteria's server", async () => {
    const here = world({ serverUrl: "http://127.0.0.1:8700", token: "t", selfHosted: true });
    expect(await here.relay.port()).toBeNull();
    here.relay.stop();
    const hosted = world({ serverUrl: "https://atlas.esoteria.ai", token: "t" });
    expect(await hosted.relay.port()).toBeNull();
  });
});
