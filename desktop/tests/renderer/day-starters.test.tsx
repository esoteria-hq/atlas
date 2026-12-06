// The day's starters Atlas writes ahead (`starters.today`; .scratch/personal-suggestions/spec.md,
// decisions 6 and 7): a new chat offers them, Home's door line and an empty Needs you say the first,
// and a list's Atlas line offers the page's top suggestion; each falls back to today's fixed lines
// while Atlas has written none.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { StartersTodayResult } from "../../src/contract/generated";
import { againAfter } from "../../src/renderer/api/starters";
import { chatStarters, OR_TRY } from "../../src/renderer/app/session/new-chat-invite";
import { atlasSuggests } from "./atlas-suggests";
import type { AskChip, SuggestionReports } from "../../src/renderer/api/page-ask";
import { EMAIL } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { FakeTrail } from "./fake-trail";
import { openMainWindow, railTo, searchTo } from "./open-main-window";

const PREP = {
  icon: "target",
  words: "Prep me for the 14:00 Keel renewal with Dana",
  line: "Your 14:00 today",
} as const;
const REPLY = {
  icon: "mail",
  words: "Go over my draft reply to Priya",
  line: "Your draft to Priya is waiting",
} as const;
const UPDATE = {
  icon: "mail",
  label: "Draft an investor update",
  starts: "Draft an investor update about ",
} as const;

const WRITTEN: StartersTodayResult = {
  from_day: [PREP, REPLY],
  to_try: [UPDATE],
  written: true,
  preparing: false,
};
const DAY = { next: { title: "Acme intro call", time: "3:00 pm" }, stops: [] };

describe("what a new chat offers once Atlas has written the day's starters", () => {
  it("its starters from the day and to try, in place of the lines by rule", () => {
    const { fromDay, toTry } = chatStarters(WRITTEN, DAY);
    expect(fromDay.map((one) => one.words)).toEqual([PREP.words, REPLY.words]);
    expect(fromDay[0]?.line).toBe("Your 14:00 today");
    expect(toTry).toEqual([
      {
        icon: "mail",
        words: "Draft an investor update",
        starts: "Draft an investor update about ",
      },
    ]);
  });

  it("where Atlas wrote none from the day, the meeting by rule and never the fixed sales lines", () => {
    const written = { ...WRITTEN, from_day: [], to_try: [] };
    expect(chatStarters(written, DAY).fromDay.map((one) => one.words)).toEqual([
      "Prep me for Acme intro call",
    ]);
    expect(chatStarters(written, { next: null, stops: [] }).fromDay).toEqual([]);
    expect(chatStarters(written, DAY).toTry).toBe(OR_TRY);
  });

  it("while none is written and none will come, what it showed before: the meeting, then the fixed lines", () => {
    const none = { ...WRITTEN, from_day: [], to_try: [], written: false };
    expect(chatStarters(none, DAY).fromDay.map((one) => one.words)).toEqual([
      "Prep me for Acme intro call",
      "Who has gone quiet this month?",
    ]);
    expect(chatStarters(none, DAY).toTry).toBe(OR_TRY);
  });

  it("while Atlas writes or owes them, the rows by rule and the fixed chips, never the fixed sales lines", () => {
    const writing = { ...WRITTEN, from_day: [], to_try: [], written: false, preparing: true };
    const owed = { ...writing, preparing: false, again_in: 30 };
    for (const starters of [writing, owed]) {
      expect(chatStarters(starters, DAY).fromDay.map((one) => one.words)).toEqual([
        "Prep me for Acme intro call",
      ]);
      expect(chatStarters(starters, { next: null, stops: [] }).fromDay).toEqual([]);
      expect(chatStarters(starters, DAY).toTry).toBe(OR_TRY);
    }
  });
});

describe("an empty new chat with the day's starters", () => {
  async function openNewChat(engine: FakeEngine) {
    const page = await openMainWindow({ engine });
    await page.user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const invite = await screen.findByRole("region", { name: "What should we work on?" });
    return { ...page, invite };
  }
  const rows = (invite: HTMLElement, list: string) =>
    within(within(invite).getByRole("list", { name: list }))
      .getAllByRole("button")
      .map((row) => row.textContent);

  it("shows Atlas's starters, and a press puts their words in the box, unsent", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    const { user, invite } = await openNewChat(engine);

    await waitFor(() =>
      expect(rows(invite, "From your day")).toEqual([
        `${PREP.words}${PREP.line}`,
        `${REPLY.words}${REPLY.line}`,
      ]),
    );
    expect(rows(invite, "Or try")).toEqual(["Draft an investor update"]);
    expect(within(invite).queryByText("Who has gone quiet this month?")).toBeNull();

    await user.click(within(invite).getByRole("button", { name: /^Prep me for the 14:00/ }));
    const box = screen.getByRole("textbox", { name: "Message Atlas" });
    await waitFor(() => expect(box).toHaveValue(PREP.words));
    await user.clear(box);
    await user.click(within(invite).getByRole("button", { name: "Draft an investor update" }));
    await waitFor(() => expect(box).toHaveValue("Draft an investor update about "));
    expect(engine.requests.filter((request) => request.method === "prompt.submit")).toEqual([]);
  });

  it("shows the starters when they arrive, with no reload, and no fixed sales line while Atlas writes them", async () => {
    const engine = new FakeEngine();
    engine.starters = { from_day: [], to_try: [], written: false, preparing: true };
    const { invite } = await openNewChat(engine);
    await waitFor(() => expect(rows(invite, "Or try")).toEqual(OR_TRY.map((one) => one.words)));
    expect(within(invite).queryByText("Who has gone quiet this month?")).toBeNull();
    expect(within(invite).queryByText("What moved in my pipeline this week?")).toBeNull();

    engine.starters = WRITTEN;

    await waitFor(() => expect(rows(invite, "From your day")[0]).toBe(`${PREP.words}${PREP.line}`));
  });

  it("shows the starters Atlas owes it once they are written, with no second visit and no fixed sales line", async () => {
    const engine = new FakeEngine();
    engine.starters = { from_day: [], to_try: [], written: false, preparing: false, again_in: 0.2 };
    const { invite } = await openNewChat(engine);
    await waitFor(() => expect(rows(invite, "Or try")).toEqual(OR_TRY.map((one) => one.words)));
    expect(within(invite).queryByText("Who has gone quiet this month?")).toBeNull();

    engine.starters = WRITTEN;

    await waitFor(() => expect(rows(invite, "From your day")[0]).toBe(`${PREP.words}${PREP.line}`));
  });

  it("shows no fixed sales line before the starters are first read", async () => {
    const engine = new FakeEngine();
    engine.starters = null;
    const { invite } = await openNewChat(engine);

    expect(within(invite).queryByText("Who has gone quiet this month?")).toBeNull();
    expect(rows(invite, "Or try")).toEqual(OR_TRY.map((one) => one.words));
  });
});

describe("how long a visit waits for the starters Atlas owes it", () => {
  const read = (again_in: number | null, preparing = false): StartersTodayResult => ({
    ...WRITTEN,
    preparing,
    again_in,
  });

  it("reads again when they may be written, while that falls within three minutes of the visit", () => {
    expect(againAfter(read(60), 0, 0)).toBe(60_000);
    expect(againAfter(read(60), 0, 120_000)).toBe(60_000);
    expect(againAfter(read(60), 0, 120_001)).toBe(false);
    expect(againAfter(read(600), 0, 0)).toBe(false);
  });

  it("every few seconds while Atlas writes them, and never when none will come", () => {
    expect(againAfter(read(null, true), 0, 10 * 60_000)).toBe(50);
    expect(againAfter(read(null), 0, 0)).toBe(false);
    expect(againAfter(undefined, 0, 0)).toBe(false);
  });
});

describe("with the model off", () => {
  it("a new chat offers the lines by rule, not what Atlas wrote", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    engine.modelProblem = { problem: "Atlas can't reach its AI model.", since: 1, fix: "ours" };
    const { user } = await openMainWindow({ engine });
    await waitFor(() => expect(document.querySelector("[data-model-off]")).not.toBeNull());
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const invite = await screen.findByRole("region", { name: "What should we work on?" });

    expect(within(invite).queryByText(PREP.words)).toBeNull();
    expect(within(invite).getByText("Who has gone quiet this month?")).toBeInTheDocument();
    expect(within(invite).getByRole("button", { name: "Research a company" })).toBeInTheDocument();
  });
});

describe("Home's door line and an empty Needs you say the first starter", () => {
  it("Home says it, and clicked it asks Atlas in a new chat", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    const { user } = await openMainWindow({ engine });

    const door = await screen.findByRole("button", { name: `“${PREP.words}”` });
    await user.click(door);

    expect((await engine.nextRun()).prompt).toBe(PREP.words);
  });

  it("said over Home, it asks Atlas once, in a new chat", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    const { say } = await openMainWindow({ engine });
    await screen.findByRole("button", { name: `“${PREP.words}”` });

    expect((await say(PREP.words)).kind).toBe("acted");
    expect((await engine.nextRun()).prompt).toBe(PREP.words);
    expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
  });

  it("an empty Needs you says it", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: `“${PREP.words}”` })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "“What did you do today?”" })).toBeNull();
  });
});

const TRAIL_ENTRY = {
  id: "e:priya",
  kind: "did" as const,
  text: "Emailed Priya the security answers",
  detail: "Acme pilot",
  from: "inbox-sweep",
  hoursAgo: 2,
};

describe("a list's Atlas line offers the page's top suggestion", () => {
  const ENTRY = {
    id: "e:priya",
    kind: "did" as const,
    text: "Emailed Priya the security answers",
    detail: "Acme pilot",
    from: "inbox-sweep",
    hoursAgo: 2,
  };
  const NOW = new Date(2026, 9, 9, 9, 30);
  const cueNow = () => document.querySelector("[data-ask-cue]");
  const cue = () =>
    waitFor(() => {
      const found = cueNow();
      expect(found).not.toBeNull();
      return found as HTMLElement;
    });

  it("by its label, and clicked it asks the whole question in a new chat", async () => {
    const engine = new FakeEngine();
    const suggests = atlasSuggests({
      "trail list": [
        {
          icon: "mail",
          label: "Check Priya got the answers",
          ask: "Did Priya reply to the security answers I sent?",
        },
      ],
    });
    const { user } = await openMainWindow({
      engine,
      sources: { ...new FakeTrail([ENTRY], NOW).sources, suggestAsks: suggests.suggestAsks },
    });
    await searchTo(user, "What Atlas did");
    await waitFor(() =>
      expect(cueNow()).toHaveTextContent(/and ask\s*“Check Priya got the answers”$/),
    );
    // A list sends no subject: the engine finds the people its lines name.
    expect(suggests.asked[0]?.subject).toBeUndefined();

    await user.click(screen.getByRole("button", { name: "“Check Priya got the answers”" }));

    expect((await engine.nextRun()).prompt).toBe("Did Priya reply to the security answers I sent?");
  });

  it("the page's own sentence when Atlas suggests nothing there", async () => {
    const { user } = await openMainWindow({
      sources: { ...new FakeTrail([ENTRY], NOW).sources, ...atlasSuggests({}) },
    });
    await searchTo(user, "What Atlas did");

    expect(await cue()).toHaveTextContent(/“Which emails went out this month\?”$/);
  });
});

/** Reports kept as the window makes them. */
function reported() {
  const shown: { place: unknown; labels: readonly string[] }[] = [];
  const picked: { place: unknown; chip: AskChip; how: string }[] = [];
  const reportSuggestions: SuggestionReports = {
    shown: async (place, labels) => void shown.push({ place, labels }),
    picked: async (place, chip, how) => void picked.push({ place, chip, how }),
  };
  return { shown, picked, reportSuggestions };
}

const STARTERS = { kind: "starters", id: "" };

describe("the starters report what they showed and which was picked", () => {
  it("a new chat reports Atlas's starters once a visit, and a press as a pick by click", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    const reports = reported();
    const { user } = await openMainWindow({
      engine,
      sources: { reportSuggestions: reports.reportSuggestions },
    });
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const invite = await screen.findByRole("region", { name: "What should we work on?" });
    await user.click(await within(invite).findByRole("button", { name: /^Prep me for the 14:00/ }));
    await user.click(within(invite).getByRole("button", { name: "Draft an investor update" }));

    const shown = reports.shown.filter((one) => one.labels.includes(REPLY.words));
    expect(shown).toEqual([
      { place: STARTERS, labels: [PREP.words, REPLY.words, "Draft an investor update"] },
    ]);
    expect(reports.picked).toEqual([
      {
        place: STARTERS,
        chip: { icon: "target", label: PREP.words, ask: PREP.words },
        how: "click",
      },
      {
        place: STARTERS,
        chip: { icon: UPDATE.icon, label: UPDATE.label, ask: UPDATE.starts },
        how: "click",
      },
    ]);
  });

  it("the lines by rule and the fixed lines report nothing", async () => {
    const engine = new FakeEngine();
    const reports = reported();
    const { user } = await openMainWindow({
      engine,
      sources: { reportSuggestions: reports.reportSuggestions },
    });
    await user.click(screen.getByRole("button", { name: "Start a new chat" }));
    const invite = await screen.findByRole("region", { name: "What should we work on?" });
    await user.click(within(invite).getByRole("button", { name: /^Who has gone quiet/ }));

    expect(reports.shown).toEqual([]);
    expect(reports.picked).toEqual([]);
  });

  async function visitNeedsYou(engine: FakeEngine) {
    const reports = reported();
    const { user } = await openMainWindow({
      engine,
      sources: { reportSuggestions: reports.reportSuggestions },
    });
    await railTo(user, /^Connectors/);
    const before = reports.shown.length;
    await railTo(user, /^Needs you/);
    await screen.findByRole("region", { name: "What needs you" });
    await new Promise((settle) => setTimeout(settle, 100));
    return reports.shown.slice(before);
  }

  it("an empty Needs you reports the first starter shown", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;

    const shown = await visitNeedsYou(engine);

    expect(screen.getByRole("button", { name: `“${PREP.words}”` })).toBeInTheDocument();
    expect(shown).toEqual([{ place: STARTERS, labels: [PREP.words] }]);
  });

  it("a Needs you holding cards reports nothing", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    engine.cards.set(EMAIL.id, structuredClone(EMAIL));

    const shown = await visitNeedsYou(engine);

    expect(screen.queryByText("Nothing is stopping Atlas.")).toBeNull();
    expect(shown).toEqual([]);
  });

  it("an empty Needs you with the model off reports nothing", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    engine.modelProblem = { problem: "Atlas can't reach its AI model.", since: 1, fix: "ours" };

    const shown = await visitNeedsYou(engine);

    expect(screen.getByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    expect(shown).toEqual([]);
  });

  it("Home's door line, said, reports the first starter picked by voice", async () => {
    const engine = new FakeEngine();
    engine.starters = WRITTEN;
    const reports = reported();
    const { say } = await openMainWindow({
      engine,
      sources: { reportSuggestions: reports.reportSuggestions },
    });
    await screen.findByRole("button", { name: `“${PREP.words}”` });

    expect((await say(PREP.words)).kind).toBe("acted");
    expect((await engine.nextRun()).prompt).toBe(PREP.words);
    expect(reports.shown[0]).toEqual({ place: STARTERS, labels: [PREP.words] });
    expect(reports.picked).toEqual([
      {
        place: STARTERS,
        chip: { icon: "target", label: PREP.words, ask: PREP.words },
        how: "voice",
      },
    ]);
  });

  it("a list's example reports itself shown and picked in the list's own place", async () => {
    const engine = new FakeEngine();
    const reports = reported();
    const CHECK = {
      icon: "mail" as const,
      label: "Check Priya got the answers",
      ask: "Did Priya reply to the security answers I sent?",
    };
    const { user } = await openMainWindow({
      engine,
      sources: {
        ...new FakeTrail([TRAIL_ENTRY], new Date(2026, 9, 9, 9, 30)).sources,
        suggestAsks: atlasSuggests({ "trail list": [CHECK] }).suggestAsks,
        reportSuggestions: reports.reportSuggestions,
      },
    });
    await searchTo(user, "What Atlas did");
    await user.click(await screen.findByRole("button", { name: `“${CHECK.label}”` }));

    const place = { kind: "trail list", id: "Trail" };
    expect(reports.shown).toContainEqual({ place, labels: [CHECK.label] });
    expect(reports.picked).toEqual([{ place, chip: CHECK, how: "click" }]);
    expect((await engine.nextRun()).prompt).toBe(CHECK.ask);
  });
});
