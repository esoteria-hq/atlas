// The user as the engine knows them: their name, computers, balance, mailboxes, brief and Settings.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import type { AtlasMailboxState, BalanceEntryKind } from "../../src/contract/generated";
import type { NotForgotten } from "../../src/preload/bridge";
import type { EngineClient } from "../../src/renderer/api";
import { SAMPLES } from "../../src/renderer/api/sample";
import { homeGreetings } from "../../src/renderer/app/home/greeting";
import { sourcesFor } from "../../src/renderer/api/source-map";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow, railTo, settle, statuses } from "./open-main-window";

function priya() {
  const engine = new FakeEngine();
  engine.rep = {
    name: "Priya Raman",
    mailbox: { provider: "google", address: "priya@acme.com" },
    addresses: ["priya@acme.com"],
    devices: [
      {
        id: "this-mac",
        name: "Studio",
        platform: "macos",
        last_seen: Date.now() / 1000,
        signed_in_as: null,
      },
      {
        id: "win-1",
        name: "ThinkPad",
        platform: "windows",
        last_seen: 1_700_000_000,
        signed_in_as: null,
      },
    ],
    timezone: { name: "Asia/Kolkata", device_id: "this-mac" },
  };
  return engine;
}

const tabs = () => screen.getByRole("navigation", { name: "Settings" });

/** The values the desktop's window keeps in localStorage (stored-values.json), with what Sign out
 * does to each. */
const WINDOW_STORAGE = (
  JSON.parse(readFileSync(join(__dirname, "../../stored-values.json"), "utf8")) as {
    values: { key: string; prefix?: boolean; in: string; owner: string; signOut?: string }[];
  }
).values.filter((value) => value.in === "localStorage" && value.owner.startsWith("src/renderer/"));

describe("the rep's name and Account", () => {
  it("names the rep on Home and in the rail", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 13, 9, 30));
    await openMainWindow({ engine: priya() });
    const greeting = await screen.findByRole("heading", { level: 1, name: /\S/ });
    vi.useRealTimers();
    expect(homeGreetings(new Date(2026, 9, 13, 9, 30), "Priya Raman", true)).toContain(
      greeting.textContent,
    );
    expect(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByText("Priya Raman"),
    ).toBeInTheDocument();
  });

  it("Account shows the mailbox, renames in place and marks this computer", async () => {
    const engine = priya();
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await waitFor(() =>
      expect(screen.getByRole("region", { name: "You" })).toHaveTextContent("priya@acme.com"),
    );
    expect(screen.getByRole("region", { name: "You" }).querySelector("span")).toHaveTextContent(
      "PR",
    );
    const studio = await screen.findByRole("article", { name: "Studio" });
    expect(studio).toHaveTextContent("This device");
    expect(screen.getByRole("article", { name: "ThinkPad" })).toHaveTextContent("Windows PC");

    const field = screen.getByRole("textbox", { name: "Name" });
    await user.clear(field);
    await user.type(field, "Priya R{Enter}");
    await waitFor(() => expect(statuses()).toContain("Saved. You're Priya R across Atlas."));
    expect(engine.rep.name).toBe("Priya R");
  });

  it("Sign out has main stop this computer's line first, then the engine forgets it", async () => {
    const engine = priya();
    const steps: string[] = [];
    const signOut = vi.fn(async () => {
      steps.push(`signed out, ${engine.rep.devices.length} listed`);
    });
    const reopen = vi.fn(async () => {
      steps.push(`reopened, ${engine.rep.devices.length} listed`);
    });
    const { user } = await openMainWindow({
      engine,
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut,
          forget: async () => [],
          reopen,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(reopen).toHaveBeenCalled());
    expect(steps).toEqual(["signed out, 2 listed", "reopened, 1 listed"]);
    expect(engine.rep.devices.map((d) => d.id)).toEqual(["win-1"]);
  });

  it("Sign out has main empty the window's storage, and puts back only this computer's settings", async () => {
    const inWindow = WINDOW_STORAGE.map((value) => ({
      ...value,
      sample: value.prefix ? `${value.key}card-1.editor-1` : value.key,
    }));
    for (const { sample } of inWindow) localStorage.setItem(sample, "Hi Dana, Thursday works.");
    const reopen = vi.fn(async () => undefined);
    let before = new Map<string, string | null>();
    const forget = vi.fn(async () => {
      before = new Map(inWindow.map(({ sample }) => [sample, localStorage.getItem(sample)]));
      localStorage.clear();
      return [];
    });
    const { user } = await openMainWindow({
      engine: priya(),
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut: async () => undefined,
          forget,
          reopen,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(reopen).toHaveBeenCalled());

    expect(forget).toHaveBeenCalledTimes(1);
    const forgotten = inWindow.filter((value) => value.signOut === "forget");
    expect(forgotten.map(({ key }) => key)).toEqual(
      expect.arrayContaining([
        "atlas.card-draft.",
        "routine-setup:",
        "atlas.sessions.seen",
        "atlas.request-keys",
        "atlas.card-decision.",
        "atlas.views-off",
        "atlas.health-line.put-away",
        "atlas.home.mail-offer.not-now",
      ]),
    );
    expect(
      forgotten.filter(({ sample }) => localStorage.getItem(sample) !== null).map(({ key }) => key),
    ).toEqual([]);
    const kept = inWindow.filter((value) => value.signOut === "keep");
    expect(kept.map(({ key }) => key)).toContain("atlas.rail.folded");
    expect(
      kept
        .filter(({ sample }) => localStorage.getItem(sample) !== before.get(sample))
        .map(({ key }) => key),
    ).toEqual([]);
  });

  it("Sign out that couldn't delete part of what this computer kept says which, and Try deleting again finishes it", async () => {
    const reopen = vi.fn(async () => undefined);
    const forget = vi
      .fn<() => Promise<readonly NotForgotten[]>>()
      .mockResolvedValueOnce(["log", "crash reports"])
      .mockResolvedValueOnce([]);
    const { user } = await openMainWindow({
      engine: priya(),
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut: async () => undefined,
          forget,
          reopen,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /^You're signed out, but Atlas couldn't delete its log and crash reports on this \w+\.$/,
    );
    expect(reopen).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Try deleting again" }));

    await waitFor(() => expect(reopen).toHaveBeenCalledTimes(1));
    expect(forget).toHaveBeenCalledTimes(2);
  });

  it("Sign out whose clean-up main couldn't answer counts none of it as gone", async () => {
    const reopen = vi.fn(async () => undefined);
    const { user } = await openMainWindow({
      engine: priya(),
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut: async () => undefined,
          forget: async () => {
            throw new Error("the disk is full");
          },
          reopen,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "You're signed out, but Atlas couldn't delete Glances not yet sent, meeting recordings not yet sent, drafts and saved copies of pages, its log, and crash reports on this",
    );
    expect(reopen).not.toHaveBeenCalled();
  });

  it("a rename pressed while Atlas connects and held when the user signs out never reaches Atlas", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: priya(), pageCopy: shelf });
    await railTo(first.user, "Settings");
    await first.user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await screen.findByRole("button", { name: "Sign out of Atlas" });
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain("settings"),
    );
    cleanup();

    const engine = priya();
    const letOpen = engine.holdOpening();
    const signOut = vi.fn(async () => undefined);
    const { user } = await openMainWindow({
      engine,
      pageCopy: shelf,
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut,
          forget: async () => [],
          reopen: async () => undefined,
        },
      },
    });
    await waitFor(
      () => expect(screen.getByRole("textbox", { name: "Name" })).not.toHaveAttribute("readonly"),
      { timeout: 5_000 },
    );
    const field = screen.getByRole("textbox", { name: "Name" });
    await user.clear(field);
    await user.type(field, "Priya R{Enter}");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(signOut).toHaveBeenCalled());

    letOpen();
    await waitFor(() => expect(engine.sockets.at(-1)?.readyState).toBe(WebSocket.OPEN));
    for (let turn = 0; turn < 10; turn += 1) await settle();
    expect(engine.requests.map(({ method }) => method)).not.toContain("rep.rename");
  });

  it("a rename held when the user presses Sign out never reaches Atlas, though Atlas connects while main signs out", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: priya(), pageCopy: shelf });
    await railTo(first.user, "Settings");
    await first.user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await screen.findByRole("button", { name: "Sign out of Atlas" });
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain("settings"),
    );
    cleanup();

    const engine = priya();
    const letOpen = engine.holdOpening();
    let signedOut = () => {};
    const signOut = vi.fn(
      () =>
        new Promise<void>((done) => {
          signedOut = done;
        }),
    );
    const { user } = await openMainWindow({
      engine,
      pageCopy: shelf,
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut,
          forget: async () => [],
          reopen: async () => undefined,
        },
      },
    });
    await waitFor(
      () => expect(screen.getByRole("textbox", { name: "Name" })).not.toHaveAttribute("readonly"),
      { timeout: 5_000 },
    );
    const field = screen.getByRole("textbox", { name: "Name" });
    await user.clear(field);
    await user.type(field, "Priya R{Enter}");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(signOut).toHaveBeenCalled());
    letOpen();
    await waitFor(() => expect(engine.sockets.at(-1)?.readyState).toBe(WebSocket.OPEN));
    for (let turn = 0; turn < 10; turn += 1) await settle();
    signedOut();
    for (let turn = 0; turn < 10; turn += 1) await settle();
    expect(engine.requests.map(({ method }) => method)).not.toContain("rep.rename");
  });

  it("offers the engine's morning brief switch and delivery time on Routines", async () => {
    const { user } = await openMainWindow({ engine: priya() });
    await railTo(user, "Routines");
    expect(await screen.findByRole("switch", { name: "Morning brief" })).toBeChecked();
    expect(await screen.findByLabelText("Morning brief time")).toHaveValue("06:00");
  });

  it("Privacy exports every session and the memory to Downloads, and Forget everything forgets them", async () => {
    const engine = priya();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    engine.memory = { about_you: ["Priya leads sales at Acme."], notes: [], your_voice: null };
    const saved: { name: string; text: string }[] = [];
    const { user } = await openMainWindow({
      engine,
      bridge: {
        files: {
          saveToDownloads: async (name: string, bytes: Uint8Array) => {
            saved.push({ name, text: new TextDecoder().decode(bytes) });
            return `/Users/you/Downloads/${name}`;
          },
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Privacy" }));

    await user.click(await screen.findByRole("button", { name: "Export everything" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    const exported = JSON.parse(saved[0]?.text ?? "{}") as {
      sessions: { title: string; messages: { said_by: string; text: string }[] }[];
      memory: { about_you: string[] };
    };
    expect(exported.sessions.map((session) => session.title)).toEqual(["Acme"]);
    expect(exported.sessions[0]?.messages.map((m) => [m.said_by, m.text])).toEqual([
      ["you", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ]);
    expect(exported.memory.about_you).toEqual(["Priya leads sales at Acme."]);

    await user.click(screen.getByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));
    await waitFor(() => expect(statuses()).toContain("Forgotten: 1 chat and what Atlas knew."));
    expect(engine.requests.filter((r) => r.method === "rep.forget")).toHaveLength(1);
  });

  it("Privacy links Esoteria's privacy policy, how to delete your data and its website, opened in the browser", async () => {
    const opened: string[] = [];
    const { user } = await openMainWindow({
      engine: priya(),
      bridge: { links: { open: (url) => opened.push(url), openDriveFile: () => undefined } },
    });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Privacy" }));

    const policy = await screen.findByRole("listitem", { name: "Privacy policy" });
    expect(policy).toHaveTextContent("How Esoteria handles your data.");
    await user.click(within(policy).getByRole("button", { name: "Open" }));
    const deleting = screen.getByRole("listitem", { name: "Delete your data" });
    expect(deleting).toHaveTextContent(
      "Disconnect an app and delete what Atlas read, forget everything, or remove Atlas.",
    );
    await user.click(within(deleting).getByRole("button", { name: "Open" }));
    const website = screen.getByRole("listitem", { name: "Website" });
    expect(website).toHaveTextContent("esoteria.ai");
    await user.click(within(website).getByRole("button", { name: "Open" }));

    expect(opened).toEqual([
      "https://esoteria.ai/privacy",
      "https://esoteria.ai/privacy#delete-your-data",
      "https://esoteria.ai",
    ]);
  });

  it("Forget everything holds and empties the Glances waiting on this Mac before the engine forgets, then lets them go", async () => {
    const engine = priya();
    const { user, computer } = await openMainWindow({ engine });
    const forget = engine.handlers["rep.forget"];
    engine.handlers["rep.forget"] = (params, exchange) => {
      computer.glanceSteps.push("rep.forget");
      forget(params, exchange);
    };
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Privacy" }));

    await user.click(await screen.findByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));

    await waitFor(() => expect(computer.glanceSteps).toEqual(["held", "rep.forget", "released"]));
  });

  it("Forget everything lets the Glances on this Mac go again when the engine couldn't forget", async () => {
    const engine = priya();
    const { user, computer } = await openMainWindow({ engine });
    engine.handlers["rep.forget"] = (_params, { refuse }) => {
      computer.glanceSteps.push("rep.forget");
      refuse({ code: -32603, message: "The forget didn't finish." });
    };
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Privacy" }));

    await user.click(await screen.findByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));

    await waitFor(() => expect(computer.glanceSteps).toEqual(["held", "rep.forget", "released"]));
  });

  it("Forget everything that couldn't hold the Glances says nothing was deleted, asking Atlas nothing", async () => {
    const engine = priya();
    const { user, computer } = await openMainWindow({ engine });
    computer.glanceStepFails = "held";
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Privacy" }));

    await user.click(await screen.findByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));

    await waitFor(() =>
      expect(within(drawer).getByRole("alert").textContent).toBe(
        "Atlas could not forget that. Nothing was deleted.",
      ),
    );
    expect(engine.requests.filter((r) => r.method === "rep.forget")).toHaveLength(0);
  });

  it("Forget everything says what it forgot even when letting the Glances go fails after, and logs it", async () => {
    const warned = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    onTestFinished(() => warned.mockRestore());
    const engine = priya();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    engine.memory = { about_you: [], notes: [], your_voice: null };
    const { user, computer } = await openMainWindow({ engine });
    computer.glanceStepFails = "released";
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Privacy" }));

    await user.click(await screen.findByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));

    await waitFor(() => expect(statuses()).toContain("Forgotten: 1 chat."));
    expect(statuses().join(" ")).not.toContain("partway");
    expect(warned).toHaveBeenCalledWith(
      expect.stringContaining("Forget everything couldn't let this Mac's Glances go"),
    );
  });

  it("bun run dev keeps the samples' devices, settings and Sign out", () => {
    const dev = sourcesFor({ engine: {} as EngineClient, build: "dev" });
    for (const key of ["devices", "settings", "signOut"] as const)
      expect(dev[key]).toBe(SAMPLES.account[key]);
  });
});

describe("the Atlas balance on Billing (balance.read)", () => {
  const account = async (engine: FakeEngine) => {
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Billing" }));
    return within(await screen.findByRole("region", { name: "Atlas balance" }));
  };
  const history = () =>
    within(
      within(screen.getByRole("region", { name: "History" })).getByRole("list", {
        name: "Atlas balance entries",
      }),
    )
      .getAllByRole("listitem")
      .map((item) => [item.querySelector("b")?.textContent, item.lastChild?.textContent]);

  it("shows the testing grant: $1,000.00 big, and its one entry in History", async () => {
    const balance = await account(priya());
    expect(await balance.findByText("$1,000.00")).toBeVisible();
    expect(history()).toEqual([["Testing grant", "+$1,000.00"]]);
  });

  it("lists every hold, charge and return, the newest first, and what is set aside", async () => {
    const engine = priya();
    const at = Date.UTC(2026, 9, 15, 9, 0) / 1000;
    const entry = (kind: BalanceEntryKind, amount: number, quote: string | null, id: string) => ({
      id,
      kind,
      amount_micro_usd: amount,
      at,
      quote_id: quote,
    });
    engine.atlasBalance.read = {
      available_micro_usd: 892_710_000,
      held_micro_usd: 106_200_000,
      entries: [
        entry("charge", 412_000, "q2", "e6"),
        entry("hold", 106_200_000, "q2", "e5"),
        entry("release", 3_910_000, "q1", "e4"),
        entry("charge", 1_085_000, "q1", "e3"),
        entry("hold", 5_000_000, "q1", "e2"),
        entry("grant", 1_000_000_000, null, "testing-grant"),
      ],
    };
    const balance = await account(engine);
    expect(await balance.findByText("$892.71")).toBeVisible();
    expect(balance.getByText(/\$106\.20 is set aside/)).toBeVisible();
    expect(history()).toEqual([
      ["Charged", "$0.412"],
      ["Set aside for a quote", "−$106.20"],
      ["Returned", "+$3.91"],
      ["Charged", "$1.085"],
      ["Set aside for a quote", "−$5.00"],
      ["Testing grant", "+$1,000.00"],
    ]);
  });

  it("says so when it can't read the balance, rather than show none", async () => {
    const engine = priya();
    engine.handlers["balance.read"] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "The ledger is unreadable." });
    const balance = await account(engine);
    expect(
      await balance.findByText("Atlas can't read your Atlas balance right now, so it shows none."),
    ).toBeVisible();
  });
});

describe("the Atlas mailboxes on Account (atlas_mailbox.list)", () => {
  const account = async (engine: FakeEngine) => {
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Settings");
    await user.click(within(tabs()).getByRole("button", { name: "Account" }));
    await screen.findByRole("article", { name: "Studio" });
  };
  const mailbox = (address: string, state: AtlasMailboxState, ends: number) => ({
    address,
    domain: address.split("@")[1] ?? "",
    order_id: "order-1",
    months: 1,
    ends_at: ends / 1000,
    state,
  });

  it("lists each Atlas mailbox, how it stands and when it ends, the soonest first", async () => {
    const engine = priya();
    engine.atlasMailboxes.listed = [
      mailbox("sam@reachacme.com", "ordered", Date.UTC(2026, 10, 9, 15)),
      mailbox("jo@tryreach.com", "ready", Date.UTC(2027, 0, 9, 15)),
    ];
    await account(engine);

    const listed = within(await screen.findByRole("region", { name: "Atlas mailboxes" }));
    expect(listed.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "sam@reachacme.com · Getting readyEnds November 9, 2026",
      "jo@tryreach.com · Ready to sendEnds January 9, 2027",
    ]);
  });

  it("shows a renewed mailbox's new end, and one that ended unrenewed as ended", async () => {
    const engine = priya();
    engine.atlasMailboxes.listed = [
      mailbox("ann@getreach.co", "ended", Date.UTC(2026, 10, 9, 15)),
      mailbox("bo@getreach.co", "ending", Date.UTC(2026, 10, 9, 15)),
      { ...mailbox("sam@reachacme.com", "ready", Date.UTC(2026, 11, 9, 15)), months: 2 },
    ];
    await account(engine);

    const listed = within(await screen.findByRole("region", { name: "Atlas mailboxes" }));
    expect(listed.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "ann@getreach.co · EndedEnded November 9, 2026",
      "bo@getreach.co · EndingEnd date November 9, 2026",
      "sam@reachacme.com · Ready to sendEnds December 9, 2026",
    ]);
  });

  it("shows none where the rep has no Atlas mailboxes", async () => {
    await account(priya());

    expect(screen.queryByRole("region", { name: "Atlas mailboxes" })).toBeNull();
  });
});

it("shows the health of a source selected on a Device", async () => {
  const engine = priya();
  engine.handlers["source.list"] = (_params, { answer }) =>
    answer({
      catalogue: [],
      connections: [
        {
          connection_id: "this-mac",
          provider: "apple_notes",
          product: "Apple Notes",
          state: "monitoring",
          reason: "Bounded current-state checks cover 1 selected source(s) on this Device.",
          pending: 0,
        },
      ],
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Settings");
  await user.click(within(tabs()).getByRole("button", { name: "Account" }));
  const device = within(await screen.findByRole("article", { name: "Studio" }));
  expect(await device.findByText("Apple Notes · Monitoring")).toBeVisible();
  expect(
    device.getByText("Bounded current-state checks cover 1 selected source(s) on this Device."),
  ).toBeVisible();
});

it.each([
  ["balance.read", "Atlas balance", "Billing"],
  ["atlas_mailbox.list", "Atlas mailboxes", "Account"],
] as const)("a failed %s read can be retried on its page", async (method, region, page) => {
  const engine = priya();
  const handler = engine.handlers[method];
  engine.handlers[method] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Settings");
  await user.click(within(tabs()).getByRole("button", { name: page }));
  const section = within(await screen.findByRole("region", { name: region }));
  const retry = await section.findByRole("button", { name: "Try again" });
  const before = engine.requests.filter((request) => request.method === method).length;
  Object.assign(engine.handlers, { [method]: handler });
  await user.click(retry);
  await waitFor(() =>
    expect(engine.requests.filter((request) => request.method === method).length).toBe(before + 1),
  );
  await waitFor(() =>
    expect(screen.queryByText(new RegExp(`can't read your ${region}`))).toBeNull(),
  );
});
