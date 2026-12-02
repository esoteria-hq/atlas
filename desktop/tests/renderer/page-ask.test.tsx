// The page ask (old Atlas paper/page-ask.tsx and line-ask.tsx): a box scoped to what the page shows,
// at the foot of a document or in the Atlas line's place on a list, with what Atlas suggests asking
// from what the page shows, and none when it suggests nothing. Its answers land on the page;
// Continue in a chat opens a session with the question.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DocSummary, DocumentsList } from "../../src/renderer/api/documents";
import type { PageAnswer, PageRef, AnsweredAsk } from "../../src/renderer/api/page-ask";
import { calendarAsk, documentsListAsk, trailAsk } from "../../src/renderer/app/page-ask/page-asks";
import { phrasesSaid } from "../../src/renderer/store/say";
import { atlasSuggests } from "./atlas-suggests";
import { FakeEngine } from "./fake-engine";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { FakeTrail } from "./fake-trail";
import { openMainWindow, searchTo } from "./open-main-window";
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

/** What Atlas suggests on the brief and on the Documents list. */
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

/** A page's answers, as Atlas would give them: each ask recorded, each answer in turn. */
function answering(...answers: (string | Error)[]) {
  const asks: { page: PageRef; question: string; before: readonly AnsweredAsk[] }[] = [];
  const askAboutPage = async (page: PageRef, question: string, before: readonly AnsweredAsk[]) => {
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
  const written = await screen.findByRole("region", { name: "Today" });
  await page.user.click(within(written).getByRole("button", { name: /^Your Friday brief, / }));
  await screen.findByRole("article", { name: "Your Friday brief" });
  return { ...page, box: () => screen.getByRole("textbox", { name: "Ask about this brief" }) };
}

const answers = () => screen.getByRole("region", { name: "Answers on this page" });
const LIST_BOX = "Find a document, or ask about what is in them";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the page ask at the foot of a document", () => {
  it("answers about the page, and a suggestion follows up in the same thread", async () => {
    const atlas = answering("Call Priya at Acme first.", "The renewal terms, by 5 pm.");
    const suggests = atlasSuggests(SUGGESTS);
    const { user, box } = await openBrief(atlas, new FakeEngine(), suggests);
    const suggestions = await screen.findByRole("group", { name: "Things to say" });
    // Atlas suggested them from what the brief shows.
    expect(suggests.asked.map((page) => [page.kind, page.lines])).toEqual([
      ["document", ["Top priority", "Call Acme before noon."]],
    ]);
    expect(
      within(suggestions)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["“What needs me first?”", "“What is due today?”", "“Who should I reply to first?”"]);

    await user.type(box(), "Who do I call first?{Enter}");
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

    await user.click(within(suggestions).getByRole("button", { name: "“What is due today?”" }));
    expect(await within(answers()).findByText("The renewal terms, by 5 pm.")).toBeInTheDocument();
    expect(atlas.asks[1]?.before).toEqual([
      { question: "Who do I call first?", answer: "Call Priya at Acme first." },
    ]);
    expect(within(suggestions).queryByRole("button", { name: "“What is due today?”" })).toBeNull();
  });

  it("keeps the suggestions on one line: one that won't fit whole is neither shown nor said", async () => {
    // A line 300 px wide; each suggestion 120 px, 10 px apart after a 40 px "Say": two fit whole.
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
      // Clipped, but 4 px out, so a focused suggestion's ring (2 px, 2 px off) shows whole.
      expect(suggestions).toHaveClass("overflow-clip", "[overflow-clip-margin:4px]");
      expect(suggestions).not.toHaveClass("overflow-hidden");
      await waitFor(() =>
        expect(
          within(suggestions)
            .getAllByRole("button")
            .map((b) => b.textContent),
        ).toEqual(["“What needs me first?”", "“What is due today?”"]),
      );
      // The one cut by the line's end, its dot with it, keeps its room but is not seen or said.
      const cut = screen.getByText("“Who should I reply to first?”").closest("[data-say-chip]");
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

    expect(screen.getByRole("textbox", { name: "Ask about this brief" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Things to say" })).toBeNull();
  });

  it("Continue in a chat opens a new session with the question", async () => {
    const engine = new FakeEngine();
    const { user, box } = await openBrief(answering("Call Priya first."), engine);
    await user.type(box(), "Who do I call first?{Enter}");
    await within(answers()).findByText("Call Priya first.");

    await user.click(within(answers()).getByRole("button", { name: "Continue in a chat" }));

    expect((await engine.nextRun()).prompt).toBe("Who do I call first?");
    expect(within(sessionLog()).getByText("Who do I call first?")).toBeInTheDocument();
  });

  it("an answer Atlas couldn't give says so, and the question goes back in the box", async () => {
    const { user, box } = await openBrief(answering(new Error("down")));

    await user.type(box(), "Who do I call first?{Enter}");

    expect(
      await within(answers()).findByText("Atlas hit a problem answering that."),
    ).toBeInTheDocument();
    expect(box()).toHaveValue("Who do I call first?");
  });
});

describe("the page ask in a list's Atlas line", () => {
  it("opens from the line, answers under it, and Escape closes it, keeping the answers", async () => {
    const atlas = answering("Your Friday brief is new.");
    const { user } = await openMainWindow({
      sources: {
        ...new FakeDocuments(DOCS, NOW).sources,
        askAboutPage: atlas.askAboutPage,
        suggestAsks: atlasSuggests(SUGGESTS).suggestAsks,
      },
    });
    await searchTo(user, "Documents");
    const line = await screen.findByRole("button", { name: /^Atlas wrote 1 document/ });
    expect(line).toHaveAccessibleName(
      "Atlas wrote 1 document for you today. Ask about your documents",
    );
    // At rest the line's right end offers the page's top suggestion in the generic cue's place,
    // in the one hint grammar: the press, the keys, then what to ask (N1).
    expect(line.querySelector("[data-ask-cue]")).toBeNull();
    const cues = document.querySelectorAll("[data-ask-cue]");
    expect(cues).toHaveLength(1);
    await waitFor(() =>
      expect(cues[0]).toHaveTextContent(/^Hold\s*⌥\s*Space\s*and ask\s*“What is new\?”$/),
    );
    expect(cues[0]).not.toHaveClass("opacity-0");
    // R48: the example is the sentence's sibling in the line's words box, never hidden by a width.
    expect(cues[0]?.parentElement?.contains(line)).toBe(true);
    expect(cues[0]?.className).not.toMatch(/(^|\s)hidden(\s|$)/);

    await user.click(line);
    const box = screen.getByRole("textbox", { name: LIST_BOX });
    expect(box).toHaveFocus();
    expect(box).toHaveAttribute("placeholder", LIST_BOX);
    await user.click(screen.getByRole("button", { name: "“What is new?”" }));
    expect(await within(answers()).findByText("Your Friday brief is new.")).toBeInTheDocument();
    expect(atlas.asks[0]?.question).toBe("What is new in my unread documents?");

    await user.click(screen.getByRole("textbox", { name: LIST_BOX }));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("textbox", { name: LIST_BOX })).toBeNull());
    expect(screen.getByRole("button", { name: /^Atlas wrote 1 document/ })).toHaveFocus();
    expect(within(answers()).getByText("Your Friday brief is new.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Documents" })).toBeInTheDocument();
  });
});

describe("N1: the one example sentence on a list's Atlas line", () => {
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
    await screen.findByRole("button", { name: "“What files do I have?”" });
    expect(phrasesSaid("What files do I have?")).toHaveLength(1);

    expect((await say("What files do I have?")).kind).toBe("acted");

    expect((await engine.nextRun()).prompt).toBe("What files do I have?");
    expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
    expect(within(sessionLog()).getByText("What files do I have?")).toBeInTheDocument();
  });

  it("clicked on What Atlas did, it opens a new chat whose first message is the sentence", async () => {
    const engine = new FakeEngine();
    const trail = new FakeTrail(
      [
        {
          id: "e:priya",
          kind: "did",
          text: "Emailed Priya the security answers",
          detail: "Acme pilot",
          from: "inbox-sweep",
          hoursAgo: 2,
        },
      ],
      NOW,
    );
    const { user } = await openMainWindow({
      engine,
      sources: { ...new FakeDocuments(DOCS, NOW).sources, ...trail.sources },
    });
    await searchTo(user, "What Atlas did");
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
    const cue = await waitFor(() => {
      const found = document.querySelector("[data-ask-cue]");
      expect(found).not.toBeNull();
      return found as HTMLElement;
    });
    expect(cue).toHaveTextContent(
      /^Hold\s*⌥\s*Space\s*and ask\s*“Which emails went out this month\?”$/,
    );

    await user.click(
      within(cue).getByRole("button", { name: "“Which emails went out this month?”" }),
    );

    expect((await engine.nextRun()).prompt).toBe("Which emails went out this month?");
    expect(within(sessionLog()).getByText("Which emails went out this month?")).toBeInTheDocument();
  });

  it("a page with nothing to ask about offers no sentence and registers none", async () => {
    const { user } = await openMainWindow({ sources: new FakeDocuments([], NOW).sources });
    await searchTo(user, "Documents");
    await screen.findByRole("heading", { level: 1, name: "Documents" });
    expect(document.querySelector("[data-ask-cue]")).toBeNull();
    expect(phrasesSaid("What files do I have?")).toHaveLength(0);
  });
});
