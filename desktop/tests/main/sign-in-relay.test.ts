// The sign-in relay, as the user's browser reaches it: while the app uses Atlas on another
// computer, the return of a consent page the app opened goes on to that Atlas's root, once, with
// the app's key, and the browser shows what Atlas answered; anything else reaches nothing.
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

let relay: SignInRelay | null = null;
afterEach(() => relay?.stop());

function world(connection: Connection | null = MAC_MINI) {
  const handedOn: { url: string; authorization: string | null }[] = [];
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
  });
  const browser = async (port: number, path: string) => {
    const page = await fetch(`http://127.0.0.1:${port}${path}`);
    return { status: page.status, text: await page.text() };
  };
  return { relay, handedOn, clock, engine, browser };
}

describe("the sign-in relay", () => {
  it("hands the return of a page the app opened on to the other computer's Atlas, once", async () => {
    const { relay, handedOn, browser } = world();
    const port = await relay.port();
    if (port === null) throw new Error("the relay should listen");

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
    const port = await relay.port();
    if (port === null) throw new Error("the relay should listen");
    relay.expect(CONSENT);

    const unknown = await browser(port, `/?code=c-1&state=v1.dana.${"b".repeat(64)}`);
    const elsewhere = await browser(port, `/oauth/callback?code=c-1&state=${STATE}`);
    relay.expect(CONSENT);
    clock.now += 10 * 60_000 + 1;
    const late = await browser(port, `/?code=c-1&state=${STATE}`);

    expect([unknown.status, elsewhere.status, late.status]).toEqual([400, 400, 400]);
    expect(handedOn).toEqual([]);
  });

  it("says so when the other computer's Atlas doesn't answer", async () => {
    const { relay, engine, browser } = world();
    const port = await relay.port();
    if (port === null) throw new Error("the relay should listen");
    engine.answer = () => Promise.reject(new TypeError("fetch failed"));
    relay.expect(CONSENT);

    const page = await browser(port, `/?code=c-1&state=${STATE}`);

    expect(page.status).toBe(502);
    expect(page.text).toContain("didn't answer");
  });

  it("doesn't listen where Atlas runs on this computer or Esoteria's server", async () => {
    const here = world({ serverUrl: "http://127.0.0.1:8700", token: "t", selfHosted: true });
    expect(await here.relay.port()).toBeNull();
    here.relay.stop();
    const hosted = world({ serverUrl: "https://atlas.esoteria.ai", token: "t" });
    expect(await hosted.relay.port()).toBeNull();
  });
});
