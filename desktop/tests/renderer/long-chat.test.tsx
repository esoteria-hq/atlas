// A long chat draws only the messages in view (`app/session/LongChat.tsx`).
import { act, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  ApprovalCard,
  HistoryPart,
  MessageRole,
  TaskView,
} from "../../src/contract/generated";
import { showsEnd } from "../../src/renderer/app/session/LongChat";
import { $actable } from "../../src/renderer/store/voice";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { fakeLayout, scrollPageTo } from "./fake-layout";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, sessionLog } from "./open-session";

const SCREENFUL_AND_SPARE = 40;
const SCREEN = 600;
const LINE = 60;
const linesOf = (words: string) => Math.max(1, Math.ceil(words.length / LINE));

const STREAMED = Array.from(
  { length: 4 },
  (_, n) => `Acme's renewal, part ${n}: the buyer moved it to April after the pricing review. `,
);

type Said = [MessageRole, string, HistoryPart[]?];

function chat(turns: number, { asking = false } = {}): Said[] {
  const said = Array.from({ length: turns }, (_, n): Said[] => [
    ["rep", `Question ${n}`],
    ["atlas", `Answer ${n}`],
  ]).flat();
  return asking ? [...said, ["rep", "What changed at Acme?"]] : said;
}

const layOut = () =>
  fakeLayout({
    screen: SCREEN,
    heightOf: (box) => linesOf(box.textContent ?? "") * LINE,
    stack: '[role="log"] > [data-log-column]',
    fitted: true,
  });

async function openLongChat(
  messages: Said[],
  prepare: (engine: FakeEngine) => void = () => {},
  { newest = 500 } = {},
) {
  layOut();
  const engine = new FakeEngine();
  engine.seed("acme", messages, "Acme");
  prepare(engine);
  newestPageOf(engine, newest);
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  const last = messages.at(-1)?.[1] ?? "";
  await eventually(() => {
    const shown = messageNow(last);
    expect(shown).toBeVisible();
    expect(onScreen(shown)).toBe(true);
  });
  // Legend List takes a scroll made in the frame it first shows as its own placement and follows
  // the end again; a person can't scroll that soon, so the test waits that frame out too.
  await frame();
  return { ...page, engine };
}

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

function newestPageOf(engine: FakeEngine, turns: number) {
  const history = engine.handlers["session.history"];
  engine.handlers["session.history"] = (params, reply) =>
    history({ ...params, turns: params.before == null ? turns : params.turns }, reply);
}

async function scrollToRead(top: number, words: string) {
  await scrollPageTo(top);
  const found = await message(words);
  expect(showsEnd(page())).toBe(false);
  return found;
}

const drawn = () => [...sessionLog().querySelectorAll("article")];

/** The message saying `words`, drawn now, read at once. */
function messageNow(words: string) {
  const found = within(sessionLog()).getByText(words).closest("article");
  if (!found) throw new Error(`No message says ${words}`);
  return found;
}

/** The message saying `words`, once drawn. */
const message = (words: string) => eventually(() => messageNow(words));

const topOf = (element: Element) => element.getBoundingClientRect().top;

const onScreen = (element: Element) => topOf(element) >= 0 && topOf(element) < SCREEN;

const page = () => {
  const main = document.querySelector("main");
  if (!main) throw new Error("No page");
  return main;
};

describe("a long chat", () => {
  it("opens at its newest messages and draws a screenful and spare", async () => {
    await openLongChat(chat(100));

    expect(onScreen(await message("Answer 99"))).toBe(true);
    expect(drawn().length).toBeGreaterThan(5);
    expect(drawn().length).toBeLessThan(SCREENFUL_AND_SPARE);
    expect(within(sessionLog()).queryByText("Question 0")).not.toBeInTheDocument();

    expect(await scrollToRead(0, "Question 0")).toBeInTheDocument();
    expect(within(sessionLog()).queryByText("Answer 98")).not.toBeInTheDocument();
    expect(drawn().length).toBeLessThan(SCREENFUL_AND_SPARE);
  });

  it("reads as one log of every message, each saying where it stands in the whole", async () => {
    await openLongChat(chat(100));

    const newest = await message("Answer 99");
    expect(newest).toHaveAttribute("aria-posinset", "200");
    expect(newest).toHaveAttribute("aria-setsize", "200");
    expect(newest.closest('[role="log"]')).toBe(sessionLog());
    const first = await scrollToRead(0, "Question 0");
    expect(first).toHaveAttribute("aria-posinset", "1");
    expect(first).toHaveAttribute("aria-setsize", "200");
    expect(first.closest('[role="log"]')).toBe(sessionLog());
    expect(screen.getAllByRole("log", { name: "Messages" })).toHaveLength(1);
  });

  it("follows Atlas's reply as it streams while the user reads at the end", async () => {
    const { engine } = await openLongChat(chat(100, { asking: true }));
    await scrollToRead(page().scrollTop - 20 * LINE, "Question 92");
    const run = engine.continueElsewhere("acme");
    await engineDoes(() => run.delta(STREAMED[0] ?? ""));
    await scrollPageTo(page().scrollHeight - SCREEN);

    for (const words of STREAMED.slice(1)) await engineDoes(() => run.delta(words));

    const reply = await message(STREAMED.join("").trim());
    const { bottom, height } = reply.getBoundingClientRect();
    expect(height).toBeGreaterThan(SCREEN / 2);
    expect(bottom).toBeGreaterThan(SCREEN / 2);
    expect(bottom).toBeLessThanOrEqual(SCREEN);
  });

  it("brings a new question of the user's into view, wherever they had scrolled", async () => {
    const { user, engine } = await openLongChat(chat(100));
    await scrollToRead(0, "Question 0");

    await user.type(messageBox(), "Did the renewal move?{Enter}");
    await engine.nextRun();

    await eventually(() => expect(onScreen(messageNow("Did the renewal move?"))).toBe(true));
  });

  it("leaves the user where they are when they've scrolled up to read", async () => {
    const { engine } = await openLongChat(chat(100, { asking: true }));
    const reading = await scrollToRead(page().scrollTop - 20 * LINE, "Question 92");
    const readingAt = topOf(reading);
    const scrolled = page().scrollTop;

    const run = engine.continueElsewhere("acme");
    for (const words of STREAMED) await engineDoes(() => run.delta(words));
    await engineDoes(() => run.complete());

    expect(page().scrollTop).toBe(scrolled);
    expect(topOf(await message("Question 92"))).toBe(readingAt);
  });

  it("keeps the message the user reads in place when earlier ones load above it", async () => {
    const { user } = await openLongChat(chat(130), undefined, { newest: 100 });
    const reading = await scrollToRead(0, "Question 30");
    const readingAt = topOf(reading);

    await user.click(within(sessionLog()).getByRole("button", { name: "Show earlier messages" }));

    await eventually(() =>
      expect(within(sessionLog()).queryByRole("button", { name: "Show earlier messages" })).toBe(
        null,
      ),
    );
    await eventually(() => expect(topOf(messageNow("Question 30"))).toBe(readingAt));
    expect(await message("Question 30")).toHaveAttribute("aria-posinset", "61");
    expect(await message("Question 30")).toHaveAttribute("aria-setsize", "260");
  });

  it("keeps the message the user reads in place when the chat grows long under it", async () => {
    layOut();
    const engine = new FakeEngine();
    engine.seed("acme", chat(30), "Acme");
    newestPageOf(engine, 30);
    await openMainWindow({ engine });
    await openFromRail("Acme");
    await message("Answer 29");
    await scrollPageTo(21 * LINE - 30);
    expect(topOf(await message("Question 10"))).toBe(30);
    expect(sessionLog()).not.toHaveAttribute("aria-live");

    await engineDoes(() => engine.atlasSaid("acme", "Acme signed the renewal."));

    await eventually(() => expect(messageNow("Question 10")).toHaveAttribute("aria-setsize", "61"));
    await eventually(() => expect(topOf(messageNow("Question 10"))).toBe(30));
  });

  it("keeps the message the user reads in place when earlier ones make a short chat long", async () => {
    layOut();
    const engine = new FakeEngine();
    engine.seed("acme", chat(35), "Acme");
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await message("Answer 34");
    await scrollPageTo(30);
    expect(topOf(await message("Question 15"))).toBe(30);

    await user.click(within(sessionLog()).getByRole("button", { name: "Show earlier messages" }));

    await eventually(() => expect(messageNow("Question 15")).toHaveAttribute("aria-setsize", "70"));
    await eventually(() => expect(topOf(messageNow("Question 15"))).toBe(30));
    expect(await message("Question 15")).toHaveAttribute("aria-posinset", "31");
  });

  it("keeps drawn every message with a card still waiting, however far up it is", async () => {
    const card: ApprovalCard = {
      ...structuredClone(PRICING_DRAFT),
      id: "card-renewal",
      session_id: "acme",
      summary: "Email to dana@acme.com: Renewal terms",
    };
    const said = chat(100).map(([role, words]): Said =>
      words === "Answer 10"
        ? [
            role,
            words,
            [
              { kind: "approval", card },
              { kind: "text", text: words },
            ],
          ]
        : [role, words],
    );
    await openLongChat(said, (engine) => engine.cards.set(card.id, structuredClone(card)));

    expect(
      await within(sessionLog()).findByRole("region", { name: card.summary }),
    ).toBeInTheDocument();
    expect(within(sessionLog()).queryByText("Answer 11")).not.toBeInTheDocument();
    expect($actable.get()).toContain(card.id);
  });

  it("says only what is new to a screen reader, not messages drawn again as it scrolls", async () => {
    const { engine } = await openLongChat(chat(100));

    expect(sessionLog()).toHaveAttribute("aria-live", "off");
    await scrollToRead(0, "Question 0");

    await engineDoes(() => engine.atlasSaid("acme", "Acme signed the renewal."));

    await eventually(() =>
      expect(
        [...document.querySelectorAll('[aria-live="polite"]')].filter((region) =>
          region.textContent?.includes("Acme signed the renewal."),
        ),
      ).toHaveLength(1),
    );
  });

  it("ends on the task's progress and asks, after the last message", async () => {
    const job: TaskView = {
      steps: [],
      id: "job",
      session_id: "acme",
      instruction: "What changed at Acme?",
      parent_id: null,
      status: "waiting",
      wait_reason: "check-in",
      checkpoint: "Continue the research?",
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      created_at: 1,
      updated_at: 2,
    };
    await openLongChat(chat(100, { asking: true }), (engine) => engine.tasks.set("job", job));

    const keepGoing = await within(sessionLog()).findByRole("button", { name: "Keep going" });
    const last = await message("What changed at Acme?");
    expect(last.compareDocumentPosition(keepGoing) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(last.contains(keepGoing)).toBe(false);
  });

  it("keeps a message the user is editing as they left it, however far the chat scrolls", async () => {
    const { user } = await openLongChat(chat(100));
    const asked = await message("Question 99");
    await user.click(within(asked).getByRole("button", { name: "Edit message" }));
    const editor = () => within(sessionLog()).getByRole("textbox", { name: "Your message" });
    await user.type(editor(), " And Globex?");
    const end = page().scrollTop;

    await scrollToRead(0, "Question 0");
    await scrollPageTo(end);

    expect(await within(sessionLog()).findByRole("textbox", { name: "Your message" })).toHaveValue(
      "Question 99 And Globex?",
    );
  });

  it("keeps a message the user pressed in as they left it, however far the chat scrolls", async () => {
    const card: ApprovalCard = {
      ...structuredClone(PRICING_DRAFT),
      id: "card-sent",
      session_id: "acme",
      status: "sent",
      lifecycle: { status: "sent" },
      summary: "Email to dana@acme.com: Renewal terms",
    };
    const said = chat(100).map(([role, words]): Said =>
      words === "Answer 98"
        ? [
            role,
            words,
            [
              { kind: "approval", card },
              { kind: "text", text: words },
            ],
          ]
        : [role, words],
    );
    const { user } = await openLongChat(said, (engine) => engine.cards.set(card.id, card));
    const answered = await message("Answer 98");
    await user.click(within(answered).getByRole("button", { name: "Show the card" }));
    const end = page().scrollTop;

    await scrollToRead(0, "Question 0");
    await scrollPageTo(end);

    expect(
      within(await message("Answer 98")).getByRole("button", { name: "Hide the card" }),
    ).toHaveAttribute("aria-expanded", "true");
  });
});
