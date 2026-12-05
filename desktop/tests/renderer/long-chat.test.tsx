// A long chat draws only the messages in view (`app/session/LongChat.tsx`), as Atlas's other long
// lists do: a chat of hundreds of messages draws a screenful and a few spare, follows Atlas's reply
// while the user reads at the end, leaves them where they are once they've scrolled up, keeps the
// message they read in place when earlier ones load above, and still ends on its task progress and
// asks, keeps every waiting card drawn, and says to a screen reader only what is new. Laid out as
// a 600px page of 60px lines (`fake-layout.ts`); a chat of 60 messages or fewer draws every one,
// as the other chat tests show.
import { screen, within } from "@testing-library/react";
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

/** A screenful (600 / 60) and the spare either side. */
const SCREENFUL_AND_SPARE = 40;
const SCREEN = 600;
/** A line of a message: 60 characters, 60px tall. */
const LINE = 60;
const linesOf = (words: string) => Math.max(1, Math.ceil(words.length / LINE));

/** Atlas's words, streamed in four pieces of two lines each. */
const STREAMED = Array.from(
  { length: 4 },
  (_, n) => `Acme's renewal, part ${n}: the buyer moved it to April after the pricing review. `,
);

type Said = [MessageRole, string, HistoryPart[]?];

/** `turns` questions and answers, oldest first; with `asking`, a last question not yet answered. */
function chat(turns: number, { asking = false } = {}): Said[] {
  const said = Array.from({ length: turns }, (_, n): Said[] => [
    ["rep", `Question ${n}`],
    ["atlas", `Answer ${n}`],
  ]).flat();
  return asking ? [...said, ["rep", "What changed at Acme?"]] : said;
}

/** Lays the page out: a long chat's messages where its list puts them, a chat drawn whole one
 * message under another, each as many lines tall as its words take. */
const layOut = () =>
  fakeLayout({
    screen: SCREEN,
    heightOf: (box) => linesOf(box.textContent ?? "") * LINE,
    // The log's messages sit in the FE pass's reading column (R63), its one child (merge B1, P6).
    stack: '[role="log"] > [data-log-column]',
    fitted: true,
  });

/** Opens the chat at its newest message. These tests are of a long chat drawn, not of its pages
 * (chat-first-page.test.tsx): its newest page holds `newest` turns, all of it unless a test says. */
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
  // It opens at its newest message, shown once the chat has scrolled there.
  const last = messages.at(-1)?.[1] ?? "";
  await eventually(() => {
    const shown = messageNow(last);
    expect(shown).toBeVisible();
    expect(onScreen(shown)).toBe(true);
  });
  return { ...page, engine };
}

/** The engine answers a chat's newest page with `turns` turns, whatever the window asks for. */
function newestPageOf(engine: FakeEngine, turns: number) {
  const history = engine.handlers["session.history"];
  engine.handlers["session.history"] = (params, reply) =>
    history({ ...params, turns: params.before == null ? turns : params.turns }, reply);
}

/** Scrolls the page to `top` until the message saying `words` is drawn there and the user reads
 * above the chat's end: a scroll that lands while the list still settles where it opened isn't
 * the user's to the list, which takes the page back to its end and keeps following it. */
const scrollToRead = (top: number, words: string) =>
  eventually(async () => {
    // eslint-disable-next-line tests/wait-reads-at-once -- the scroll is tried again with its check
    await scrollPageTo(top);
    const found = messageNow(words);
    if (showsEnd(page())) throw new Error("The list took the page back to its end");
    return found;
  });

/** The messages the log drew. */
const drawn = () => [...sessionLog().querySelectorAll("article")];

/** The message saying `words`, drawn now, read at once. */
function messageNow(words: string) {
  const found = within(sessionLog()).getByText(words).closest("article");
  if (!found) throw new Error(`No message says ${words}`);
  return found;
}

/** The message saying `words`, once drawn. */
const message = (words: string) => eventually(() => messageNow(words));

/** Where a message starts on the screen (px from its top). */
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
    // Atlas starts its reply while the user reads above; they come back down to its end.
    await scrollToRead(page().scrollTop - 20 * LINE, "Question 92");
    const run = engine.continueElsewhere("acme");
    await engineDoes(() => run.delta(STREAMED[0] ?? ""));
    await scrollPageTo(page().scrollHeight - SCREEN);

    for (const words of STREAMED.slice(1)) await engineDoes(() => run.delta(words));

    // The reply is taller than half the screen now, and its newest words end on screen.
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
    // 130 turns: the chat opens on its newest 100, the first 30 waiting above.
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
    // 60 messages, drawn whole, one under another; the user reads Question 10, 30px down.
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
    // The chat opens on its newest 20 turns, 40 messages drawn whole, 30 waiting above.
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await message("Answer 34");
    // Under the earlier messages' key, the user reads Question 15, 30px down.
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

    // Ninety turns up, the card is drawn, so the voice and the light reach it as in a short chat.
    expect(
      await within(sessionLog()).findByRole("region", { name: card.summary }),
    ).toBeInTheDocument();
    expect(within(sessionLog()).queryByText("Answer 11")).not.toBeInTheDocument();
    expect($actable.get()).toContain(card.id);
  });

  it("says only what is new to a screen reader, not messages drawn again as it scrolls", async () => {
    const { engine } = await openLongChat(chat(100));

    // The log isn't live: what it draws again as the user scrolls is no news.
    expect(sessionLog()).toHaveAttribute("aria-live", "off");
    await scrollToRead(0, "Question 0");

    await engineDoes(() => engine.atlasSaid("acme", "Acme signed the renewal."));

    // Atlas's new words are said, once, by the chat's polite live region.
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
});
