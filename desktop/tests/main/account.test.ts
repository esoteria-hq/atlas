// Main reads the user's Account from the gateway with this computer's key, and signs its Devices
// out there.
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  emailInvite,
  openBilling,
  readAccount,
  readBilling,
  readInvite,
  readPlan,
  setRenewing,
  signOutDevice,
  signOutHere,
  startPlan,
} from "../../src/main/account";

const SERVER = { serverUrl: "https://atlas.esoteria.ai", token: "mac-key" };
const VIEW = {
  email: "priya@acme.com",
  signed_in_with: "google",
  devices: [
    {
      id: "dev_0123456789abcdef",
      kind: "desktop",
      label: "Priya's MacBook",
      signed_in_at: 1_800_000_000,
      last_seen: 1_800_000_100,
      here: true,
    },
  ],
  shared_key: false,
  mac_app: null,
};

const answering = (status: number, body: unknown = null) =>
  vi.fn<(url: string, init: RequestInit) => Promise<Response>>(
    async () => new Response(body === null ? null : JSON.stringify(body), { status }),
  );

afterEach(() => vi.unstubAllGlobals());

describe("the rep's Account", () => {
  it("is read from the gateway with this computer's key", async () => {
    const fetch = answering(200, VIEW);
    vi.stubGlobal("fetch", fetch);

    expect(await readAccount(SERVER)).toEqual(VIEW);
    const [url, init] = fetch.mock.calls[0] ?? [];
    expect(url).toBe("https://atlas.esoteria.ai/account");
    expect((init?.headers as Record<string, string> | undefined)?.["Authorization"]).toBe(
      "Bearer mac-key",
    );
  });

  it("is null where there's no gateway to answer (the engine's 404), or no server set up", async () => {
    vi.stubGlobal("fetch", answering(404));
    expect(await readAccount(SERVER)).toBeNull();
    expect(await readAccount(null)).toBeNull();
  });

  it("skips gateway-only account reads on a self-hosted engine without fetching, while signOutHere still posts", async () => {
    const selfHosted = {
      serverUrl: "http://127.0.0.1:8787",
      token: "local-key",
      selfHosted: true as const,
    };
    const fetch = answering(200, { signed_out: 1 });
    vi.stubGlobal("fetch", fetch);

    expect(await readAccount(selfHosted)).toBeNull();
    expect(await readPlan(selfHosted)).toBeNull();
    expect(await readInvite(selfHosted)).toBeNull();
    expect(await readBilling(selfHosted)).toBeNull();
    expect(fetch).not.toHaveBeenCalled();

    await signOutHere(selfHosted);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0]?.[0]).toBe("http://127.0.0.1:8787/account/sign-out");
  });

  it("fails where the gateway is out of reach or its answer can't be read, so no window takes it for no gateway", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(readAccount(SERVER)).rejects.toThrow();
    for (const status of [401, 500, 502]) {
      vi.stubGlobal("fetch", answering(status));
      await expect(readAccount(SERVER)).rejects.toThrow();
    }
    vi.stubGlobal("fetch", answering(200, { email: "priya@acme.com" }));
    await expect(readAccount(SERVER)).rejects.toThrow();
  });
});

describe("the Account's Plan", () => {
  it("is null where there's no gateway to answer", async () => {
    vi.stubGlobal("fetch", answering(404));
    expect(await readPlan(SERVER)).toBeNull();
  });

  it("a read that failed says so, so the window keeps the Plan it last read", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(readPlan(SERVER)).rejects.toThrow();
    vi.stubGlobal("fetch", answering(502));
    await expect(readPlan(SERVER)).rejects.toThrow();
  });
});

describe("signing Devices out", () => {
  it("signs one out by its id", async () => {
    const fetch = answering(200, { signed_out: 1 });
    vi.stubGlobal("fetch", fetch);

    expect(await signOutDevice(SERVER, "dev_fedcba9876543210")).toBe(1);
    const [url, init] = fetch.mock.calls[0] ?? [];
    expect(url).toBe("https://atlas.esoteria.ai/account/devices/dev_fedcba9876543210/sign-out");
    expect(init?.method).toBe("POST");
  });

  it("a refusal fails the sign-out, so the window can say nothing changed", async () => {
    vi.stubGlobal("fetch", answering(401));
    await expect(signOutDevice(SERVER, "dev_thinkpad")).rejects.toThrow();
  });

  it("an answer it can't read fails the sign-out, so the window says nothing changed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 200 })),
    );
    await expect(signOutDevice(SERVER, "dev_thinkpad")).rejects.toThrow();
  });

  it("this computer signing out ends its Device at the gateway first", async () => {
    const fetch = answering(200, { signed_out: 1 });
    vi.stubGlobal("fetch", fetch);
    await signOutHere(SERVER);
    expect(fetch.mock.calls[0]?.[0]).toBe("https://atlas.esoteria.ai/account/sign-out");
  });

  it("a gateway out of reach fails the sign-out, since a desktop key never expires", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(signOutHere(SERVER)).rejects.toThrow();
    vi.stubGlobal("fetch", answering(502));
    await expect(signOutHere(SERVER)).rejects.toThrow();
  });

  it("a key already refused has nothing left to end", async () => {
    vi.stubGlobal("fetch", answering(401));
    await expect(signOutHere(SERVER)).resolves.toBeUndefined();
  });

  it("a server with no sign-out fails it, since its key would keep working", async () => {
    vi.stubGlobal("fetch", answering(404));
    await expect(signOutHere(SERVER)).rejects.toThrow();
  });
});

describe("the invite link", () => {
  it("is read from the gateway with this computer's key", async () => {
    const view = {
      link: "https://atlas.esoteria.ai/invite/k3Xq9vTa",
      phone_page: "https://atlas.esoteria.ai/invite/k3Xq9vTa/show",
      places: 10,
      places_left: 9,
      guests: [{ name: "Dana Reyes", email: "dana@acme.com", joined_at: 1, started_at: null }],
    };
    const fetch = answering(200, view);
    vi.stubGlobal("fetch", fetch);

    expect(await readInvite(SERVER)).toEqual(view);
    const [url, init] = fetch.mock.calls[0] ?? [];
    expect(url).toBe("https://atlas.esoteria.ai/account/invite");
    expect((init?.headers as Record<string, string> | undefined)?.["Authorization"]).toBe(
      "Bearer mac-key",
    );
  });

  it("is null only from a server without invites or none set up", async () => {
    vi.stubGlobal("fetch", answering(404));
    expect(await readInvite(SERVER)).toBeNull();
    expect(await readInvite(null)).toBeNull();
  });

  it("fails when the gateway can't be reached, errs or answers what it can't read", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(readInvite(SERVER)).rejects.toThrow();
    vi.stubGlobal("fetch", answering(500));
    await expect(readInvite(SERVER)).rejects.toThrow();
    vi.stubGlobal("fetch", answering(401));
    await expect(readInvite(SERVER)).rejects.toThrow();
    vi.stubGlobal("fetch", answering(200, { link: "https://atlas.esoteria.ai/invite/x" }));
    await expect(readInvite(SERVER)).rejects.toThrow();
  });

  it("asks the gateway to email its phone page, or says why it couldn't", async () => {
    const fetch = answering(202);
    vi.stubGlobal("fetch", fetch);

    expect(await emailInvite(SERVER)).toBeNull();
    const [url, init] = fetch.mock.calls[0] ?? [];
    expect(url).toBe("https://atlas.esoteria.ai/account/invite/email");
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string> | undefined)?.["Authorization"]).toBe(
      "Bearer mac-key",
    );
    const noEmail = "Your account has no email address to send it to.";
    vi.stubGlobal("fetch", answering(409, { error: noEmail }));
    expect(await emailInvite(SERVER)).toBe(noEmail);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    expect(await emailInvite(SERVER)).toBe("Atlas couldn't ask for the email. Try again.");
    expect(await emailInvite(null)).toBe("Atlas isn't set up on this computer.");
  });
});

describe("billing", () => {
  it("is read from the gateway with this computer's key", async () => {
    const view = { card: null, invoices: [], can_manage: false, answered: true, card_box: false };
    const fetch = answering(200, view);
    vi.stubGlobal("fetch", fetch);

    expect(await readBilling(SERVER)).toEqual(view);
    expect(fetch.mock.calls[0]?.[0]).toBe("https://atlas.esoteria.ai/account/billing");
  });

  it("opens Stripe's page at the step asked, in the rep's browser", async () => {
    const fetch = answering(200, { url: "https://billing.stripe.com/p/session/bps_1" });
    vi.stubGlobal("fetch", fetch);
    const opened: string[] = [];

    expect(await openBilling(SERVER, "card", async (url) => void opened.push(url))).toBeNull();
    const [url, init] = fetch.mock.calls.at(-1) ?? [];
    expect(url).toBe("https://atlas.esoteria.ai/account/billing/stripe");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(JSON.stringify({ to: "card" }));
    expect(opened).toEqual(["https://billing.stripe.com/p/session/bps_1"]);
  });

  it("says why when the gateway won't, and never opens an address that isn't Stripe's", async () => {
    const opened: string[] = [];
    const open = async (url: string) => void opened.push(url);
    vi.stubGlobal("fetch", answering(409, { error: "This plan isn't paid through Stripe." }));
    expect(await openBilling(SERVER, "cancel", open)).toBe("This plan isn't paid through Stripe.");

    vi.stubGlobal("fetch", answering(200, { url: "https://example.com/phish" }));
    expect(await openBilling(SERVER, "card", open)).toBe("Atlas couldn't open Stripe. Try again.");
    expect(opened).toEqual([]);
  });
});

describe("cancelling and keeping the Plan from the app", () => {
  it("cancels with the rep's reason, and keeps with none", async () => {
    const fetch = answering(200, { renews: false, until: 1_800_000_000 });
    vi.stubGlobal("fetch", fetch);

    expect(await setRenewing(SERVER, false, "too_expensive")).toBeNull();
    expect(await setRenewing(SERVER, true, null)).toBeNull();
    const asked = fetch.mock.calls.map(([url, init]) => [url, init?.body]);
    expect(asked).toEqual([
      [
        "https://atlas.esoteria.ai/account/billing/cancel",
        JSON.stringify({ reason: "too_expensive" }),
      ],
      ["https://atlas.esoteria.ai/account/billing/keep", "{}"],
    ]);
  });

  it("says why when the gateway won't", async () => {
    vi.stubGlobal(
      "fetch",
      answering(502, { error: "Stripe couldn't change your plan. Try again." }),
    );
    expect(await setRenewing(SERVER, false, null)).toBe(
      "Stripe couldn't change your plan. Try again.",
    );
  });
});

describe("Update card from the app", () => {
  it("opens the website's card box where the server has one, not Stripe's page", async () => {
    const fetch = vi.fn(async (url: string) =>
      url.endsWith("/account/billing")
        ? Response.json({
            card: null,
            invoices: [],
            can_manage: true,
            answered: true,
            card_box: true,
          })
        : Response.json({ url: "https://billing.stripe.com/p/session/bps_1" }),
    );
    vi.stubGlobal("fetch", fetch);
    const opened: string[] = [];

    expect(await openBilling(SERVER, "card", async (url) => void opened.push(url))).toBeNull();

    expect(opened).toEqual(["https://atlas.esoteria.ai/?card=1#billing"]);
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      "https://atlas.esoteria.ai/account/billing",
    ]);
  });
});

describe("paying from the app", () => {
  it("opens the Plan's page told it came from the app", async () => {
    const opened: string[] = [];
    await startPlan(SERVER, async (url) => void opened.push(url));
    expect(opened).toEqual(["https://atlas.esoteria.ai/plan?from=app"]);
  });
});
