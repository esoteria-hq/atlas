// What Atlas knows read from the engine (memory.overview, memory.files).
import { onlineManager } from "@tanstack/react-query";
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { NO_MEMORY_FILES } from "./fake-memory-engine";
import { openMainWindow, railTo, searchTo, settingsTo } from "./open-main-window";
import { engineDoes } from "./open-session";

const NOW = new Date(2026, 9, 9, 9, 30);
const on = (day: number, hour = 9, minute = 0) =>
  new Date(2026, 9, day, hour, minute).getTime() / 1000;
const ACME_CHAT = { kind: "chat" as const, title: "Acme renewal" };

function engineThatKnows(): FakeEngine {
  const engine = new FakeEngine();
  engine.whatAtlasKnows.overview = {
    points: [
      {
        id: "about:1",
        text: "Dana covers the Nordics.",
        shown: "Dana covers the Nordics.",
        group: "you",
        kind: "about",
        source: ACME_CHAT,
        at: on(8),
        raw: null,
      },
      {
        id: "preferences:2",
        text: "Short replies.",
        shown: "Short replies.",
        group: "you",
        kind: "preference",
        source: null,
        at: null,
        raw: null,
      },
      {
        id: "business:3",
        text: "Acme renews in May.",
        shown: "Acme renews in May.",
        group: "remembered",
        kind: "business",
        source: ACME_CHAT,
        at: on(8),
        raw: null,
      },
      {
        id: "selling:the_ask",
        text: "The ask: A 20 minute call",
        shown: "The ask: A 20 minute call",
        group: "remembered",
        kind: "selling",
        source: null,
        at: null,
        raw: "A 20 minute call",
      },
    ],
    unavailable: [],
  };
  engine.whatAtlasKnows.files = {
    ...NO_MEMORY_FILES,
    business: {
      lines: [
        { text: "Acme renews in May.", shown: "Acme renews in May.", source: ACME_CHAT, at: on(8) },
      ],
      rewritten_at: null,
      next_at: null,
      dropped: [
        {
          text: "Acme renews in March.",
          shown: "Acme renews in March.",
          why: "corrected",
          at: on(8),
          to: "Acme renews in May.",
          to_shown: "Acme renews in May.",
        },
      ],
    },
    selling: [{ key: "the_ask", value: "A 20 minute call", shown: "A 20 minute call" }],
    about: {
      lines: [
        {
          text: "Dana covers the Nordics.",
          shown: "Dana covers the Nordics.",
          source: ACME_CHAT,
          at: on(8),
        },
      ],
      used: 120,
      cap: 4000,
    },
    context: [
      {
        text: "Closing Acme before the quarter ends.",
        shown: "Closing Acme before the quarter ends.",
        source: null,
        at: null,
      },
    ],
    preferences: [{ text: "Short replies.", shown: "Short replies.", source: null, at: null }],
    voice: {
      lines: ["Writes warm, short emails."],
      learned: [],
      said: [],
      read_from: null,
      read_on: "2026-10-02",
      learned_at: null,
    },
    learned: {
      lines: [
        {
          key: "c1",
          text: "Acme renews in May.",
          shown: "Acme renews in May.",
          file: "business",
          source: ACME_CHAT,
          reader: null,
          at: on(8, 10, 15),
          said: "Acme moved their renewal to May",
        },
        {
          key: "c2",
          text: "Globex buys in Q4.",
          shown: "Globex buys in Q4.",
          file: null,
          source: null,
          reader: "a routine",
          at: on(7, 6),
          said: null,
        },
      ],
      heard: [],
    },
  };
  return engine;
}

async function openKnows(engine: FakeEngine, platform?: string) {
  const page = await openMainWindow({ engine, platform });
  await searchTo(page.user, "What Atlas knows");
  await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
  return page;
}

async function openSection(user: Awaited<ReturnType<typeof openKnows>>["user"], name: string) {
  const details = screen.queryByRole("button", { name: "Everything Atlas knows" });
  if (details) await user.click(details);
  const nav = await screen.findByRole("navigation", { name: "What Atlas knows, by section" });
  await user.click(within(nav).getByRole("button", { name: new RegExp(`^${name}`) }));
  return screen.getByRole("article", { name });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

it.each(["Privacy", "the command palette"])(
  "refreshes a prefetched empty overview on first open from %s",
  async (route) => {
    vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
      setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
    );
    vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
    let answer: () => void = () => undefined;
    const refreshed = new Promise<void>((resolve) => {
      answer = resolve;
    });
    try {
      const engine = new FakeEngine();
      const { user } = await openMainWindow({ engine, platform: "linux" });
      const reads = () => engine.requests.filter(({ method }) => method === "memory.overview");
      if (route === "Privacy") await settingsTo(user, "Privacy");
      await eventually(() => expect(reads()).toHaveLength(1));

      engine.whatAtlasKnows.overview = engineThatKnows().whatAtlasKnows.overview;
      engine.handlers["memory.overview"] = (params, exchange) => {
        void refreshed.then(() =>
          engine.whatAtlasKnows.handlers["memory.overview"](params, exchange),
        );
      };

      if (route === "Privacy") {
        const memory = screen.getByText("What Atlas knows").closest("li");
        if (!memory) throw new Error("Privacy's memory row is missing");
        await user.click(within(memory).getByRole("button", { name: "Open" }));
      } else {
        await searchTo(user, "What Atlas knows");
      }
      await screen.findByRole("heading", { name: "What Atlas knows" });
      expect(reads()).toHaveLength(2);
      expect(screen.queryByText("Atlas hasn't learned anything yet.")).not.toBeInTheDocument();

      answer();
      expect(await screen.findByRole("button", { name: /^Acme renews in May\./ })).toBeVisible();
      expect(screen.getByRole("textbox", { name: "Find a memory" })).toBeVisible();
      expect(screen.getByRole("button", { name: "Everything Atlas knows" })).toBeVisible();
    } finally {
      answer();
      vi.unstubAllGlobals();
    }
  },
);

it.each(["Privacy", "the command palette"])(
  "reads again on open and early reopen from %s while older overviews are in flight",
  async (route) => {
    vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
      setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
    );
    vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
    const engine = new FakeEngine();
    const answers: (() => void)[] = [];
    engine.handlers["memory.overview"] = (_params, { answer }) => {
      const snapshot = structuredClone(engine.whatAtlasKnows.overview);
      answers.push(() => answer(snapshot));
    };
    const { user } = await openMainWindow({ engine, platform: "linux" });
    const open = async () => {
      if (route === "Privacy") {
        await settingsTo(user, "Privacy");
        const memory = screen.getByText("What Atlas knows").closest("li");
        if (!memory) throw new Error("Privacy's memory row is missing");
        await user.click(within(memory).getByRole("button", { name: "Open" }));
      } else {
        await searchTo(user, "What Atlas knows");
      }
      await screen.findByRole("heading", { name: "What Atlas knows" });
    };

    try {
      await eventually(() => expect(answers).toHaveLength(1));
      engine.whatAtlasKnows.overview = engineThatKnows().whatAtlasKnows.overview;
      await open();
      await railTo(user, "Home");
      await eventually(() =>
        expect(screen.queryByRole("heading", { name: "What Atlas knows" })).not.toBeInTheDocument(),
      );
      await open();

      await engineDoes(() => {
        answers[0]?.();
        if (answers.length > 2) answers[1]?.();
      });
      expect(screen.queryByText("Atlas hasn't learned anything yet.")).not.toBeInTheDocument();
      expect(answers).toHaveLength(3);

      await engineDoes(() => answers[2]?.());
      expect(await screen.findByRole("button", { name: /^Acme renews in May\./ })).toBeVisible();
    } finally {
      for (const answer of answers) answer();
    }
  },
);

it("does not show a cached empty overview while the new read is paused", async () => {
  const engine = new FakeEngine();
  const { user } = await openKnows(engine);
  expect(await screen.findByText("Atlas hasn't learned anything yet.")).toBeVisible();
  await railTo(user, "Home");
  await eventually(() =>
    expect(screen.queryByRole("heading", { name: "What Atlas knows" })).not.toBeInTheDocument(),
  );
  engine.whatAtlasKnows.overview = engineThatKnows().whatAtlasKnows.overview;
  const reads = () => engine.requests.filter(({ method }) => method === "memory.overview").length;
  const before = reads();
  try {
    await engineDoes(() => onlineManager.setOnline(false));
    await searchTo(user, "What Atlas knows");
    await screen.findByRole("heading", { name: "What Atlas knows" });
    expect(reads()).toBe(before);
    expect(screen.queryByText("Atlas hasn't learned anything yet.")).not.toBeInTheDocument();

    await engineDoes(() => onlineManager.setOnline(true));
    expect(await screen.findByRole("button", { name: /^Acme renews in May\./ })).toBeVisible();
  } finally {
    await engineDoes(() => onlineManager.setOnline(true));
  }
});

it("keeps prefetched facts visible while the new read is paused", async () => {
  vi.stubGlobal("requestIdleCallback", (run: IdleRequestCallback) =>
    setTimeout(() => run({ didTimeout: false, timeRemaining: () => 50 }), 0),
  );
  vi.stubGlobal("cancelIdleCallback", (handle: number) => clearTimeout(handle));
  const engine = engineThatKnows();
  const { user } = await openMainWindow({ engine, platform: "linux" });
  const reads = () => engine.requests.filter(({ method }) => method === "memory.overview");
  await eventually(() => expect(reads()).toHaveLength(1));

  try {
    await engineDoes(() => onlineManager.setOnline(false));
    await searchTo(user, "What Atlas knows");
    expect(await screen.findByRole("button", { name: /^Acme renews in May\./ })).toBeVisible();
    expect(reads()).toHaveLength(1);
  } finally {
    await engineDoes(() => onlineManager.setOnline(true));
  }
});

it("warns rather than claiming empty when no points were readable", async () => {
  const engine = new FakeEngine();
  engine.whatAtlasKnows.overview = { points: [], unavailable: ["Facts"] };
  await openKnows(engine);

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Couldn't read Facts. These sections may be incomplete.",
  );
  expect(screen.queryByText("Atlas hasn't learned anything yet.")).not.toBeInTheDocument();
});

it("the overview shows what the engine keeps, each line with the chat it came from", async () => {
  const engine = engineThatKnows();
  await openKnows(engine);

  const you = await screen.findByRole("region", { name: "You and how you work" });
  expect(within(you).getByRole("button", { name: /^Dana covers the Nordics\./ })).toBeVisible();
  expect(within(you).getByText("your ask “Acme renewal”, yesterday")).toBeInTheDocument();
  expect(within(you).getByRole("button", { name: "Short replies." })).toBeInTheDocument();
  const remembered = screen.getByRole("region", { name: "What Atlas remembers" });
  expect(within(remembered).getByRole("button", { name: /^Acme renews in May\./ })).toBeVisible();
  expect(within(remembered).getByText("The ask: A 20 minute call")).toBeInTheDocument();
  expect(engine.requests.map((r) => r.method)).toContain("memory.overview");
});

it("Facts are from the user's work and life, with what left them and why", async () => {
  const { user } = await openKnows(engineThatKnows());
  await user.click(await screen.findByRole("button", { name: "Everything Atlas knows" }));
  const nav = await screen.findByRole("navigation", { name: "What Atlas knows, by section" });

  expect(within(nav).getByRole("button", { name: /^Facts/ })).toHaveTextContent(
    "From your work and life",
  );
  expect(within(nav).queryByText("From your files")).toBeNull();
  const business = await openSection(user, "Facts");
  expect(within(business).getByText("Acme renews in May.")).toBeInTheDocument();
  expect(within(business).getByText("Acme renews in March.")).toBeInTheDocument();
  expect(
    within(business).getByText(/you corrected it, yesterday; it reads “Acme renews in May\.” now/),
  ).toBeInTheDocument();
});

it("About you, Context, How you sell, Preferences and Your voice show the engine's lines", async () => {
  const { user } = await openKnows(engineThatKnows());

  const selling = await openSection(user, "How you sell");
  expect(within(selling).getByText("A 20 minute call")).toBeInTheDocument();
  const about = await openSection(user, "About you");
  expect(within(about).getByText("Dana covers the Nordics.")).toBeInTheDocument();
  const context = await openSection(user, "Context");
  expect(within(context).getByText("Closing Acme before the quarter ends.")).toBeInTheDocument();
  const preferences = await openSection(user, "Preferences");
  expect(within(preferences).getByText("Short replies.")).toBeInTheDocument();
  const voice = await openSection(user, "Your voice");
  expect(within(voice).getByText("Writes warm, short emails.")).toBeInTheDocument();
});

it("Recently learned says where each line came from, the chat or the routine, and the user's words", async () => {
  const { user } = await openKnows(engineThatKnows());
  await user.click(await screen.findByRole("button", { name: "Everything Atlas knows" }));

  expect(
    await screen.findByText(
      "Atlas learned 2 things this week, most recently from your ask “Acme renewal”, yesterday 10:15 am.",
    ),
  ).toBeInTheDocument();
  const learned = await openSection(user, "Recently learned");
  expect(within(learned).getByText("Acme renews in May.")).toBeInTheDocument();
  expect(within(learned).getByText("“Acme moved their renewal to May”")).toBeInTheDocument();
  expect(within(learned).getByText("Globex buys in Q4.")).toBeInTheDocument();
  expect(within(learned).getByText(/^a routine, 6:00 am/)).toBeInTheDocument();
});

it.each(["linux", "win32"])(
  "on %s, a line from what the user wrote on their Mac names the Mac the engine says",
  async (platform) => {
    const engine = engineThatKnows();
    const onTheMac = {
      kind: "glance" as const,
      title: "Dana Reyes",
      channel: "WhatsApp",
      computer: "Mac" as const,
    };
    const [, , business] = engine.whatAtlasKnows.overview.points;
    if (business) business.source = onTheMac;
    const [learned] = engine.whatAtlasKnows.files.learned?.lines ?? [];
    if (learned) learned.source = onTheMac;
    const { user } = await openKnows(engine, platform);

    const remembered = await screen.findByRole("region", { name: "What Atlas remembers" });
    expect(
      within(remembered).getByText(
        "what you wrote on your Mac in WhatsApp “Dana Reyes”, yesterday",
      ),
    ).toBeInTheDocument();
    const recently = await openSection(user, "Recently learned");
    expect(
      within(recently).getByText(/^what you wrote on your Mac in WhatsApp “Dana Reyes”, 10:15 am/),
    ).toBeInTheDocument();
  },
);

it("names the parts the engine couldn't read, and reads the rest", async () => {
  const engine = engineThatKnows();
  engine.whatAtlasKnows.overview = {
    points: engine.whatAtlasKnows.overview.points.filter((p) => p.group === "remembered"),
    unavailable: ["About you", "Context"],
  };
  engine.whatAtlasKnows.files = {
    ...engine.whatAtlasKnows.files,
    about: null,
    context: null,
  };
  const { user } = await openKnows(engine);

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Couldn't read About you, Context. These sections may be incomplete.",
  );
  expect(screen.getByRole("button", { name: /^Acme renews in May\./ })).toBeInTheDocument();
  const about = await openSection(user, "About you");
  expect(
    within(about).getByText(
      "Atlas can't read what Atlas knows about you right now. It comes back when Atlas does.",
    ),
  ).toBeInTheDocument();
});

it("an engine that can't read memory at all says so", async () => {
  const engine = new FakeEngine();
  engine.whatAtlasKnows.failing = true;
  await openKnows(engine);

  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas couldn't read Memory.");
});

it("reads Memory again once the window's own socket opens again", async () => {
  const engine = engineThatKnows();
  engine.whatAtlasKnows.failing = true;
  await openKnows(engine);
  expect(await screen.findByRole("alert")).toHaveTextContent("Atlas couldn't read Memory.");
  engine.whatAtlasKnows.failing = false;

  await engineDoes(() => engine.drop());
  await engineDoes(() => window.dispatchEvent(new Event("online")));

  expect(await screen.findByRole("button", { name: /^Acme renews in May\./ })).toBeInTheDocument();
  expect(screen.queryByText(/Atlas couldn't read Memory/)).toBeNull();
});

it("counts the lines Atlas keeps, not its log, and says the rep's own word plainly", async () => {
  const engine = engineThatKnows();
  engine.whatAtlasKnows.files.learned?.lines.unshift({
    key: "c0",
    text: "Dana covers the Nordics.",
    shown: "Dana covers the Nordics.",
    file: "about",
    source: { kind: "corrected", title: null },
    reader: null,
    at: on(9, 9),
    said: null,
  });
  const { user } = await openKnows(engine);
  await user.click(await screen.findByRole("button", { name: "Everything Atlas knows" }));

  expect(
    await screen.findByText(
      "Atlas learned 3 things this week, most recently when you corrected it, 9:00 am.",
    ),
  ).toBeInTheDocument();
  const glance = within(screen.getByRole("list", { name: "At a glance" }));
  const lines = within(
    screen.getByRole("navigation", { name: "What Atlas knows, by section" }),
  ).getAllByRole("button");
  const kept = lines
    .filter((b) => !/^Recently learned/.test(b.textContent ?? ""))
    .reduce((sum, b) => sum + Number(b.querySelector("em")?.textContent ?? 0), 0);
  expect(glance.getAllByRole("listitem")[0]).toHaveTextContent(`${kept} lines`);
});

it("a line the user kept from what Atlas heard is said as when they kept it", async () => {
  const engine = engineThatKnows();
  engine.whatAtlasKnows.files.learned?.lines.unshift({
    key: "k0",
    text: "Dana covers the Nordics.",
    shown: "Dana covers the Nordics.",
    file: "about",
    source: { kind: "kept", title: null },
    reader: null,
    at: on(9, 9),
    said: null,
  });
  const { user } = await openKnows(engine);
  await user.click(await screen.findByRole("button", { name: "Everything Atlas knows" }));

  expect(
    await screen.findByText(
      "Atlas learned 3 things this week, most recently when you kept what Atlas heard, 9:00 am.",
    ),
  ).toBeInTheDocument();
});

it("a voice learned this week agrees on both pages: its section named, new this week, counted once", async () => {
  const engine = engineThatKnows();
  const { overview, files } = engine.whatAtlasKnows;
  overview.points.push({
    id: "voice:1",
    text: "Writes warm, short emails.",
    shown: "Writes warm, short emails.",
    group: "you",
    kind: "style",
    source: null,
    at: on(9, 9),
    raw: null,
  });
  if (files.voice) files.voice.learned_at = on(9, 9);
  const { user } = await openKnows(engine);

  const you = await screen.findByRole("region", { name: "You and how you work" });
  const voiced = within(you)
    .getByRole("button", { name: /^Writes warm, short emails\./ })
    .closest("li") as HTMLElement;
  expect(within(voiced).getByText("Your voice")).toBeInTheDocument();
  expect(within(voiced).getByText("New this week")).toBeInTheDocument();
  const about = within(you)
    .getByRole("button", { name: /^Dana covers the Nordics\./ })
    .closest("li") as HTMLElement;
  expect(within(about).getByText("About you")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Everything Atlas knows" }));
  expect(
    await screen.findByText(
      "Atlas learned 3 things this week, most recently from your sent mail, 9:00 am.",
    ),
  ).toBeInTheDocument();
  const glance = within(screen.getByRole("list", { name: "At a glance" }));
  expect(glance.getAllByRole("listitem")[1]).toHaveTextContent("3 new this week");
});

it("Heard, not yet kept comes from the engine, and Keep puts the line into its file there", async () => {
  const engine = engineThatKnows();
  const { learned } = engine.whatAtlasKnows.files;
  if (learned)
    learned.heard = [
      {
        key: "lrn_heard",
        text: "Promoted to VP of Sales.",
        shown: "Promoted to VP of Sales.",
        file: "about",
        said: "Congrats on being promoted to VP of Sales!",
        heard_in: "email",
        heard_from: "Dana (dana@globex.com)",
        at: on(9, 8),
      },
    ];
  const { user } = await openKnows(engine);
  const article = await openSection(user, "Recently learned");
  const heard = within(article).getByRole("list", { name: "Heard, not yet kept" });
  expect(
    within(heard).getByText("heard from Dana (dana@globex.com) in an email, today"),
  ).toBeInTheDocument();

  await user.click(within(heard).getByRole("button", { name: "Keep: Promoted to VP of Sales." }));

  await eventually(() =>
    expect(engine.whatAtlasKnows.files.about?.lines.map((l) => l.text)).toContain(
      "Promoted to VP of Sales.",
    ),
  );
  expect(within(article).queryByRole("list", { name: "Heard, not yet kept" })).toBeNull();
});
