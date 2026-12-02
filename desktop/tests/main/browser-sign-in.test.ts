// Signing this computer in through the rep's browser: main listens on 127.0.0.1 only while it
// waits, sends the browser to the gateway with a PKCE challenge, takes the one-time code the
// browser brings back, trades it with the verifier for this computer's own key, and saves it.
import { createHash } from "node:crypto";
import { afterEach, describe, expect, it, vi } from "vitest";
import { signInThroughBrowser } from "../../src/main/browser-sign-in";

const SERVER = "https://atlas.esoteria.ai";
const realFetch = globalThis.fetch;

afterEach(() => vi.unstubAllGlobals());

/** The gateway's token endpoint, checking the verifier against the challenge the browser saw. */
function gateway(answer: { status: number; body?: unknown }) {
  const trades: URLSearchParams[] = [];
  const fetch = vi.fn(async (url: string | URL, init?: RequestInit) => {
    if (String(url) !== `${SERVER}/desktop/token`) return realFetch(url, init);
    trades.push(new URLSearchParams(String(init?.body)));
    return new Response(JSON.stringify(answer.body ?? {}), { status: answer.status });
  });
  vi.stubGlobal("fetch", fetch);
  return trades;
}

/** The rep's browser: it goes where main sent it, the rep says yes, and the gateway sends it on
 * to the app's loopback address with `code` (and the state, unless `state` is given). */
function browser(code = "one-time", state?: string) {
  const seen: URL[] = [];
  const open = vi.fn(async (url: string) => {
    const asked = new URL(url);
    seen.push(asked);
    const back = new URL(asked.searchParams.get("return") ?? "");
    back.searchParams.set("code", code);
    back.searchParams.set("state", state ?? asked.searchParams.get("state") ?? "");
    setTimeout(() => void realFetch(back), 5);
  });
  return { open, seen };
}

describe("signing in through the browser", () => {
  it("sends the browser to the gateway with a challenge, a loopback return and the computer's name", async () => {
    const trades = gateway({ status: 200, body: { key: "mac-key", device_id: "dev_1" } });
    const rep = browser();
    const save = vi.fn();

    const outcome = await signInThroughBrowser(SERVER, {
      open: rep.open,
      save,
      name: async () => "Priya's MacBook",
    });

    expect(outcome).toBe("signed-in");
    const [asked] = rep.seen;
    expect(`${asked?.origin}${asked?.pathname}`).toBe(`${SERVER}/desktop/authorize`);
    expect(asked?.searchParams.get("name")).toBe("Priya's MacBook");
    expect(asked?.searchParams.get("return")).toMatch(
      /^http:\/\/127\.0\.0\.1:\d+\/atlas-signed-in$/,
    );
    const [trade] = trades;
    const verifier = trade?.get("verifier") ?? "";
    const challenge = createHash("sha256").update(verifier).digest("base64url");
    expect(asked?.searchParams.get("challenge")).toBe(challenge);
    expect(trade?.get("code")).toBe("one-time");
    expect(trade?.get("return")).toBe(asked?.searchParams.get("return"));
    expect(save).toHaveBeenCalledWith(SERVER, "mac-key");
  });

  it("names the provider the rep chose, so the browser goes straight to it", async () => {
    gateway({ status: 200, body: { key: "mac-key", device_id: "dev_1" } });
    const rep = browser();

    await signInThroughBrowser(SERVER, {
      open: rep.open,
      save: vi.fn(),
      name: async () => "Priya's MacBook",
      provider: "microsoft",
    });

    expect(rep.seen[0]?.searchParams.get("provider")).toBe("microsoft");
  });

  it("once signed in, the browser goes on to the Plan's page told it came from the app", async () => {
    gateway({ status: 200, body: { key: "mac-key", device_id: "dev_1" } });
    const landed: Response[] = [];
    const open = vi.fn(async (url: string) => {
      const asked = new URL(url);
      const back = new URL(asked.searchParams.get("return") ?? "");
      back.searchParams.set("code", "one-time");
      back.searchParams.set("state", asked.searchParams.get("state") ?? "");
      setTimeout(() => void realFetch(back, { redirect: "manual" }).then((r) => landed.push(r)), 5);
    });

    await signInThroughBrowser(SERVER, { open, save: vi.fn(), name: async () => "Mac" });

    await vi.waitFor(() => expect(landed).toHaveLength(1));
    expect(landed[0]?.status).toBe(303);
    expect(landed[0]?.headers.get("location")).toBe(`${SERVER}/plan?from=app`);
  });

  it("a code brought back with another state is not this sign-in's", async () => {
    const trades = gateway({ status: 200, body: { key: "mac-key", device_id: "dev_1" } });
    const save = vi.fn();

    const outcome = await signInThroughBrowser(SERVER, {
      open: browser("forged", "someone-elses").open,
      save,
      name: async () => "Mac",
      waitMs: 300,
    });

    expect(outcome).toBe("cancelled");
    expect(trades).toEqual([]);
    expect(save).not.toHaveBeenCalled();
  });

  it("a code the gateway won't trade fails, and nothing is saved", async () => {
    gateway({ status: 400, body: { error: "invalid_grant" } });
    const save = vi.fn();

    const outcome = await signInThroughBrowser(SERVER, {
      open: browser().open,
      save,
      name: async () => "Mac",
    });

    expect(outcome).toBe("failed");
    expect(save).not.toHaveBeenCalled();
  });

  it.each([
    ["null", null],
    ["a list", ["mac-key"]],
    ["the key alone", "mac-key"],
    ["a key that isn't text", { key: 5, device_id: "dev_1" }],
    ["an empty key", { key: "", device_id: "dev_1" }],
  ])("a token answer in another shape fails, and nothing is saved: %s", async (_, body) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string | URL, init?: RequestInit) =>
        String(url) === `${SERVER}/desktop/token`
          ? new Response(JSON.stringify(body), { status: 200 })
          : realFetch(url, init),
      ),
    );
    const save = vi.fn();

    const outcome = await signInThroughBrowser(SERVER, {
      open: browser().open,
      save,
      name: async () => "Mac",
    });

    expect(outcome).toBe("failed");
    expect(save).not.toHaveBeenCalled();
  });

  it("stops waiting when the rep cancels, and the loopback address closes", async () => {
    gateway({ status: 200 });
    const cancel = new AbortController();
    let back = "";
    const open = vi.fn(async (url: string) => {
      back = new URL(url).searchParams.get("return") ?? "";
      setTimeout(() => cancel.abort(), 5);
    });

    const outcome = await signInThroughBrowser(SERVER, {
      open,
      save: vi.fn(),
      name: async () => "Mac",
      signal: cancel.signal,
    });

    expect(outcome).toBe("cancelled");
    await expect(realFetch(`${back}?code=x&state=y`)).rejects.toThrow();
  });

  it("stops at once when the user cancels while the browser is still opening", async () => {
    gateway({ status: 200 });
    const cancel = new AbortController();
    const open = vi.fn(async () => {
      cancel.abort();
    });

    const outcome = await signInThroughBrowser(SERVER, {
      open,
      save: vi.fn(),
      name: async () => "Mac",
      signal: cancel.signal,
      waitMs: 2_000,
    });

    expect(outcome).toBe("cancelled");
  }, 1_000);
});
