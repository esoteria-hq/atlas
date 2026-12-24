// The sign-in relay, as the user's browser reaches it: while the app uses Atlas on another
// computer, the return of a consent page the app opened goes on to that Atlas's root, once, with
// the app's key, and the browser shows what Atlas answered, its scripts off; anything else reaches
// nothing and leaves the sign-in waiting. It takes a free port Linear has registered, 8700 last,
// so Linear signs in through it too, at both loopback addresses a browser may send `localhost` to.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { createServer, request as httpRequest, Server } from "node:http";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { REGISTERED_PORTS, signInRelay, type SignInRelay } from "../../src/main/sign-in-relay";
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
  vi.restoreAllMocks();
  relay?.stop();
  for (const server of servers.splice(0)) server.close();
});

/** A request as a browser, or a page the user has open, could send it, by method, Host and the
 * loopback address it went to. */
function raw(
  port: number,
  path: string,
  { method = "GET", host = `127.0.0.1:${port}`, to = "127.0.0.1" } = {},
) {
  return new Promise<{
    status: number;
    text: string;
    csp: string;
    nosniff: string;
  }>((resolve, reject) => {
    const sent = httpRequest({ host: to, port, path, method, headers: { host } }, (answer) => {
      let text = "";
      answer.on("data", (chunk: Buffer) => (text += chunk.toString()));
      answer.on("end", () =>
        resolve({
          status: answer.statusCode ?? 0,
          text,
          csp: String(answer.headers["content-security-policy"]),
          nosniff: String(answer.headers["x-content-type-options"]),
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

/** Another program holding `port` (0: one the system picks) on `host`, kept until the test ends. */
function occupy(host: string, port = 0) {
  const server = createServer((_request, response) => response.end("someone else"));
  servers.push(server);
  return new Promise<number>((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, host, () => {
      const address = server.address();
      if (address === null || typeof address === "string") reject(new Error("no port"));
      else resolve(address.port);
    });
  });
}

/** A free port standing in for each of Linear's registered ones, in the relay's order, so the
 * tests leave 8700 and its neighbours alone. */
async function standIns(): Promise<{
  tryFirst: number[];
  at: (registered: number) => number;
}> {
  const held = await Promise.all(REGISTERED_PORTS.map(() => occupy("127.0.0.1")));
  const opened = servers.splice(-held.length);
  await Promise.all(opened.map((server) => new Promise((done) => server.close(done))));
  const at = (registered: number) => {
    const port = held[REGISTERED_PORTS.indexOf(registered)];
    if (port === undefined) throw new Error(`${registered} isn't a registered port`);
    return port;
  };
  return { tryFirst: held, at };
}

const ipv6Loopback = await occupy("::1").then(
  () => true,
  () => false,
);
for (const server of servers.splice(0)) server.close();

function world(connection: Connection | null = MAC_MINI, tryFirst: readonly number[] = []) {
  const handedOn: { url: string; authorization: string | null }[] = [];
  const logged: string[] = [];
  const clock = { now: 1_000_000 };
  const engine = {
    answer: (): Promise<Response> =>
      Promise.resolve(new Response("<h1>Connected</h1>", { status: 200 })),
  };
  relay = signInRelay(
    {
      connection: () => connection,
      fetch: (url, init) => {
        handedOn.push({
          url,
          authorization: new Headers(init.headers).get("authorization"),
        });
        return engine.answer();
      },
      now: () => clock.now,
      log: (line) => logged.push(line),
    },
    tryFirst,
  );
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

/** The engine's `PAGE_STYLE` read straight from `atlas/sign_in_return.py` without Python, so CI's
 * node-only desktop jobs catch any style or CSP hash drift between engine and relay. */
function enginePageStyle(): string {
  const source = readFileSync(join(__dirname, "../../../atlas/sign_in_return.py"), "utf8").replace(
    /\r\n/g,
    "\n",
  );
  const block = /^_STYLE = \(\n([\s\S]*?)\n\)/m.exec(source)?.[1];
  if (!block) throw new Error("could not find _STYLE in atlas/sign_in_return.py");
  return [...block.matchAll(/"((?:[^"\\]|\\.)*)"/g)]
    .map(([, chunk]) => {
      const parsed: unknown = JSON.parse(`"${chunk}"`);
      if (typeof parsed !== "string") throw new Error("expected string literal in _STYLE");
      return parsed;
    })
    .join("");
}

function sha256Source(style: string): string {
  return `'sha256-${createHash("sha256").update(style).digest("base64")}'`;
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
    clock.now += 60 * 60_000 + 1;
    const late = await browser(port, `/?code=c-1&state=${STATE}`);

    expect([unknown.status, elsewhere.status, late.status]).toEqual([400, 400, 400]);
    expect(handedOn).toEqual([]);
  });

  it("still hands on a sign-in just short of an hour old", async () => {
    const { relay, handedOn, clock, browser } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);
    clock.now += 60 * 60_000 - 1;

    const ok = await browser(port, `/?code=c-1&state=${STATE}`);

    expect(ok).toEqual({ status: 200, text: "<h1>Connected</h1>" });
    expect(handedOn).toHaveLength(1);
  });

  it("leaves the sign-in waiting through another path, method or host with its state", async () => {
    const { relay, handedOn, browser } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const turnedAway = [
      await raw(port, `/oauth/callback?code=c-1&state=${STATE}`),
      await raw(port, `/?code=c-1&state=${STATE}`, { method: "POST" }),
      await raw(port, `/?code=c-1&state=${STATE}`, {
        host: `rebound.example:${port}`,
      }),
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

    const page = await raw(port, `/?code=c-1&state=${STATE}`, {
      host: `localhost:${port}`,
    });

    expect(page.status).toBe(200);
    expect(handedOn).toHaveLength(1);
  });

  it("shows the other computer's page with its scripts off", async () => {
    const { relay } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const page = await raw(port, `/?code=c-1&state=${STATE}`);

    expect(page.status).toBe(200);
    expect(page.csp).toContain("default-src 'none'");
    expect(page.csp).not.toContain("'unsafe-inline'");
    expect(page.nosniff).toBe("nosniff");
  });

  it("styles its own page by the style's hash, as the engine's page is styled", async () => {
    const { relay } = world();
    const port = await listening(relay);

    const page = await raw(port, `/?code=c-1&state=${STATE}`);

    const [, style] = /<style>(.*?)<\/style>/s.exec(page.text) ?? [];
    expect(style).toBeTruthy();
    const hash = createHash("sha256")
      .update(style ?? "")
      .digest("base64");
    expect(page.status).toBe(400);
    expect(page.csp).toContain(`style-src 'sha256-${hash}'`);
    expect(page.csp).not.toContain("'unsafe-inline'");
  });

  it("matches the engine's Brand v6.6 PAGE_STYLE byte-for-byte so relayed pages render styled", async () => {
    const style = enginePageStyle();
    const expectedHash = sha256Source(style);
    const { relay, engine } = world();
    engine.answer = () =>
      Promise.resolve(
        new Response(
          "<!doctype html><html lang='en'><head><meta charset='utf-8'>" +
            "<meta name='color-scheme' content='light dark'>" +
            `<style>${style}</style></head>` +
            "<body><div class='stage'><main class='sheet'><h1>Google is ready</h1></main></div></body></html>",
          { status: 200 },
        ),
      );
    const port = await listening(relay);

    const fallback = await raw(port, `/?code=c-1&state=${STATE}`);
    const [, relayStyle] = /<style>(.*?)<\/style>/s.exec(fallback.text) ?? [];
    expect(relayStyle).toBe(style);
    expect(fallback.csp).toContain(`style-src ${expectedHash}`);

    relay.expect(CONSENT);
    const relayed = await raw(port, `/?code=c-1&state=${STATE}`);
    expect(relayed.status).toBe(200);
    expect(relayed.text).toContain(`<style>${style}</style>`);
    expect(relayed.csp).toContain(`style-src ${expectedHash}`);
    expect(relayed.csp).not.toContain("'unsafe-inline'");
  });

  it("renders all fallback pages in Brand v6.6 with dark-mode support and no scripts or inline styles", async () => {
    const expectedHash = sha256Source(enginePageStyle());
    const { relay, engine } = world();
    const port = await listening(relay);

    const expired = await raw(port, `/?code=c-1&state=${STATE}`);

    engine.answer = () => Promise.reject(new TypeError("fetch failed"));
    relay.expect(CONSENT);
    const unreachable = await raw(port, `/?code=c-1&state=${STATE}`);

    engine.answer = () => Promise.resolve(new Response("<h1>Blocked</h1>", { status: 200 }));
    relay.expect(MICROSOFT);
    await raw(port, `/?error=access_denied&error_description=AADSTS90094&state=${STATE}`);
    const approved = await raw(port, `/?admin_consent=True&tenant=contoso&state=${ADMIN}`);
    const notApproved = await raw(
      port,
      `/?admin_consent=True&error=consent_required&error_description=AADSTS65004&state=${ADMIN}`,
    );

    const cases = [
      {
        name: "expired",
        page: expired,
        status: 400,
        heading: "Sign-in link expired",
        lead: "This link expired or was already used. Start again from Atlas.",
        eyebrowClass: "eyebrow warn",
        wireClass: "wire warn",
        nodeClass: "node error",
      },
      {
        name: "unreachable",
        page: unreachable,
        status: 502,
        heading: "Atlas didn't answer",
        lead: "Atlas on your other computer didn't answer, so it couldn't connect. Start again from Atlas.",
        eyebrowClass: "eyebrow warn",
        wireClass: "wire warn",
        nodeClass: "node error",
      },
      {
        name: "approved",
        page: approved,
        status: 200,
        heading: "Approved",
        lead: "Atlas is approved for your company. Your colleague can connect from Atlas now.",
        eyebrowClass: "eyebrow",
        wireClass: "wire",
        nodeClass: "node",
      },
      {
        name: "notApproved",
        page: notApproved,
        status: 200,
        heading: "Not approved",
        lead: "Atlas isn't approved for your company, so your colleague can't connect it yet.",
        eyebrowClass: "eyebrow warn",
        wireClass: "wire warn",
        nodeClass: "node warn",
      },
    ];

    for (const c of cases) {
      expect(c.page.status, c.name).toBe(c.status);
      expect(c.page.csp, c.name).toContain(`style-src ${expectedHash}`);
      expect(c.page.text, c.name).toContain("<meta name='color-scheme' content='light dark'>");
      expect(c.page.text, c.name).toContain("@media (prefers-color-scheme:dark)");
      expect(c.page.text, c.name).toContain("<div class='stage'><main class='sheet'>");
      expect(c.page.text, c.name).toContain(
        "<div class='bridge'><div class='tile'><svg class='mark'",
      );
      expect(c.page.text, c.name).toContain(
        `<span class='${c.wireClass}' aria-hidden='true'></span>`,
      );
      expect(c.page.text, c.name).toContain(`<div class='${c.nodeClass}' aria-hidden='true'>`);
      expect(c.page.text, c.name).toContain(`<p class='${c.eyebrowClass}'>`);
      expect(c.page.text, c.name).toContain(`<h1>${c.heading}</h1>`);
      expect(c.page.text, c.name).toContain(`<p class='lead'>${c.lead}</p>`);
      expect(c.page.text, c.name).toContain("<p class='foot-hint'>You can close this tab.</p>");
      expect(c.page.text, c.name).toContain("<div class='brand-foot' aria-hidden='true'>");
      expect(c.page.text.toLowerCase(), c.name).not.toContain("<script");
      expect(c.page.text, c.name).not.toMatch(/\sstyle=/i);
    }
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
    const other = await stand(302, {
      location: `${elsewhere.url}/?code=c-1&state=${STATE}`,
    });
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
    clock.now += 60 * 60_000 + 1;
    const late = await browser(port, approved);

    for (const page of [noSignIn, afterGoogle, noCompany, late]) {
      expect(page.status).toBe(400);
      expect(page.text).toContain("expired or was already used");
    }
    expect(handedOn).toHaveLength(2);
  });

  it("tries 8701 through 8705 first and 8700, the installer's port, last", () => {
    expect(REGISTERED_PORTS).toEqual([8701, 8702, 8703, 8704, 8705, 8700]);
  });

  it("takes 8701 when it is free, leaving 8700 to an Atlas this computer starts later", async () => {
    const { tryFirst, at } = await standIns();
    const { relay } = world(MAC_MINI, tryFirst);

    expect(await relay.port()).toBe(at(8701));
  });

  it("takes 8700 only when 8701 through 8705 are held", async () => {
    const { tryFirst, at } = await standIns();
    for (const port of [8701, 8702, 8703, 8704, 8705]) await occupy("127.0.0.1", at(port));
    const { relay } = world(MAC_MINI, tryFirst);

    expect(await relay.port()).toBe(at(8700));
  });

  it.skipIf(!ipv6Loopback)(
    "skips a registered port another program holds at ::1 alone, where localhost may go",
    async () => {
      const { tryFirst, at } = await standIns();
      await occupy("::1", at(8701));
      const { relay } = world(MAC_MINI, tryFirst);

      expect(await relay.port()).toBe(at(8702));
    },
  );

  it("takes a port the system picks when every registered port is held", async () => {
    const { tryFirst } = await standIns();
    for (const port of tryFirst) await occupy("127.0.0.1", port);
    const { relay, handedOn, browser } = world(MAC_MINI, tryFirst);

    const port = await listening(relay);
    relay.expect(CONSENT);
    const page = await browser(port, `/?code=c-1&state=${STATE}`);

    expect(tryFirst).not.toContain(port);
    expect(page.status).toBe(200);
    expect(handedOn).toHaveLength(1);
  });

  it.skipIf(!ipv6Loopback)(
    "picks another port when the one the system picked is held at ::1 by another program",
    async () => {
      const { tryFirst } = await standIns();
      for (const port of tryFirst) await occupy("127.0.0.1", port);
      const listen = Server.prototype.listen;
      const squatted: number[] = [];
      vi.spyOn(Server.prototype, "listen").mockImplementation(function (
        this: Server,
        ...args: unknown[]
      ) {
        const [port, host] = args;
        if (host !== "::1" || squatted.length > 0) {
          return listen.apply(this, args as Parameters<Server["listen"]>);
        }
        squatted.push(port as number);
        const squatter = createServer((_request, response) => response.end("someone else"));
        servers.push(squatter);
        return listen.call(squatter, { port, host: "::1" }, () =>
          listen.apply(this, args as Parameters<Server["listen"]>),
        ) as unknown as Server;
      });
      const { relay, handedOn } = world(MAC_MINI, tryFirst);

      const port = await listening(relay);
      relay.expect(CONSENT);
      const page = await raw(port, `/?code=c-1&state=${STATE}`, {
        host: `localhost:${port}`,
        to: "::1",
      });

      expect(squatted).toHaveLength(1);
      expect(port).not.toBe(squatted[0]);
      expect(page.status).toBe(200);
      expect(handedOn).toHaveLength(1);
    },
  );

  it.skipIf(!ipv6Loopback)("takes a return to localhost that went to ::1", async () => {
    const { relay, handedOn } = world(MAC_MINI, (await standIns()).tryFirst);
    const port = await listening(relay);
    relay.expect(CONSENT);

    const page = await raw(port, `/?code=c-1&state=${STATE}`, {
      host: `localhost:${port}`,
      to: "::1",
    });

    expect(page.status).toBe(200);
    expect(handedOn).toHaveLength(1);
  });

  it.skipIf(!ipv6Loopback)("takes a return sent to [::1] by its address", async () => {
    const { relay, handedOn } = world();
    const port = await listening(relay);
    relay.expect(CONSENT);

    const page = await raw(port, `/?code=c-1&state=${STATE}`, {
      host: `[::1]:${port}`,
      to: "::1",
    });

    expect(page.status).toBe(200);
    expect(handedOn).toHaveLength(1);
  });

  it("relays /oauth/callback for own-app and custom MCP sign-ins and rejects mismatched paths", async () => {
    const { relay, handedOn } = world();
    const port = await listening(relay);
    const ownConsent =
      `https://api.notion.com/v1/oauth/authorize?client_id=x&state=${STATE}` +
      `&redirect_uri=${encodeURIComponent(`http://localhost:${port}/oauth/callback`)}`;
    relay.expect(ownConsent);

    // Mismatched root path is rejected and does not consume the pending sign-in.
    const wrong = await raw(port, `/?code=c-1&state=${STATE}`);
    expect(wrong.status).toBe(400);
    expect(handedOn).toHaveLength(0);

    const ok = await raw(port, `/oauth/callback?code=c-1&state=${STATE}`, {
      host: `localhost:${port}`,
    });
    expect(ok.status).toBe(200);
    expect(handedOn).toEqual([
      {
        url: `${MAC_MINI.serverUrl}/oauth/callback?code=c-1&state=${STATE}`,
        authorization: `Bearer ${MAC_MINI.token}`,
      },
    ]);

    // A built-in consent expecting root rejects /oauth/callback.
    relay.expect(CONSENT);
    const wrongCallback = await raw(port, `/oauth/callback?code=c-2&state=${STATE}`);
    expect(wrongCallback.status).toBe(400);
    expect(handedOn).toHaveLength(1);
  });

  describe("OpenRouter's page, which makes Atlas a key for pictures", () => {
    const back = encodeURIComponent("http://localhost:8701/oauth/callback");
    const APPROVAL = `https://openrouter.ai/auth?callback_url=${back}&state=${STATE}`;

    it("comes back at the address it was told", async () => {
      const { relay, handedOn, browser } = world();
      const port = await listening(relay);
      relay.expect(APPROVAL);

      const first = await browser(port, `/oauth/callback?code=c-1&state=${STATE}`);

      expect(first.status).toBe(200);
      expect(handedOn.map((each) => each.url)).toEqual([
        `http://100.64.0.9:8700/oauth/callback?code=c-1&state=${STATE}`,
      ]);
    });

    it("hands on a no, which names no sign-in, and still takes the approval", async () => {
      const { relay, handedOn, browser } = world();
      const port = await listening(relay);
      relay.expect(APPROVAL);

      const no = await browser(port, "/oauth/callback?error=access_denied&code=not-handed-on");
      const yes = await browser(port, `/oauth/callback?code=c-1&state=${STATE}`);

      expect([no.status, yes.status]).toEqual([200, 200]);
      expect(handedOn.map((each) => each.url)).toEqual([
        "http://100.64.0.9:8700/oauth/callback?error=access_denied",
        `http://100.64.0.9:8700/oauth/callback?code=c-1&state=${STATE}`,
      ]);
    });

    it("turns away a no while no page of OpenRouter's is open", async () => {
      const { relay, handedOn, clock, browser } = world();
      const port = await listening(relay);
      relay.expect(CONSENT);
      const another = await browser(port, "/oauth/callback?error=access_denied");
      relay.expect(APPROVAL);
      clock.now += 60 * 60_000 + 1;
      const late = await browser(port, "/oauth/callback?error=access_denied");

      expect([another.status, late.status]).toEqual([400, 400]);
      expect(handedOn).toEqual([]);
    });
  });

  it("doesn't listen where Atlas runs on this computer or Esoteria's server", async () => {
    const here = world({
      serverUrl: "http://127.0.0.1:8700",
      token: "t",
      selfHosted: true,
    });
    expect(await here.relay.port()).toBeNull();
    here.relay.stop();
    const hosted = world({
      serverUrl: "https://atlas.esoteria.ai",
      token: "t",
    });
    expect(await hosted.relay.port()).toBeNull();
  });
});
