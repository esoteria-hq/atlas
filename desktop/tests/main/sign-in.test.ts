// Main asks the server's health check with this computer's token.
import { afterEach, describe, expect, it, vi } from "vitest";
import { version } from "../../package.json";
import { CLIENT_VERSION_HEADER } from "../../src/contract/generated";
import { checkSignIn, isSignInPage, opensAsSignIn, SignInState } from "../../src/main/sign-in";
import type { SocketConnectionState } from "../../src/shared/chat-socket";
import { STALLED_OFFLINE_AFTER_MS } from "../../src/shared/reach";

const SERVER = { serverUrl: "https://dana.atlas.example.com", token: "rep-token" };
const answering = (status: number) =>
  vi.fn<(url: string, init: RequestInit) => Promise<Response>>(
    async () => new Response(null, { status }),
  );

afterEach(() => vi.unstubAllGlobals());

describe("the sign-in check", () => {
  it("asks the server's health check with the token, and a 200 is signed in", async () => {
    const fetch = answering(200);
    vi.stubGlobal("fetch", fetch);

    expect((await checkSignIn(SERVER)).verdict).toBe("signed-in");
    const [url, init] = fetch.mock.calls[0] ?? [];
    expect(url).toBe("https://dana.atlas.example.com/health");
    expect(init?.headers).toEqual({
      Authorization: "Bearer rep-token",
      [CLIENT_VERSION_HEADER]: version,
    });
  });

  it("a refused token is signed out, and only a 401 is the key itself refused", async () => {
    vi.stubGlobal("fetch", answering(401));
    expect(await checkSignIn(SERVER)).toEqual({ verdict: "signed-out", keyRefused: true });
    vi.stubGlobal("fetch", answering(403));
    expect(await checkSignIn(SERVER)).toEqual({ verdict: "signed-out", keyRefused: false });
  });

  it("the gateway throttling this address for wrong tokens is signed out, not offline", async () => {
    vi.stubGlobal("fetch", answering(429));
    expect(await checkSignIn(SERVER)).toEqual({ verdict: "signed-out", keyRefused: false });
  });

  it("a key the server takes whose Plan stops Atlas says why, not signed out", async () => {
    for (const plan of ["no-plan", "setting-up", "full", "locked"]) {
      vi.stubGlobal(
        "fetch",
        vi.fn(async () => Response.json({ plan, manage: "/plan" }, { status: 402 })),
      );
      expect((await checkSignIn(SERVER)).verdict).toBe(plan);
    }
    vi.stubGlobal("fetch", answering(402));
    expect((await checkSignIn(SERVER)).verdict).toBe("unreachable");
  });

  it("a server that can't be reached, or answers with a fault, is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    expect((await checkSignIn(SERVER)).verdict).toBe("unreachable");
    vi.stubGlobal("fetch", answering(502));
    expect((await checkSignIn(SERVER)).verdict).toBe("unreachable");
  });

  it("with no server set up on this computer, there is nothing to ask", async () => {
    expect((await checkSignIn(null)).verdict).toBe("not-set-up");
  });
});

describe("which pages Atlas opens in the rep's browser", () => {
  it.each([
    "https://accounts.google.com/o/oauth2/v2/auth?client_id=x&state=y",
    "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=x",
    "https://slack.com/oauth/v2/authorize?client_id=x&user_scope=search%3Aread&state=y",
    "https://app.hubspot.com/oauth/authorize?client_id=x&scope=oauth&state=y",
    "https://login.salesforce.com/services/oauth2/authorize?client_id=x&code_challenge=y",
    "https://oauth.pipedrive.com/oauth/authorize?client_id=x&state=y",
    "https://mcp.apollo.io/mcp/oauth_metadata/redirect_to_authorize?client_id=x&state=y",
    "https://app.apollo.io/#/oauth/authorize?client_id=x&state=y",
    "https://accounts-api.brex.com/oauth2/default/v1/authorize?client_id=x&state=y",
    "https://mcp.mercury.com/authorize?client_id=x&state=y",
    "https://www.expensify.com/oauth/authorize?client_id=x&state=y",
    "https://login.navan.com/authorize?client_id=x&state=y",
    "https://mcp.ramp.com/oauth/authorize?auth_level=auto&client_id=x&state=y",
    "https://marketplace.stripe.com/oauth/v2/authorize?client_id=ca_x&state=y",
    "https://appcenter.intuit.com/connect/oauth2?client_id=x&state=y",
    "https://login.xero.com/identity/connect/authorize?client_id=x&state=y",
    "https://login.link.com/auth?key=pk_test_fake&client_id=x&state=y",
    "https://hunter.io/oauth/authorize?client_id=x&state=y&resource=https%3A%2F%2Fmcp.hunter.io",
    "https://app.attio.com/oidc/authorize?client_id=x&scope=mcp%20offline_access%20openid",
    "https://app.close.com/oauth2/authorize/?client_id=x&scope=mcp.write_destructive",
    "https://app.folk.app/oauth/authorize?client_id=x&state=y",
    "https://api.streak.com/oauth2/start?client_id=x&state=y",
    "https://login.affinity.co/auth/oauth2/authorize?client_id=https%3A%2F%2Fatlas.esoteria.ai%2Foauth%2Fclient.json",
    "https://prod.prospeo.io/api/v2/oauth/authorize?client_id=x&scope=mcp",
    "https://rocketreach.co/mcp-oauth/authorize?client_id=x&scope=rocketreach%3Aread",
    "https://api.anymailfinder.com/oauth/authorize?client_id=x&scope=mcp",
    "https://app.findymail.com/oauth/authorize?client_id=x&scope=mcp%3Afull",
    "https://api.theirstack.com/mcp/authorize?client_id=x&scope=openid%20email%20profile",
    "https://storeleads.app/oauth2/authorize?client_id=x&scope=domains.read",
    "https://day.ai/integrations/authorize?client_id=x&scope=assistant%3A*%3Ause",
    "https://auth.lusha.com/oauth-ui/authorize?client_id=x&scope=mcp",
    "https://clerk.leadmagic.io/oauth/authorize?client_id=x&scope=mcp_all%20offline_access",
    "https://mcp.dropcontact.com/authorize?client_id=x&scope=openid%20email%20offline_access",
    "https://api.usebouncer.com/mcp/oauth2/authorize?client_id=x&scope=bouncer",
    "https://mcp-v2.explorium.ai/authorize?client_id=x&state=y",
    "https://app.copper.com/oauth/authorize?client_id=x&scope=developer%2Fv1%2Fall",
    "https://app.tomba.io/oauth/authorize?client_id=x&scope=read%20search",
    "https://auth.atlassian.com/authorize?client_id=x&scope=read%3Ame%20offline_access",
    "https://app.asana.com/-/oauth_authorize?client_id=x&state=y",
    "https://auth.monday.com/oauth2/authorize?client_id=x&state=y",
    "https://mcp.clickup.com/oauth/authorize?client_id=x&scope=read%20write",
    "https://todoist.com/oauth/authorize?client_id=x&scope=data%3Aread_write",
    "https://airtable.com/oauth2/v1/authorize?client_id=x&state=y",
    "https://calendly.com/oauth/authorize?client_id=x&state=y",
    "https://auth.gamma.app/oauth/authorize?client_id=x&scope=generate",
    "https://mcp.miro.com/authorize?client_id=x&scope=boards%3Aread%20boards%3Awrite",
    "https://openrouter.ai/auth?callback_url=x&code_challenge=y&state=z",
  ])("opens a provider's sign-in page, an app's of the apps table among them: %s", (url) => {
    expect(isSignInPage(url)).toBe(true);
  });

  it.each([
    "http://accounts.google.com/o/oauth2/v2/auth",
    "https://accounts.google.com.evil.com/o/oauth2/v2/auth",
    "https://evil.com/?next=https://accounts.google.com",
    "http://slack.com/oauth/v2/authorize",
    "https://slack.com.evil.com/oauth/v2/authorize",
    "https://evil.com/slack.com/oauth/v2/authorize",
    "https://app.hubspot.com.evil.com/oauth/authorize",
    "https://hubspot.com/oauth/authorize",
    "https://login.salesforce.com.evil.com/services/oauth2/authorize",
    "https://evil.my.salesforce.com/services/oauth2/authorize",
    "https://oauth.pipedrive.com.evil.com/oauth/authorize",
    "https://northwind.pipedrive.com/oauth/authorize",
    "http://mcp.apollo.io/mcp/oauth_metadata/redirect_to_authorize",
    "https://mcp.apollo.io.evil.com/mcp/oauth_metadata/redirect_to_authorize",
    "http://app.apollo.io/#/oauth/authorize",
    "https://app.apollo.io.evil.com/#/oauth/authorize",
    "https://evil.apollo.io/oauth/authorize",
    "https://accounts-api.brex.com.evil.com/oauth2/default/v1/authorize",
    "https://api.brex.com/oauth2/default/v1/authorize",
    "https://mcp.mercury.com.evil.com/authorize",
    "https://expensify.com.evil.com/oauth/authorize",
    "https://login.navan.com.evil.com/authorize",
    "https://mcp.ramp.com.evil.com/oauth/authorize",
    "https://marketplace.stripe.com.evil.com/oauth/v2/authorize",
    "https://dashboard.stripe.com/oauth/v2/authorize",
    "https://appcenter.intuit.com.evil.com/connect/oauth2",
    "https://login.xero.com.evil.com/identity/connect/authorize",
    "http://hunter.io/oauth/authorize",
    "https://hunter.io.evil.com/oauth/authorize",
    "https://evil.hunter.io/oauth/authorize",
    "http://app.attio.com/oidc/authorize",
    "https://attio.com/oidc/authorize",
    "https://app.close.com.evil.com/oauth2/authorize/",
    "https://close.com/oauth2/authorize/",
    "https://folk.app/oauth/authorize",
    "https://evil.folk.app/oauth/authorize",
    "https://streak.com/oauth2/start",
    "https://api.streak.com.evil.com/oauth2/start",
    "https://affinity.co/auth/oauth2/authorize",
    "https://login.affinity.co.evil.com/auth/oauth2/authorize",
    "https://prospeo.io/api/v2/oauth/authorize",
    "https://prod.prospeo.io.evil.com/api/v2/oauth/authorize",
    "http://rocketreach.co/mcp-oauth/authorize",
    "https://evil.rocketreach.co/mcp-oauth/authorize",
    "https://anymailfinder.com/oauth/authorize",
    "https://findymail.com/oauth/authorize",
    "https://evil.theirstack.com/mcp/authorize",
    "https://storeleads.app.evil.com/oauth2/authorize",
    "https://evil.day.ai/integrations/authorize",
    "https://lusha.com/oauth-ui/authorize",
    "https://mcp.lusha.com/oauth-ui/authorize",
    "https://leadmagic.io/oauth/authorize",
    "https://clerk.leadmagic.io.evil.com/oauth/authorize",
    "https://dropcontact.com/authorize",
    "https://usebouncer.com/mcp/oauth2/authorize",
    "https://mcp.explorium.ai/authorize",
    "https://copper.com/oauth/authorize",
    "https://app.copper.com.evil.com/oauth/authorize",
    "https://tomba.io/oauth/authorize",
    "https://api.tomba.io/v1/oauth/token",
    "https://user@evil.com",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "not a url",
  ])("refuses anything else: %s", (url) => {
    expect(isSignInPage(url)).toBe(false);
  });
});

describe("the sign-in page of an app at the rep's own address", () => {
  const PAGE = "https://acme.app.n8n.cloud/mcp-oauth/authorize?client_id=x&state=y";
  const N8N = { provider: "n8n", host: "acme.app.n8n.cloud" } as const;
  const DNS: Record<string, string[]> = {
    "acme.app.n8n.cloud": ["34.149.71.12"],
    "acme.activehosted.com": ["52.6.140.9", "2600:1f18:4a3:6900::12"],
    "n8n.inside.acme.com": ["10.20.0.5"],
    "n8n.sneaky.example": ["34.149.71.13", "::ffff:127.0.0.1"],
    "n8n.docs.example": ["3fff::1"],
    "n8n.carried.example": ["::7f00:1"],
  };
  const lookUp = async (host: string) => DNS[host] ?? [];

  it("opens the one public host the engine named for that app's sign-in", async () => {
    expect(await opensAsSignIn(PAGE, N8N, lookUp)).toBe(true);
    expect(
      await opensAsSignIn(
        "https://acme.activehosted.com/oauth/authorize?client_id=x",
        { provider: "activecampaign", host: "acme.activehosted.com" },
        lookUp,
      ),
    ).toBe(true);
  });

  it.each([
    ["https://evil.com/mcp-oauth/authorize", N8N],
    ["https://acme.app.n8n.cloud.evil.com/mcp-oauth/authorize", N8N],
    ["https://evil.com/oauth/authorize", { provider: "hunter", host: "evil.com" }],
    ["http://acme.app.n8n.cloud/mcp-oauth/authorize", N8N],
    ["https://priya@acme.app.n8n.cloud/mcp-oauth/authorize", N8N],
    ["https://localhost/mcp-oauth/authorize", { provider: "n8n", host: "localhost" }],
    ["https://n8n/mcp-oauth/authorize", { provider: "n8n", host: "n8n" }],
    ["https://10.20.0.5/mcp-oauth/authorize", { provider: "n8n", host: "10.20.0.5" }],
    ["https://[fd00::5]/mcp-oauth/authorize", { provider: "n8n", host: "[fd00::5]" }],
    ["https://n8n.inside.acme.com/a", { provider: "n8n", host: "n8n.inside.acme.com" }],
    ["https://n8n.sneaky.example/a", { provider: "n8n", host: "n8n.sneaky.example" }],
    ["https://n8n.docs.example/a", { provider: "n8n", host: "n8n.docs.example" }],
    ["https://n8n.carried.example/a", { provider: "n8n", host: "n8n.carried.example" }],
    ["https://[3fff::1]/a", { provider: "n8n", host: "[3fff::1]" }],
    ["https://[::7f00:1]/a", { provider: "n8n", host: "[::7f00:1]" }],
    ["https://nowhere.example/a", { provider: "n8n", host: "nowhere.example" }],
  ] as const)("refuses anything else: %s", async (url, own) => {
    expect(await opensAsSignIn(url, own, lookUp)).toBe(false);
  });

  it("opens an app's known sign-in page without looking anything up", async () => {
    const looked = vi.fn(lookUp);
    expect(await opensAsSignIn("https://hunter.io/oauth/authorize?x=1", undefined, looked)).toBe(
      true,
    );
    expect(await opensAsSignIn("https://acme.app.n8n.cloud/a", undefined, looked)).toBe(false);
    expect(looked).not.toHaveBeenCalled();
  });

  it("allows localhost, LAN, and Tailscale own-address sign-in pages when selfHosted is true", async () => {
    const looked = vi.fn(lookUp);
    for (const [url, own] of [
      ["http://localhost:5678/mcp-oauth/authorize", { provider: "n8n", host: "localhost" }],
      ["http://10.20.0.5:5678/mcp-oauth/authorize", { provider: "n8n", host: "10.20.0.5" }],
      [
        "https://n8n.tailnet.ts.net/mcp-oauth/authorize",
        { provider: "n8n", host: "n8n.tailnet.ts.net" },
      ],
      ["http://192.168.1.42:8080/oauth", { provider: "custom_mcp", host: "192.168.1.42" }],
    ] as const) {
      expect(await opensAsSignIn(url, own, looked, { selfHosted: true })).toBe(true);
      expect(await opensAsSignIn(url, own, looked, { selfHosted: false })).toBe(false);
    }
    // Still rejects mismatched host, non-own provider, or credentials even when selfHosted is true.
    expect(
      await opensAsSignIn(
        "http://evil.local/oauth",
        { provider: "n8n", host: "localhost" },
        looked,
        { selfHosted: true },
      ),
    ).toBe(false);
    expect(
      await opensAsSignIn(
        "http://localhost/oauth",
        { provider: "hunter", host: "localhost" },
        looked,
        { selfHosted: true },
      ),
    ).toBe(false);
    expect(
      await opensAsSignIn(
        "http://user:pass@localhost/oauth",
        { provider: "n8n", host: "localhost" },
        looked,
        { selfHosted: true },
      ),
    ).toBe(false);
  });
});

it("an open engine connection supersedes an older sign-in refusal still in flight", async () => {
  let answer: (response: Response) => void = () => undefined;
  vi.stubGlobal(
    "fetch",
    () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  );
  const state = new SignInState();
  const check = state.check(SERVER);
  state.heard("signed-in");
  answer(new Response(null, { status: 401 }));
  await check;
  expect(state.verdict).toBe("signed-in");
});

function composeSocket() {
  const listeners: ((state: SocketConnectionState) => void)[] = [];
  const socket = {
    state: "connecting" as SocketConnectionState,
    reachable: vi.fn(),
    onState(listener: (state: SocketConnectionState) => void) {
      listeners.push(listener);
      return () => undefined;
    },
    move(state: SocketConnectionState) {
      socket.state = state;
      for (const listener of listeners) listener(state);
    },
  };
  return socket;
}

describe("how far Atlas is out of reach, which the window and the tray both read from main", () => {
  afterEach(() => vi.useRealTimers());

  it("Compose's socket dialling again asks the check, and a socket opening is the server answering", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", async () => Promise.reject(new TypeError("fetch failed")));
    const state = new SignInState();
    const compose = composeSocket();
    state.follow(compose, () => SERVER);

    compose.move("open");
    expect(state.reach).toBe("open");
    compose.move("reconnecting");
    await vi.advanceTimersByTimeAsync(0);
    expect(state.verdict).toBe("unreachable");
    expect(state.reach).toBe("reconnecting");

    state.windowSocket("open");
    expect(state.reach).toBe("open");
    expect(state.verdict).toBe("signed-in");
  });

  it("is checking, not reconnecting, while no socket has opened yet, and offline 20 s after Atlas started", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", async () => Promise.reject(new TypeError("fetch failed")));
    const state = new SignInState();
    state.follow(composeSocket(), () => SERVER);
    expect(state.reach).toBe("unknown");

    expect(await state.check(SERVER)).toBe("unreachable");
    expect(state.reach).toBe("checking");
    await vi.advanceTimersByTimeAsync(20_000);
    expect(state.reach).toBe("offline");
  });

  it("reaches offline after 60 s with no open socket even when /health keeps answering 200", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", answering(200));
    const state = new SignInState();
    state.follow(composeSocket(), () => SERVER);

    expect(await state.check(SERVER)).toBe("signed-in");
    expect(state.reach).toBe("checking");

    await vi.advanceTimersByTimeAsync(30_000);
    expect(await state.check(SERVER)).toBe("signed-in");
    expect(state.reach).toBe("checking");

    await vi.advanceTimersByTimeAsync(STALLED_OFFLINE_AFTER_MS - 30_000);
    expect(state.reach).toBe("offline");
  });

  it("coalesces overlapping health checks for the same server into one fetch", async () => {
    let finish: (response: Response) => void = () => undefined;
    const fetch = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetch);
    const state = new SignInState();

    const first = state.check(SERVER);
    const second = state.check(SERVER);
    expect(fetch).toHaveBeenCalledTimes(1);

    finish(new Response(null, { status: 200 }));
    expect(await Promise.all([first, second])).toEqual(["signed-in", "signed-in"]);
  });

  it("a server that refuses the sign-in is signed out at once, whatever the sockets say", async () => {
    vi.stubGlobal("fetch", answering(401));
    const state = new SignInState();
    state.follow(composeSocket(), () => SERVER);
    state.windowSocket("reconnecting");

    expect(await state.check(SERVER)).toBe("signed-out");
    expect(state.reach).toBe("signed-out");
  });

  it("a key refused after it opened Compose's socket is signed out, though that socket hasn't dropped yet", async () => {
    vi.stubGlobal("fetch", answering(401));
    const state = new SignInState();
    const compose = composeSocket();
    state.follow(compose, () => SERVER);
    compose.move("open");
    state.windowSocket("reconnecting");

    expect(await state.check(SERVER)).toBe("signed-out");
    expect(state.reach).toBe("signed-out");

    state.windowSocket("open");
    expect(state.reach).toBe("open");
  });

  it.each([403, 429])(
    "a %i while Compose's socket is open leaves the window connected, and signs out once no socket is",
    async (status) => {
      vi.stubGlobal("fetch", answering(status));
      const state = new SignInState();
      const compose = composeSocket();
      state.follow(compose, () => SERVER);
      compose.move("open");
      state.windowSocket("reconnecting");

      expect(await state.check(SERVER)).toBe("signed-out");
      expect(state.reach).toBe("open");

      compose.move("reconnecting");
      await vi.waitFor(() => expect(state.reach).toBe("signed-out"));
    },
  );
});
