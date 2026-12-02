// What the user was shown and picked of a page's suggestions, reported to Atlas
// (suggestion.shown, suggestion.picked; .scratch/personal-suggestions/spec.md, decision 8): a
// page's chips once a visit, never while it has none or for a chip already asked; a pick by click
// and by voice, by where it was shown; and a report that fails changes nothing on the page.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { PageSuggestion } from "../../src/contract/generated";
import type { AskChip, PageRef, SuggestionReports } from "../../src/renderer/api/page-ask";
import type { CopyShelf } from "../../src/renderer/api/page-copy";
import { atlasSuggests } from "./atlas-suggests";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo, searchTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const DANA = pageOf(
  entryOf({
    path: "people/dana-kim.md",
    name: "Dana Kim",
    company: "companies/keel-marine.md",
    company_name: "Keel Marine",
    relationship: "client",
    tab: "clients",
    last_touch: "2026-09-08",
  }),
  { handles: ["dana@keelmarine.com"], body: "Renewal due in March." },
);
const ON_DANA = { kind: "rolodex", id: DANA.entry.path };
const NUDGE: PageSuggestion = {
  icon: "mail",
  label: "Nudge Dana about the renewal",
  ask: "Draft a short nudge to Dana about the renewal.",
};
const TERMS: PageSuggestion = {
  icon: "doc",
  label: "Draft the renewal terms",
  ask: "Draft the renewal terms for Dana.",
};
const BOX = "Ask about Dana, or fix this page";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

function engineWithDana(suggests: PageSuggestion[]): FakeEngine {
  const engine = new FakeEngine();
  engine.rolodexPages.add(structuredClone(DANA));
  engine.pageAsks.suggest = (page) => (page.subject?.id === DANA.entry.path ? suggests : []);
  return engine;
}

async function openDana(engine: FakeEngine, pageCopy?: CopyShelf) {
  const opened = await openMainWindow({ engine, pageCopy, served: { meetings: "engine" } });
  await railTo(opened.user, "Rolodex");
  await opened.user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
  await opened.user.click(
    within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dana Kim/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Dana Kim" });
  return opened;
}

const chip = (label: string) => screen.findByRole("button", { name: `“${label}”` });

it("reports a page's chips once a visit, by the page's subject, and a click as a pick", async () => {
  const engine = engineWithDana([NUDGE, TERMS]);
  const { user } = await openDana(engine);
  await chip(NUDGE.label);

  await waitFor(() =>
    expect(engine.pageAsks.shown).toEqual([{ place: ON_DANA, labels: [NUDGE.label, TERMS.label] }]),
  );
  await user.type(screen.getByRole("textbox", { name: BOX }), "Who is she?");

  await user.click(await chip(NUDGE.label));

  await waitFor(() =>
    expect(engine.pageAsks.picked).toEqual([
      { place: ON_DANA, label: NUDGE.label, ask: NUDGE.ask, how: "click" },
    ]),
  );
  expect(engine.requests.find((r) => r.method === "page.ask")?.params).toMatchObject({
    page: ON_DANA,
    text: NUDGE.ask,
  });
  // The chip asked is hidden; what is left was reported already, so nothing is reported again.
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: `“${NUDGE.label}”` })).toBeNull(),
  );
  expect(engine.pageAsks.shown).toHaveLength(1);
  expect(engine.requests.filter((r) => r.method === "suggestion.shown")).toHaveLength(1);
});

// ESO-484: a Rolodex page's Say line came 1.2 s after the page at every launch (Arjun Kapoor's page,
// run 2026-11-25-14-22-47-35): the suggestions weren't kept, and were asked only after the stay.
it("opens the next window's Say line with what was suggested last, before Atlas answers, reported once", async () => {
  const shelf = memoryShelf();
  await openDana(engineWithDana([NUDGE]), shelf);
  await chip(NUDGE.label);
  await waitFor(() =>
    expect([...shelf.reads.values()].map(({ read }) => read.queryKey[0])).toContain("page-suggest"),
  );
  cleanup();

  const silent = engineWithDana([]);
  silent.handlers["page.suggest"] = () => undefined;
  // The next window comes back on the page the last one was on.
  await openMainWindow({ engine: silent, pageCopy: shelf, served: { meetings: "engine" } });
  await screen.findByRole("heading", { level: 1, name: "Dana Kim" });

  expect(screen.getByRole("button", { name: `“${NUDGE.label}”` })).toBeInTheDocument();
  await waitFor(() =>
    expect(silent.pageAsks.shown).toEqual([{ place: ON_DANA, labels: [NUDGE.label] }]),
  );
});

it("shows what was suggested last for a page whose words changed, until Atlas answers", async () => {
  const engine = engineWithDana([NUDGE]);
  await openDana(engine);
  await chip(NUDGE.label);
  const dana = engine.rolodexPages.pages.get(DANA.entry.path);
  if (dana) dana.body = dana.shown_body = "Renewal signed in March.";
  engine.handlers["page.suggest"] = () => undefined;

  act(() => engine.rolodexChanged());
  await screen.findByText("Renewal signed in March.");

  expect(screen.getByRole("button", { name: `“${NUDGE.label}”` })).toBeInTheDocument();
});

// ESO-484: after a relaunch the Say line drew from the copy, then went at 1.16 s when Atlas's fresh
// read of the page's suggestions failed (run 2026-11-25-15-45-56-35).
it("keeps what was suggested last for a page when Atlas fails to suggest again", async () => {
  const engine = engineWithDana([NUDGE]);
  await openDana(engine);
  await chip(NUDGE.label);
  const dana = engine.rolodexPages.pages.get(DANA.entry.path);
  if (dana) dana.body = dana.shown_body = "Renewal signed in March.";
  engine.handlers["page.suggest"] = (_params, exchange) =>
    exchange.refuse({ code: -32000, message: "suggesting asks for a page failed" });

  act(() => engine.rolodexChanged());
  await screen.findByText("Renewal signed in March.");
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "page.suggest")).toHaveLength(2),
  );

  expect(screen.getByRole("button", { name: `“${NUDGE.label}”` })).toBeInTheDocument();
});

it("reports a chip said over the window as a pick by voice", async () => {
  const engine = engineWithDana([NUDGE]);
  const { say } = await openDana(engine);
  await chip(NUDGE.label);

  expect(await say("Nudge Dana about the renewal")).toMatchObject({ kind: "acted" });

  await waitFor(() =>
    expect(engine.pageAsks.picked).toEqual([
      { place: ON_DANA, label: NUDGE.label, ask: NUDGE.ask, how: "voice" },
    ]),
  );
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "page.ask")?.params).toMatchObject({
      text: NUDGE.ask,
    }),
  );
});

it("reports nothing on a page with no suggestions", async () => {
  const engine = engineWithDana([]);
  await openDana(engine);
  await waitFor(() => expect(engine.pageAsks.suggested).toHaveLength(1));

  expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
  expect(engine.requests.filter((r) => r.method === "suggestion.shown")).toEqual([]);
});

it("a report the engine refuses changes nothing on the page", async () => {
  const engine = engineWithDana([NUDGE, TERMS]);
  engine.pageAsks.reportsFail = true;
  const { user } = await openDana(engine);
  await chip(NUDGE.label);
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "suggestion.shown")).toHaveLength(1),
  );

  await user.click(await chip(NUDGE.label));

  const answers = await screen.findByRole("region", { name: "Answers on this page" });
  expect(
    await within(answers).findByText("Dana asked for the renewal terms in writing."),
  ).toBeInTheDocument();
  expect(await chip(TERMS.label)).toBeEnabled();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByText(/problem/i)).toBeNull();
});

const DOCS: FakeDocument[] = [
  {
    id: "brief-fri",
    kind: "morning",
    title: "Your Friday brief",
    hoursAgo: 3,
    sections: [{ key: "lead", label: "Top priority", lines: ["Call Acme before noon."] }],
  },
];

/** Reports kept as a list page's line makes them. */
function reported() {
  const shown: { place: unknown; labels: readonly string[] }[] = [];
  const picked: { place: unknown; chip: AskChip; how: string }[] = [];
  const reportSuggestions: SuggestionReports = {
    shown: async (place, labels) => void shown.push({ place, labels }),
    picked: async (place, chip, how) => void picked.push({ place, chip, how }),
  };
  return { shown, picked, reportSuggestions };
}

it("a list's line reports its chips once a visit, by the list's kind and title, however often it opens", async () => {
  const reports = reported();
  const { user } = await openMainWindow({
    sources: {
      ...new FakeDocuments(DOCS, new Date(2026, 9, 9, 9, 30)).sources,
      askAboutPage: async (_page: PageRef, question: string) => ({
        text: `Answered: ${question}`,
        looked: [],
      }),
      suggestAsks: atlasSuggests({
        "documents list": [{ icon: "doc", label: "What is new?", ask: "What is new?" }],
      }).suggestAsks,
      reportSuggestions: reports.reportSuggestions,
    },
  });
  await searchTo(user, "Documents");
  const line = () => screen.getByRole("button", { name: /^Atlas wrote 1 document/ });
  await user.click(await screen.findByRole("button", { name: /^Atlas wrote 1 document/ }));
  await chip("What is new?");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(line()).toHaveFocus());
  await user.click(line());
  await user.click(await chip("What is new?"));

  // The line's example at rest, then the box's chips once it opens; opening it again adds none.
  expect(reports.shown).toEqual([
    { place: { kind: "documents list", id: "Documents" }, labels: ["What is new?"] },
    { place: { kind: "documents list", id: "Documents" }, labels: ["What is new?"] },
  ]);
  expect(reports.picked).toEqual([
    {
      place: { kind: "documents list", id: "Documents" },
      chip: { icon: "doc", label: "What is new?", ask: "What is new?" },
      how: "click",
    },
  ]);
});
