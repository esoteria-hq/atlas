// Pages that open at once.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakePeople } from "./fake-people";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow, railTo, signIn } from "./open-main-window";
import { engineDoes } from "./open-session";

const PRIYA = pageOf(
  entryOf({ path: "people/priya-shah.md", name: "Priya Shah", tab: "clients" }),
  { body: "## Where things stand\n\nAsked for pricing on 8 Oct." },
);

function engineWithPriya(): FakeEngine {
  const engine = new FakeEngine();
  engine.rolodexPages.add(PRIYA);
  return engine;
}

const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));
const holdsRolodex = (shelf: ReturnType<typeof memoryShelf>) =>
  [...shelf.reads.values()].some(({ read }) => read.queryKey.join(" ") === "people pages all");
const asked = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).length;
const written = () => act(() => vi.advanceTimersByTimeAsync(1_000));

describe("reading pages before they open", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("reads every page once Atlas answers, while the window is idle", async () => {
    vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
      setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
    );
    vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
    const engine = engineWithPriya();
    const { user } = await openMainWindow({ engine });

    await waitFor(() => {
      for (const method of ["rolodex.pages", "routine.list", "document.list", "memory.overview"])
        expect(engine.calls).toContain(method);
    });
    expect(asked(engine, "rolodex.pages")).toBe(1);
    expect(engine.rolodexPages.asked).toEqual([{ tab: "all", skip: 0, limit: 50, reach: 4 }]);
    engine.answering = false;
    await railTo(user, "Rolodex");

    expect(screen.getByRole("button", { name: /Priya Shah/ })).toBeInTheDocument();
  });

  it("never reads a Rolodex page ahead, since reading one has Atlas write its overview", async () => {
    vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
      setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
    );
    vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
    const engine = engineWithPriya();
    const { user } = await openMainWindow({ engine });
    await waitFor(() => expect(engine.calls).toContain("memory.overview"));

    await user.hover(rail().getByRole("button", { name: "Rolodex" }));
    await railTo(user, "Rolodex");
    await user.hover(await screen.findByRole("button", { name: /Priya Shah/ }));
    await engineDoes(() => undefined);

    expect(asked(engine, "rolodex.page")).toBe(0);
  });

  it("reads Settings' Vault ahead into the window, never onto this computer's disk", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
      setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
    );
    vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
    const shelf = memoryShelf();
    const engine = engineWithPriya();
    await openMainWindow({ engine, pageCopy: shelf });

    await waitFor(() => {
      for (const method of ["vault.list", "secret.list"]) expect(engine.calls).toContain(method);
    });
    await written();

    const kept = [...shelf.reads.values()].map(({ read }) => read.queryKey[0]);
    expect(kept).not.toContain("vault");
    expect(kept).not.toContain("secrets");
  });

  it("reads a page as the pointer comes over it in the rail", async () => {
    const engine = engineWithPriya();
    const { user } = await openMainWindow({ engine });
    expect(asked(engine, "rolodex.pages")).toBe(0);

    await user.hover(rail().getByRole("button", { name: "Rolodex" }));
    await waitFor(() => expect(asked(engine, "rolodex.pages")).toBe(1));
    engine.answering = false;
    await railTo(user, "Rolodex");

    expect(screen.getByRole("button", { name: /Priya Shah/ })).toBeInTheDocument();
  });

  it("reads Routines' templates as the pointer comes over it, never routine.upcoming", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    expect(asked(engine, "routine.templates")).toBe(0);

    await user.hover(rail().getByRole("button", { name: "Routines" }));

    await waitFor(() => {
      expect(asked(engine, "routine.templates")).toBe(1);
    });
    expect(asked(engine, "routine.upcoming")).toBe(0);
  });

  it("reads the Work page and each area's own reads as the pointer comes over them, never the money apps", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    const asks = (method: string) =>
      engine.requests
        .filter((request) => request.method === method)
        .map((request) => JSON.stringify(request.params));
    expect(asks("can.list")).toEqual([]);

    await user.hover(rail().getByRole("button", { name: "Work" }));
    await waitFor(() =>
      expect(new Set(asks("can.list"))).toEqual(
        new Set(
          ["make", "sales", "marketing", "finance", "operations"].map((area) =>
            JSON.stringify({ area }),
          ),
        ),
      ),
    );
    await user.click(rail().getByRole("button", { name: "Work" }));
    const workMenu = within(await screen.findByRole("menu", { name: "Work" }));
    await user.hover(workMenu.getByRole("menuitem", { name: "Operations" }));
    await waitFor(() => expect(asked(engine, "open_item.list")).toBe(1));
    await user.hover(workMenu.getByRole("menuitem", { name: "Sales" }));
    await waitFor(() => expect(asked(engine, "prospect_list.list")).toBe(1));
    await user.hover(workMenu.getByRole("menuitem", { name: "Finance" }));
    await waitFor(() =>
      expect(asks("financial.summary")).toContain(JSON.stringify({ area: "finance" })),
    );

    expect(asked(engine, "finance.picture")).toBe(0);
  });

  // A page reached by the keyboard was read only once opened, as only the pointer read
  // ahead.
  it("reads a page as the keyboard comes to it in the rail", async () => {
    const engine = engineWithPriya();
    await openMainWindow({ engine });
    expect(asked(engine, "rolodex.pages")).toBe(0);

    act(() => rail().getByRole("button", { name: "Rolodex" }).focus());

    await waitFor(() => expect(asked(engine, "rolodex.pages")).toBe(1));
  });
});

describe("the page copy in the window", () => {
  beforeEach(() => {
    vi.stubGlobal("indexedDB", undefined);
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("waits for restored page data before using the navigation", async () => {
    const shelf = memoryShelf();
    let release: () => void = () => {};
    const restoring = new Promise<void>((resolve) => {
      release = resolve;
    });
    const all = shelf.all;
    shelf.all = async () => {
      await restoring;
      return all();
    };
    const { user } = await openMainWindow({ engine: engineWithPriya(), pageCopy: shelf });
    const navigating = railTo(user, "Rolodex");
    release();
    await navigating;
    expect(await screen.findByRole("button", { name: /Priya Shah/ })).toBeInTheDocument();
  });

  it("opens the next window's Rolodex with what it last showed, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: engineWithPriya(), pageCopy: shelf });
    await railTo(first.user, "Rolodex");
    await screen.findByRole("button", { name: /Priya Shah/ });
    await written();
    await waitFor(() => expect(holdsRolodex(shelf)).toBe(true));
    cleanup();

    const silent = engineWithPriya();
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    silent.answering = false;
    await railTo(next.user, "Rolodex");

    expect(screen.getByRole("button", { name: /Priya Shah/ })).toBeInTheDocument();
  });

  it("opens the next window's Needs you and its count with the cards last shown, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const withDraft = () => {
      const engine = engineWithPriya();
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      return engine;
    };
    const first = await openMainWindow({ engine: withDraft(), pageCopy: shelf });
    await railTo(first.user, /^Needs you/);
    await screen.findByRole("heading", { name: /^Today/ });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "approval-list",
      ),
    );
    cleanup();

    const silent = withDraft();
    silent.handlers["approval.list"] = () => undefined;
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    expect(screen.getByRole("button", { name: /^Needs you, 1/ })).toBeInTheDocument();
    await railTo(next.user, /^Needs you/);

    expect(screen.getByRole("heading", { name: /^Today/ })).toBeInTheDocument();
    expect(screen.queryByLabelText("Loading")).toBeNull();
  });

  it("never brings back a card the user decided, even in a window closed at once", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const withDraft = () => {
      const engine = engineWithPriya();
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      return engine;
    };
    const first = await openMainWindow({ engine: withDraft(), pageCopy: shelf });
    await railTo(first.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: PRICING_DRAFT.summary });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "approval-list",
      ),
    );
    await first.user.click(within(card).getByRole("button", { name: "Send" }));
    cleanup();

    const silent = withDraft();
    silent.handlers["approval.list"] = () => undefined;
    await openMainWindow({ engine: silent, pageCopy: shelf });

    expect(await screen.findByRole("button", { name: /^Needs you$/ })).toBeInTheDocument();
  });

  it("says Needs you's cards from the copy may be out of date while Atlas doesn't send the list", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const withDraft = () => {
      const engine = engineWithPriya();
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      return engine;
    };
    await openMainWindow({ engine: withDraft(), pageCopy: shelf });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "approval-list",
      ),
    );
    cleanup();

    const silent = withDraft();
    silent.handlers["approval.list"] = () => undefined;
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    await railTo(next.user, /^Needs you/);
    await screen.findByRole("region", { name: PRICING_DRAFT.summary });
    // Not at once: a launch whose Atlas answers within a moment never says it.
    expect(
      screen.queryByText("This may be out of date. Atlas will refresh it when it can."),
    ).toBeNull();

    await act(() => vi.advanceTimersByTimeAsync(5_000));

    expect(
      await screen.findByText("This may be out of date. Atlas will refresh it when it can."),
    ).toBeInTheDocument();
  });

  it("never says Needs you's cards may be out of date once Atlas sent the list", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const withDraft = () => {
      const engine = engineWithPriya();
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      return engine;
    };
    await openMainWindow({ engine: withDraft(), pageCopy: shelf });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "approval-list",
      ),
    );
    cleanup();

    const next = await openMainWindow({ engine: withDraft(), pageCopy: shelf });
    await railTo(next.user, /^Needs you/);
    await screen.findByRole("region", { name: PRICING_DRAFT.summary });
    await act(() => vi.advanceTimersByTimeAsync(6_000));

    expect(
      screen.queryByText("This may be out of date. Atlas will refresh it when it can."),
    ).toBeNull();
  });

  it("opens the next window's Set aside from the copy, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const asideUntil = Math.floor(Date.now() / 1000) + 86_400;
    const withAside = () => {
      const engine = engineWithPriya();
      engine.cards.set(PRICING_DRAFT.id, {
        ...structuredClone(PRICING_DRAFT),
        lifecycle: { status: "pending", set_aside_until: asideUntil },
      });
      return engine;
    };
    const first = await openMainWindow({ engine: withAside(), pageCopy: shelf });
    await railTo(first.user, /^Needs you/);
    await screen.findByRole("region", { name: "Set aside" });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "set-aside-cards",
      ),
    );
    cleanup();

    const silent = withAside();
    silent.handlers["approval.list"] = () => undefined;
    silent.handlers["execution.list"] = () => undefined;
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    await railTo(next.user, /^Needs you/);

    expect(screen.getByRole("region", { name: "Set aside" })).toBeInTheDocument();
  });

  it("opens the next window's Rolodex page with its reminder, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const withEmail = () => {
      const engine = new FakeEngine();
      engine.rolodexPages.add(
        pageOf(
          entryOf({
            path: "people/priya-shah.md",
            name: "Priya Shah",
            tab: "clients",
            emails: ["priya@acme.com"],
          }),
          {
            handles: ["priya@acme.com"],
            body: "## Where things stand\n\nAsked for pricing on 8 Oct.",
          },
        ),
      );
      return engine;
    };
    const people = new FakePeople([]);
    people.reminders = [
      {
        id: "r1",
        email: "priya@acme.com",
        day: "2099-01-05",
        at: "2099-01-05T07:00:00",
        what: "Call Priya",
      },
    ];
    const openPriya = async (window: Awaited<ReturnType<typeof openMainWindow>>) => {
      await railTo(window.user, "Rolodex");
      await window.user.click(
        await within(await screen.findByRole("tabpanel")).findByRole("button", {
          name: /Priya Shah/,
        }),
      );
      await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
    };
    const first = await openMainWindow({
      engine: withEmail(),
      pageCopy: shelf,
      sources: people.reminderSources,
    });
    await openPriya(first);
    await waitFor(() => expect(screen.getByRole("button", { name: "Remind me" })).toBeDisabled());
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey.join(" "))).toContain(
        "people reminders priya@acme.com",
      ),
    );
    cleanup();

    const next = await openMainWindow({
      engine: withEmail(),
      pageCopy: shelf,
      sources: { ...people.reminderSources, reminders: () => new Promise(() => undefined) },
    });
    await openPriya(next);

    expect(screen.getByRole("button", { name: "Remind me" })).toBeDisabled();
  });

  // An email is never kept on this computer (docs/adr/2026-10-24-the-desktop-keeps-a-page-copy.md),
  // so it is read as the pointer comes to Show.
  it("reads a card's thread as the pointer comes to Show the thread, never keeping it", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const withReply = () => {
      const engine = engineWithPriya();
      if (PRICING_DRAFT.body.kind !== "email.send") throw new Error("PRICING_DRAFT is an email");
      engine.cards.set(PRICING_DRAFT.id, {
        ...structuredClone(PRICING_DRAFT),
        body: {
          kind: "email.send",
          email: {
            ...structuredClone(PRICING_DRAFT.body.email),
            thread_id: "thread-1",
            replying_to: {
              sender: "Priya Shah",
              date: "2026-10-08T09:00:00",
              subject: "Pricing",
              preview: "Thanks for the call.",
              messages: 2,
            },
          },
        },
      });
      engine.handlers["approval.thread"] = (_params, { answer }) =>
        answer({
          messages: [
            {
              message_id: "m1",
              sender: "Priya Shah <priya@acme.com>",
              date: "Tue, 8 Oct 2026 09:00:00 +0000",
              preview: "Could you send pricing by Friday?",
              mine: false,
              draft: false,
            },
            {
              message_id: "m2",
              sender: "Priya Shah <priya@acme.com>",
              date: "Wed, 9 Oct 2026 09:00:00 +0000",
              preview: "Thanks for the call.",
              mine: false,
              draft: false,
            },
          ],
        });
      return engine;
    };
    const engine = withReply();
    const first = await openMainWindow({ engine, pageCopy: shelf });
    await railTo(first.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: PRICING_DRAFT.summary });
    const show = within(card).getByRole("button", { name: /^Show the thread/ });
    await first.user.hover(show);
    await waitFor(() => expect(asked(engine, "approval.thread")).toBe(1));
    engine.handlers["approval.thread"] = () => undefined;
    await first.user.click(show);

    expect(screen.getByText(/Could you send pricing by Friday\?/)).toBeInTheDocument();
    await written();
    const kept = [...shelf.reads.values()].map(({ read }) => read.queryKey[0]);
    expect(kept).toContain("approval-list");
    expect(kept).not.toContain("email-thread");
  });

  it("opens Needs you's count from a copy that lands after the window drew without it", async () => {
    const shelf = memoryShelf();
    const { PRICING_DRAFT } = await import("./fake-execution-reviews");
    const withDraft = () => {
      const engine = engineWithPriya();
      engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
      return engine;
    };
    await openMainWindow({ engine: withDraft(), pageCopy: shelf });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "approval-list",
      ),
    );
    cleanup();
    let release: () => void = () => {};
    const restoring = new Promise<void>((resolve) => {
      release = resolve;
    });
    const all = shelf.all;
    shelf.all = async () => {
      await restoring;
      return all();
    };

    const silent = withDraft();
    silent.handlers["approval.list"] = () => undefined;
    await openMainWindow({ engine: silent, pageCopy: shelf });
    expect(screen.getByRole("button", { name: /^Needs you$/ })).toBeInTheDocument();
    await act(async () => release());

    expect(await screen.findByRole("button", { name: /^Needs you, 1/ })).toBeInTheDocument();
  });

  it("opens the next window's Home with its discovery line, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const waiting = () => {
      const engine = engineWithPriya();
      engine.discovery = { ...engine.discovery, state: "waiting" };
      return engine;
    };
    await openMainWindow({ engine: waiting(), pageCopy: shelf });
    await screen.findByText("Connect your email and Atlas starts looking.");
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "first-discovery",
      ),
    );
    cleanup();

    const silent = waiting();
    silent.handlers["discovery.status"] = () => undefined;
    await openMainWindow({ engine: silent, pageCopy: shelf });

    expect(screen.getByText("Connect your email and Atlas starts looking.")).toBeInTheDocument();
  });

  it("opens the next window's Routines from the copy for a user with none of their own", async () => {
    const shelf = memoryShelf();
    const first = await openMainWindow({ engine: engineWithPriya(), pageCopy: shelf });
    await railTo(first.user, "Routines");
    await screen.findByText("Morning brief");
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toEqual(
        expect.arrayContaining(["routines", "routine-suggestions"]),
      ),
    );
    cleanup();

    const silent = engineWithPriya();
    silent.handlers["routine.list"] = () => undefined;
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    await railTo(next.user, "Routines");

    expect(screen.getByText("Morning brief")).toBeInTheDocument();
  });

  it("opens the next window's apps routines can read from the copy", async () => {
    const shelf = memoryShelf();
    const watching = () => {
      const engine = engineWithPriya();
      engine.handlers["source.list"] = (_params, { answer }) =>
        answer({
          catalogue: [
            { provider: "google", transport: "push", reason: "", products: ["Gmail", "Calendar"] },
          ],
          connections: [
            {
              connection_id: "google",
              provider: "google",
              product: "Gmail",
              state: "monitoring",
              reason: "",
            },
          ],
        });
      return engine;
    };
    const first = await openMainWindow({ engine: watching(), pageCopy: shelf });
    await railTo(first.user, "Routines");
    await within(await screen.findByRole("region", { name: "What routines can read" })).findByText(
      "Gmail",
    );
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain(
        "source-health",
      ),
    );
    cleanup();

    const silent = watching();
    silent.handlers["source.list"] = () => undefined;
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    await railTo(next.user, "Routines");

    expect(
      within(screen.getByRole("region", { name: "What routines can read" })).getByText("Gmail"),
    ).toBeInTheDocument();
  });

  it("opens the next window's Connectors with its Research shelf, before Atlas answers", async () => {
    const shelf = memoryShelf();
    const researching = () => {
      const engine = new FakeEngine();
      engine.servePublicResearch();
      return engine;
    };
    const first = await openMainWindow({ engine: researching(), pageCopy: shelf });
    await railTo(first.user, /^Connectors/);
    await screen.findByRole("button", { name: "Connect Hacker News" });
    await written();
    await waitFor(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toEqual(
        expect.arrayContaining(["public-research", "public-feeds"]),
      ),
    );
    cleanup();

    const silent = researching();
    silent.handlers["research.sources"] = () => undefined;
    silent.handlers["research.feed_list"] = () => undefined;
    const next = await openMainWindow({ engine: silent, pageCopy: shelf });
    await railTo(next.user, /^Connectors/);

    expect(screen.getByRole("button", { name: "Connect Hacker News" })).toBeInTheDocument();
  });

  it("is forgotten when the user signs out", async () => {
    const shelf = memoryShelf();
    const { user } = await openMainWindow({ engine: engineWithPriya(), pageCopy: shelf });
    const reopen = vi.spyOn(window.atlas.signIn, "reopen");
    await railTo(user, "Rolodex");
    await screen.findByRole("button", { name: /Priya Shah/ });
    await written();
    await waitFor(() => expect(holdsRolodex(shelf)).toBe(true));

    await railTo(user, "Settings");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(reopen).toHaveBeenCalled());

    expect(shelf.reads.size).toBe(0);
  });

  it("is forgotten when the user was signed out elsewhere", async () => {
    const shelf = memoryShelf();
    const engine = engineWithPriya();
    const { user } = await openMainWindow({ engine, pageCopy: shelf });
    await railTo(user, "Rolodex");
    await screen.findByRole("button", { name: /Priya Shah/ });
    await written();
    await waitFor(() => expect(holdsRolodex(shelf)).toBe(true));

    signIn.verdict = "signed-out";
    onTestFinished(() => {
      signIn.verdict = "signed-in";
    });
    engine.refusing = true;
    await engineDoes(() => engine.drop());

    expect(
      await screen.findByRole("heading", { name: "This computer is signed out." }),
    ).toBeVisible();
    await waitFor(() => expect(shelf.reads.size).toBe(0));
  });
});
