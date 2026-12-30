// The page ask (old Atlas paper/page-ask.tsx and line-ask.tsx).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DocSummary, DocumentsList } from "../../src/renderer/api/documents";
import type { PageAnswer, PageRef, PageAnsweredAsk } from "../../src/renderer/api/page-ask";
import { calendarAsk, documentsListAsk, trailAsk } from "../../src/renderer/app/page-ask/page-asks";
import { phrasesSaid } from "../../src/renderer/store/say";
import { atlasSuggests } from "./atlas-suggests";
import { FakeEngine } from "./fake-engine";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { openMainWindow, searchTo, reachBox } from "./open-main-window";
import { sessionLog } from "./open-session";

const NOW = new Date(2026, 9, 9, 9, 30);

const DOCS: FakeDocument[] = [
  {
    id: "brief-fri",
    kind: "morning",
    title: "Your Friday brief",
    hoursAgo: 3,
    sections: [{ key: "lead", label: "Top priority", lines: ["Call Acme before noon."] }],
  },
];

const SUGGESTS = {
  document: [
    { icon: "flag" as const, label: "What needs me first?", ask: "What needs me first?" },
    { icon: "clock" as const, label: "What is due today?", ask: "What is due today?" },
    {
      icon: "mail" as const,
      label: "Who should I reply to first?",
      ask: "Who should I reply to first?",
    },
  ],
  "documents list": [
    { icon: "doc" as const, label: "What is new?", ask: "What is new in my unread documents?" },
  ],
};

function answering(...answers: (string | Error)[]) {
  const asks: { page: PageRef; question: string; before: readonly PageAnsweredAsk[] }[] = [];
  const askAboutPage = async (
    page: PageRef,
    question: string,
    before: readonly PageAnsweredAsk[],
  ) => {
    asks.push({ page, question, before });
    const next = answers.shift() ?? "No answer.";
    if (next instanceof Error) throw next;
    return { text: next, looked: ["calendar"] } satisfies PageAnswer;
  };
  return { asks, askAboutPage };
}

async function openBrief(
  atlas: ReturnType<typeof answering>,
  engine = new FakeEngine(),
  suggests = atlasSuggests(SUGGESTS),
) {
  const page = await openMainWindow({
    engine,
    sources: {
      ...new FakeDocuments(DOCS, NOW).sources,
      askAboutPage: atlas.askAboutPage,
      suggestAsks: suggests.suggestAsks,
    },
  });
  const written = await screen.findByRole("region", { name: "Updates" });
  await page.user.click(within(written).getByRole("button", { name: /^Your Friday brief, / }));
  await screen.findByRole("article", { name: "Your Friday brief" });
  return { ...page, box: () => reachBox("Ask about this brief") };
}

const answers = () => screen.getByRole("region", { name: "Answers on this page" });
const LIST_BOX = "Find a document, or ask about what is in them";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the page ask of a document", () => {
  it("answers about the page, and a suggestion follows up in the same thread", async () => {
    const atlas = answering("Call Priya at Acme first.", "The renewal terms, by 5 pm.");
    const suggests = atlasSuggests(SUGGESTS);
    const { user, box } = await openBrief(atlas, new FakeEngine(), suggests);
    const things = () => screen.getByRole("group", { name: "Things to say" });
    // Beside the sun until the box is open, then under it.
    const suggestions = await screen.findByRole("group", { name: "Things to say" });
    expect(suggests.asked.map((page) => [page.kind, page.lines])).toEqual([
      ["document", ["Top priority", "Call Acme before noon."]],
    ]);
    expect(
      within(suggestions)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["What needs me first?", "What is due today?", "Who should I reply to first?"]);

    await user.type(await box(), "Who do I call first?{Enter}");
    expect(await within(answers()).findByText("Call Priya at Acme first.")).toBeInTheDocument();
    expect(atlas.asks[0]?.page).toEqual({
      kind: "document",
      title: "Your Friday brief",
      lines: ["Top priority", "Call Acme before noon."],
      subject: { kind: "document", id: "brief-fri" },
      conversation: "document-page:brief-fri",
    });
    expect(within(answers()).getByText("Who do I call first?")).toBeInTheDocument();
    expect(
      within(within(answers()).getByRole("list", { name: "Where Atlas looked" })).getAllByRole(
        "listitem",
      ),
    ).toHaveLength(2);

    await user.click(within(things()).getByRole("button", { name: "What is due today?" }));
    expect(await within(answers()).findByText("The renewal terms, by 5 pm.")).toBeInTheDocument();
    expect(atlas.asks[1]?.before).toEqual([
      { question: "Who do I call first?", answer: "Call Priya at Acme first." },
    ]);
    expect(within(things()).queryByRole("button", { name: "What is due today?" })).toBeNull();
    // The one pressed is gone, and the cursor is in the box: Escape shuts it, and stays on the
    // page.
    expect(await box()).toHaveFocus();
    // Opened, put away and opened again, Atlas is asked for things to say once.
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("textbox", { name: "Ask about this brief" })).toBeNull(),
    );
    expect(screen.getByRole("article", { name: "Your Friday brief" })).toBeVisible();
    await box();
    expect(suggests.asked).toHaveLength(1);
  });

  it("keeps the suggestions on one line: one that won't fit whole is neither shown nor said", async () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.matches('[role="group"][aria-label="Things to say"]') ? 300 : 0;
    });
    const nth = (el: HTMLElement) =>
      [...(el.parentElement?.querySelectorAll(":scope > [data-say-chip]") ?? [])].indexOf(el);
    vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.hasAttribute("data-say-chip") ? 40 + nth(this) * 130 : 0;
    });
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.hasAttribute("data-say-chip") ? 120 : 0;
    });
    try {
      await openBrief(answering());
      const suggestions = await screen.findByRole("group", { name: "Things to say" });

      expect(suggestions).toHaveClass("flex-nowrap");
      expect(suggestions).not.toHaveClass("flex-wrap");
      expect(suggestions).toHaveClass("overflow-clip", "[overflow-clip-margin:12px]");
      expect(suggestions).not.toHaveClass("overflow-hidden");
      await waitFor(() =>
        expect(
          within(suggestions)
            .getAllByRole("button")
            .map((b) => b.textContent),
        ).toEqual(["What needs me first?", "What is due today?"]),
      );
      const cut = screen.getByText("Who should I reply to first?").closest("[data-say-chip]");
      expect(cut).toHaveAttribute("aria-hidden", "true");
      expect(cut).toHaveAttribute("inert");
      expect(phrasesSaid("Who should I reply to first?")).toHaveLength(0);
      expect(phrasesSaid("What is due today?")).toHaveLength(1);
    } finally {
      vi.restoreAllMocks();
    }
  });

  it("offers nothing to say when Atlas suggests nothing on the page", async () => {
    await openBrief(answering(), new FakeEngine(), atlasSuggests({}));

    expect(await reachBox("Ask about this brief")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
  });

  it("Continue in a chat opens a new session with the question", async () => {
    const engine = new FakeEngine();
    const { user, box } = await openBrief(answering("Call Priya first."), engine);
    await user.type(await box(), "Who do I call first?{Enter}");
    await within(answers()).findByText("Call Priya first.");

    await user.click(within(answers()).getByRole("button", { name: "Continue in a chat" }));

    expect((await engine.nextRun()).prompt).toBe("Who do I call first?");
    expect(within(sessionLog()).getByText("Who do I call first?")).toBeInTheDocument();
  });

  it("an answer Atlas couldn't give says so, and the question goes back in the box", async () => {
    const { user, box } = await openBrief(answering(new Error("down")));

    await user.type(await box(), "Who do I call first?{Enter}");

    expect(
      await within(answers()).findByText("Atlas hit a problem answering that."),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Ask about this brief" })).toHaveValue(
      "Who do I call first?",
    );
  });
});

describe("the page ask of a list", () => {
  it("a suggestion beside the sun is asked at a press, and answered under the box", async () => {
    const atlas = answering("Your Friday brief is new.");
    const { user } = await openMainWindow({
      sources: {
        ...new FakeDocuments(DOCS, NOW).sources,
        askAboutPage: atlas.askAboutPage,
        suggestAsks: atlasSuggests(SUGGESTS).suggestAsks,
      },
    });
    await searchTo(user, "Documents");
    const box = await reachBox(LIST_BOX);
    expect(box).toHaveAttribute("placeholder", LIST_BOX);
    expect(document.querySelector("[data-ask-cue]")).toBeNull();
    const say = await screen.findByRole("group", { name: "Things to say" });
    await user.click(await within(say).findByRole("button", { name: "What is new?" }));
    expect(await within(answers()).findByText("Your Friday brief is new.")).toBeInTheDocument();
    expect(atlas.asks[0]?.question).toBe("What is new in my unread documents?");
    expect(screen.getByRole("heading", { level: 1, name: "Documents" })).toBeInTheDocument();
  });
});

describe("the one example sentence beside the sun on a list", () => {
  const documents = (n: number): DocumentsList => ({
    documents: DOCS.slice(0, n).map((doc) => ({ title: doc.title }) as DocSummary),
    today: "2026-10-09",
    counts: { today: n, unread: 0 },
  });
  const calendar = (connected: boolean) =>
    calendarAsk({ month: "October 2026", today: [], next: null, connected });

  it("each of the three pages carries its sentence only while what it asks about exists", () => {
    expect(calendar(true).example).toBe("When's my next meeting?");
    expect(calendar(false).example).toBeUndefined();
    expect(trailAsk(["Emailed Priya the security answers"]).example).toBe(
      "Which emails went out this month?",
    );
    expect(trailAsk([]).example).toBeUndefined();
    expect(documentsListAsk(documents(1)).example).toBe("What files do I have?");
    expect(documentsListAsk(documents(0)).example).toBeUndefined();
    expect(documentsListAsk(undefined).example).toBeUndefined();
  });

  it("said exactly, it starts a new chat with those words, once", async () => {
    const engine = new FakeEngine();
    const { user, say } = await openMainWindow({
      engine,
      sources: new FakeDocuments(DOCS, NOW).sources,
    });
    await searchTo(user, "Documents");
    await screen.findByRole("button", { name: "What files do I have?" });
    expect(phrasesSaid("What files do I have?")).toHaveLength(1);

    expect((await say("What files do I have?")).kind).toBe("acted");

    expect((await engine.nextRun()).prompt).toBe("What files do I have?");
    expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
    expect(within(sessionLog()).getByText("What files do I have?")).toBeInTheDocument();
  });

  it("clicked on Documents, it opens a new chat whose first message is the sentence", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({
      engine,
      sources: new FakeDocuments(DOCS, NOW).sources,
    });
    await searchTo(user, "Documents");
    await screen.findByRole("heading", { level: 1, name: "Documents" });
    const say = await screen.findByRole("group", { name: "Things to say" });
    expect(document.querySelector("[data-ask-cue]")).toBeNull();

    await user.click(within(say).getByRole("button", { name: "What files do I have?" }));

    expect((await engine.nextRun()).prompt).toBe("What files do I have?");
    expect(within(sessionLog()).getByText("What files do I have?")).toBeInTheDocument();
  });

  it("a page with nothing to ask about offers no sentence and registers none", async () => {
    const { user } = await openMainWindow({ sources: new FakeDocuments([], NOW).sources });
    await searchTo(user, "Documents");
    await screen.findByRole("heading", { level: 1, name: "Documents" });
    expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
    expect(phrasesSaid("What files do I have?")).toHaveLength(0);
  });
});
