// The window's lit card and the spoken yes, once the engine holds the first-three count (V7, L5;
// FIX-SPEC-QUEUE Q4, Q-R3 to Q-R6, Q-R12). Built from fixtures: a card carries `spoken_confirm`
// only when V7 ships. "absent" keeps today's rules; an ask asks first ("Send it to Sam?") and
// waits for a second yes; "passed" acts at once, on a card lit by arrival too. A click is never
// asked about.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { EngineError } from "../../src/shared/engine-client";
import { CONFIRM_MS, spokenRuleOf } from "../../src/shared/spoken-rule";
import { cardDecisions, SpokenHeld, spokenDecide } from "../../src/renderer/store/chat-cards";
import { AskingClock } from "../../src/renderer/app/approvals/card-asking";
import { brought } from "../../src/renderer/lib/scroll-into-view";
import {
  $arrived,
  $asking,
  $heard,
  $inView,
  $needsClick,
  $target,
  actableCard,
  aim,
  arrive,
  litBy,
  show,
} from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";
import { ASKS, decides, EMAIL, NEEDS_A_CLICK, NOW, OLDER, QUESTION, ruled } from "./spoken-cards";

/** A Slack post waiting on Needs you, through the user's Slack connection. */
const POST: ApprovalCard = {
  ...EMAIL,
  id: "card-post",
  kind: "slack.send",
  place: "approvals",
  summary: "Slack to #deals: Acme pilot update",
  yes_word: "Post",
  email: null,
  slack: {
    workspace: "Esoteria",
    workspace_address: "esoteria.slack.com",
    destination: {
      channel_id: "C0DEALS",
      label: "#deals",
      kind: "channel",
      shared: false,
      members: 6,
    },
    thread: null,
    text: "Acme pilot update.",
    markup: "Acme pilot update.",
    warnings: [],
  },
};

afterEach(() => {
  vi.useRealTimers();
  $target.set(null);
  $inView.set(null);
  $heard.set({});
  $asking.set(null);
  $needsClick.set(null);
});

async function arriveWith(cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  const card = await screen.findByRole("region", { name: cards[0]?.summary ?? "" });
  await waitFor(() => expect($arrived.get()).toBe(cards[0]?.id));
  return { ...page, engine, card };
}

const sayLine = (card: HTMLElement) => card.querySelector("[data-card-say]")?.textContent ?? "";
const mainKey = (card: HTMLElement) => card.querySelector<HTMLElement>("[data-main-key]");

/** The question, its one invitation, its clock and every key still there. */
function expectAsking(card: HTMLElement) {
  expect(within(card).getByRole("status")).toHaveTextContent(QUESTION);
  expect(sayLine(card)).toMatch(/say“yes”$/);
  expect(sayLine(card)).not.toMatch(/Send|Not now|Make it shorter/);
  expect(card.querySelector("[data-asking-clock]")).not.toBeNull();
  for (const name of [/^Send$/, /^Not now$/, /^Discard$/])
    expect(within(card).getByRole("button", { name })).toBeEnabled();
  expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);
}
function expectWaitingAsBefore(card: HTMLElement) {
  expect($asking.get()).toBeNull();
  expect(document.querySelector("[data-card-question]")).toBeNull();
  expect(document.querySelector("[data-asking-clock]")).toBeNull();
  // Where the card is still drawn (words into the window may open a chat over it), it waits as
  // it did, its Send its main key.
  if (card.isConnected) expect(mainKey(card)).toHaveTextContent("Send");
}

describe("the engine's word on a spoken yes (Q-R12)", () => {
  it("reads absent, passed or an ask, failing closed", () => {
    expect(spokenRuleOf(EMAIL)).toBe("absent");
    expect(spokenRuleOf(ruled(EMAIL, null))).toBe("passed");
    expect(spokenRuleOf(ruled(EMAIL, ASKS))).toEqual({ question: QUESTION, waitMs: 30_000 });
    expect(spokenRuleOf(ruled(EMAIL, { wait_ms: 30_000 }))).toBe("absent");
    expect(spokenRuleOf(ruled(EMAIL, "ask"))).toBe("absent");
    expect(spokenRuleOf(ruled(EMAIL, { question: QUESTION, wait_ms: 0 }))).toEqual({
      question: QUESTION,
      waitMs: CONFIRM_MS,
    });
    expect(spokenRuleOf(ruled(EMAIL, { question: QUESTION, wait_ms: -5 }))).toEqual({
      question: QUESTION,
      waitMs: CONFIRM_MS,
    });
  });
});

describe("how the lit card was lit (Q-R3)", () => {
  it("is arrival until the user moves the light to it, and neither for a card lit as the newest", () => {
    act(() => arrive(EMAIL.id, true));
    expect(litBy(EMAIL.id)).toBe("arrival");
    act(() => show(EMAIL.id));
    expect(litBy(EMAIL.id)).toBe("opened");
    act(() => $target.set(null));
    expect(litBy("card-newest-in-a-chat")).toBeNull();
    act(() => aim("card-newest-in-a-chat"));
    expect(litBy("card-newest-in-a-chat")).toBe("opened");
  });

  it("“next” lights a card the user opened", async () => {
    const { say } = await arriveWith([EMAIL, OLDER]);
    expect((await say("next")).kind).toBe("acted");
    const lit = $target.get();
    expect(lit).not.toBeNull();
    expect(litBy(lit ?? "")).toBe("opened");
  });
});

describe("a card lit by arrival", () => {
  it("with no rule: “send it” needs a click, and no yes word is printed (today's rule)", async () => {
    const { engine, say, card } = await arriveWith([EMAIL, OLDER]);
    expect(sayLine(card)).not.toMatch(/Send/);
    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    expect(decides(engine)).toEqual([]);
  });

  it("with the count passed: “send it” decides once, spoken, lit by arrival", async () => {
    const { engine, say, card } = await arriveWith([ruled(EMAIL, null), OLDER]);
    expect(sayLine(card)).toContain("“Send”");
    expect((await say("send it")).kind).toBe("acted");
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({
      approval_id: EMAIL.id,
      decision: "approve",
      by: "spoken",
      lit: "arrival",
    });
  });

  it("with an ask: “send it” decides nothing, and the card asks", async () => {
    const { engine, say, card } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    expect(await say("send it")).toEqual({ kind: "asked" });
    await within(card).findByRole("status");
    expectAsking(card);
    expect(decides(engine)).toEqual([]);
  });

  it.each(["yes", "send"])("then “%s”: one decide, spoken, lit by arrival", async (second) => {
    const { engine, say, card } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    await say("send it");
    await within(card).findByRole("status");
    expect(engine.reader.sent.at(-1)).not.toHaveProperty("confirm_waits");
    expect((await say(second)).kind).toBe("acted");
    expect(engine.reader.sent.at(-1)).toMatchObject({ confirm_waits: true });
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({
      decision: "approve",
      by: "spoken",
      lit: "arrival",
    });
  });
});

describe("every way out of the question (Q-R6)", () => {
  async function asked() {
    const page = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    await page.say("send it");
    await within(page.card).findByRole("status");
    return page;
  }

  it.each([
    ["no", { verb: "cancel" }],
    ["not now", null],
    ["make it shorter", { verb: "revise", words: "make it shorter" }],
    ["it's worth 30k", { verb: "value", amount: 30_000, currency: "USD" }],
    ["what's on my calendar", null],
  ])("“%s”: the question goes and nothing is decided", async (words, reading) => {
    const { engine, say, card } = await asked();
    if (reading) engine.reader.reads(words, reading as never);
    await say(words);
    await waitFor(() => expectWaitingAsBefore(card));
    expect(decides(engine)).toEqual([]);
    expect(engine.decisions).toEqual([]);
  });

  it("“next”: the question goes with the light", async () => {
    const { engine, say, card } = await asked();
    expect((await say("next")).kind).toBe("acted");
    await waitFor(() => expect($asking.get()).toBeNull());
    expect(document.querySelector("[data-card-question]")).toBeNull();
    void card;
    expect(decides(engine)).toEqual([]);
  });

  it("Escape closes it as one layer", async () => {
    const { engine, user, card } = await asked();
    await user.keyboard("{Escape}");
    await waitFor(() => expectWaitingAsBefore(card));
    expect(decides(engine)).toEqual([]);
  });

  it("the clock ends it, with nothing decided", async () => {
    const page = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await page.say("send it");
    await within(page.card).findByRole("status");
    act(() => vi.advanceTimersByTime(29_000));
    expect($asking.get()).not.toBeNull();
    act(() => vi.advanceTimersByTime(1_000));
    await waitFor(() => expectWaitingAsBefore(page.card));
    expect(decides(page.engine)).toEqual([]);
  });

  it("a new revision of the card ends it", async () => {
    const { engine, card } = await asked();
    act(() => engine.waiting({ ...ruled(EMAIL, ASKS), content_revision: 2, state_revision: 5 }));
    await waitFor(() => expectWaitingAsBefore(card));
    expect(decides(engine)).toEqual([]);
  });

  it("a click on the main key: the yes, pressed, at once, with no lit and no confirm", async () => {
    const { engine, user, card } = await asked();
    await user.click(within(card).getByRole("button", { name: /^Send$/ }));
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({ by: "pressed" });
    expect(decides(engine)[0]?.params).not.toHaveProperty("lit");
    expect(decides(engine)[0]?.params).not.toHaveProperty("confirm_id");
    expect($asking.get()).toBeNull();
  });

  it("a click on Not now: set aside, and the question goes", async () => {
    const { engine, user, card } = await asked();
    await user.click(within(card).getByRole("button", { name: "Not now" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: EMAIL.id, decision: "not_now" }]),
    );
    expect($asking.get()).toBeNull();
  });
});

describe("a card the user opened, with an ask", () => {
  it("asks too, and its second yes says it was opened", async () => {
    const { engine, say, card } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    act(() => show(EMAIL.id));
    await say("send it");
    await within(card).findByRole("status");
    expectAsking(card);
    await say("yes");
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({ by: "spoken", lit: "opened" });
  });
});

describe("cards the rule never reaches", () => {
  it("a click-only card with an ask: refused, no question", async () => {
    const { engine, say } = await arriveWith([ruled({ ...EMAIL, click_only: true }, ASKS), OLDER]);
    act(() => show(EMAIL.id));
    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    expect($asking.get()).toBeNull();
    expect(decides(engine)).toEqual([]);
  });
});

describe("an engine without the rule", () => {
  it("is sent no lit and no confirm_waits", async () => {
    const { engine, say } = await arriveWith([EMAIL, OLDER]);
    act(() => show(EMAIL.id));
    await say("send it");
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).not.toHaveProperty("lit");
    for (const sent of engine.reader.sent) expect(sent).not.toHaveProperty("confirm_waits");
  });
});

describe("the light and the question", () => {
  it("a question on one card, the light moved to another, “yes”: nothing decided on either", async () => {
    const { engine, say, card } = await arriveWith([ruled(EMAIL, ASKS), ruled(OLDER, ASKS)]);
    await say("send it");
    await within(card).findByRole("status");
    act(() => show(OLDER.id));
    expect($asking.get()).toBeNull();
    await say("yes");
    expect(decides(engine)).toEqual([]);
    // The other card's own first yes asks about it.
    expect($asking.get()?.target).toBe(OLDER.id);
  });
});

describe("the token, in fixture form", () => {
  const refusal = (code: number, data?: unknown) => {
    return new EngineError(code, "refused", data);
  };
  const TOKEN = { confirm_id: "c-1", question: QUESTION, expires_at: Date.now() / 1000 + 30 };

  it("a second yes answered 4015 goes once more with its confirm id, never a third time", async () => {
    const sent: Record<string, string>[] = [];
    const send = vi.fn(async (extra: Record<string, string>) => {
      sent.push(extra);
      throw refusal(4015, TOKEN);
    });
    await expect(
      spokenDecide(send, { lit: "arrival", confirming: true }, EMAIL.id, 1),
    ).rejects.toBeInstanceOf(SpokenHeld);
    expect(sent).toEqual([{ lit: "arrival" }, { lit: "arrival", confirm_id: "c-1" }]);
    // REVIEW-1-2 fix C: the re-send answered 4015 again needs a click, never a problem line.
    expect($needsClick.get()).toBe(EMAIL.id);
  });

  // REVIEW-1-2 fix C: any 4015 that opens no question with words, and is not the one re-send,
  // says the card needs a click.
  it.each([
    ["a 4015 with no data, to a first yes", undefined, {}],
    ["a 4015 whose confirm has no question", { confirm_id: "c-2", question: " " }, {}],
    ["a 4015 with no data, to a second yes", undefined, { confirming: true }],
    [
      "a 4015 to a second yes that carried a confirm id",
      TOKEN,
      { confirming: true, confirmId: "c-0" },
    ],
  ])("%s: needs a click, no question, at most two sends", async (_, data, more) => {
    const send = vi.fn(async () => {
      throw refusal(4015, data);
    });
    await expect(
      spokenDecide(send, { lit: "arrival", ...more }, EMAIL.id, 1),
    ).rejects.toBeInstanceOf(SpokenHeld);
    expect($needsClick.get()).toBe(EMAIL.id);
    expect($asking.get()).toBeNull();
    expect(send.mock.calls.length).toBeLessThanOrEqual(2);
  });

  it("the card a 4015 holds back keeps no problem line", async () => {
    const changes: Record<string, unknown>[] = [];
    const engine = {
      request: vi.fn(async () => {
        throw refusal(4015);
      }),
    } as unknown as Parameters<typeof cardDecisions>[0];
    const decide = cardDecisions(engine, { updateCard: (_id, change) => changes.push(change) });
    const card = await decide(
      EMAIL.id,
      "approve",
      "spoken",
      undefined,
      1,
      undefined,
      undefined,
      false,
      {
        lit: "arrival",
      },
    );
    expect(card).toBeNull();
    expect(changes.at(-1)).toMatchObject({ deciding: false, problem: null });
    expect(engine.request).toHaveBeenCalledTimes(1);
  });

  it("a 4015 with no question showing opens it from the refusal", async () => {
    const send = async () => {
      throw refusal(4015, TOKEN);
    };
    await expect(spokenDecide(send, { lit: "opened" }, EMAIL.id, 2)).rejects.toThrow();
    expect($asking.get()).toMatchObject({
      target: EMAIL.id,
      question: QUESTION,
      revision: 2,
      lit: "opened",
      confirmId: "c-1",
    });
  });

  it("a spoken 4011 says the card needs a click, with no problem line", async () => {
    const send = async () => {
      throw refusal(4011);
    };
    await expect(spokenDecide(send, { lit: "arrival" }, EMAIL.id, 1)).rejects.toThrow();
    expect($needsClick.get()).toBe(EMAIL.id);
  });

  it("a pressed decide is sent as it is", async () => {
    const send = vi.fn(async (extra: Record<string, string>) => ({ ...EMAIL, extra }) as never);
    await spokenDecide(send, undefined, EMAIL.id, 1);
    expect(send).toHaveBeenCalledWith({});
  });
});

describe("unsent edits and a confirmed yes", () => {
  it("say “Finish your edits first, then press its key.” and decide nothing", async () => {
    const { engine, say, card, user } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    act(() => show(EMAIL.id));
    await user.click(within(card).getByText(/Thursday at 2 works/));
    const body = within(card).getAllByRole("textbox").at(-1) as HTMLElement;
    fireEvent.change(body, { target: { value: "Hi Sam, Friday works." } });
    await say("send it");
    await within(card).findByText(QUESTION);
    await say("yes");
    await within(card).findByText("Finish your edits first, then press its key.");
    expect(decides(engine)).toEqual([]);
  });
});

describe("more of the rule's edges", () => {
  it("a spoken dismiss on a card lit by arrival acts at once once the engine holds the count", async () => {
    const { engine, say } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    expect((await say("dismiss it")).kind).toBe("acted");
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({
      decision: "dismiss",
      by: "spoken",
      lit: "arrival",
    });
    expect($asking.get()).toBeNull();
  });

  it("a card waiting on a lost connection, with an ask: Reconnect first, no question", async () => {
    const engine = new FakeEngine();
    const slack = engine.connectSlack("rowan@example.com", "Rowan", {
      name: "Esoteria",
      address: "esoteria.slack.com",
    });
    engine.lose(slack.id, "Slack no longer accepts Atlas's sign-in.");
    const post = ruled(POST, ASKS);
    engine.cards.set(post.id, post);
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    await screen.findByRole("region", { name: post.summary });
    act(() => show(post.id));
    expect(await page.say("post")).toMatchObject({
      kind: "refused",
      notice: "Reconnect Slack first.",
    });
    expect($asking.get()).toBeNull();
    expect(decides(engine)).toEqual([]);
  });

  it("Atlas out of reach for 2 s ends it; nothing is queued or replayed", async () => {
    const page = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    await page.say("send it");
    await within(page.card).findByRole("status");
    vi.useFakeTimers();
    page.engine.refusing = true;
    await act(async () => page.engine.drop());
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect($asking.get()).not.toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(2_000));
    expect($asking.get()).toBeNull();
    page.engine.refusing = false;
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    expect(decides(page.engine)).toEqual([]);
  });

  it("with the question open the card shows no vermilion and no alert colour", async () => {
    const { say, card } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    await say("send it");
    await within(card).findByRole("status");
    const marked = [...card.querySelectorAll<HTMLElement>("*")].filter((node) =>
      /vermilion|record|oxblood|warn|danger/.test(node.getAttribute("class") ?? ""),
    );
    expect(
      marked.filter((node) => node.closest("[data-asking-clock], [data-card-question]")),
    ).toEqual([]);
    expect(card.querySelector("[data-asking-clock] > div")?.className).toContain("bg-ink/[0.32]");
    expect(card.closest("section")?.getAttribute("aria-describedby")).toBeTruthy();
  });
});

// FIX-SPEC-QUEUE Q4 (Q-R5): with a card's question open, the page still has one light, one black
// key and one say line, on Needs you and in a chat.
describe("one lit thing with a question open (Q4)", () => {
  const asks = (card: ApprovalCard): ApprovalCard =>
    ruled({ ...card, session_id: "friday-chat" }, ASKS);
  afterEach(() => $asking.set(null));
  const oneOfEach = () => {
    expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
    expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);
    expect(document.querySelectorAll("[data-card-say]")).toHaveLength(1);
    expect(document.querySelector("[data-card-say]")?.textContent).toMatch(/say“yes”$/);
  };

  it("on Needs you", async () => {
    const engine = new FakeEngine();
    for (const card of [asks(EMAIL), OLDER]) engine.cards.set(card.id, structuredClone(card));
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: EMAIL.summary });
    await waitFor(() => expect($arrived.get()).toBe(EMAIL.id));
    await page.say("send it");
    await within(card).findByText("Send it to Sam?");
    oneOfEach();
  });

  it("in a chat, on its newest waiting card", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "friday-chat",
      [
        ["rep", "Answer Sam and Ana"],
        [
          "atlas",
          "Both wait for your yes.",
          [
            { kind: "approval", card: { ...OLDER, session_id: "friday-chat" } },
            { kind: "approval", card: asks(EMAIL) },
            { kind: "text", text: "Both wait for your yes." },
          ],
        ],
      ],
      "Friday recap",
    );
    for (const card of [asks(EMAIL), { ...OLDER, session_id: "friday-chat" }])
      engine.cards.set(card.id, structuredClone(card));
    const page = await openMainWindow({ engine });
    await page.user.click(await screen.findByRole("button", { name: "Friday recap" }));
    await screen.findByRole("region", { name: OLDER.summary });
    const card = (await screen.findAllByRole("region", { name: EMAIL.summary })).at(-1);
    if (!card) throw new Error("The chat's newest card is not drawn.");
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(card)).toBe(true));
    // Lit only as the newest, it needs a click before a spoken yes acts on it (Lit card).
    await page.user.click(card);
    await page.say("send it");
    await within(card).findByText("Send it to Sam?");
    oneOfEach();
  });
});

// REVIEW-1-2 fix A: the second yes passes the refusals a first yes passes.
describe("the second yes, when the card changed under its question", () => {
  async function postAsked() {
    const engine = new FakeEngine();
    const slack = engine.connectSlack("rowan@example.com", "Rowan", {
      name: "Esoteria",
      address: "esoteria.slack.com",
    });
    engine.cards.set(POST.id, ruled(POST, ASKS));
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: POST.summary });
    act(() => show(POST.id));
    await page.say("post");
    await within(card).findByText(QUESTION);
    return { ...page, engine, card, slack };
  }

  it("its connection lost meanwhile: Reconnect Slack first, nothing decided", async () => {
    const { engine, say, card, slack } = await postAsked();
    engine.lose(slack.id, "Slack no longer accepts Atlas's sign-in.");
    // The engine says so, as connections.changed, to every window open.
    act(() => {
      for (const socket of engine.sockets)
        socket.deliver({
          jsonrpc: "2.0",
          method: "event",
          params: { type: "connections.changed", payload: {} },
        });
    });
    await waitFor(() => expect(mainKey(card)).toHaveTextContent("Reconnect Slack"));
    expect(await say("yes")).toMatchObject({ kind: "refused", notice: "Reconnect Slack first." });
    expect(decides(engine)).toEqual([]);
  });

  it("made click-only meanwhile, at the same revision: needs a click, nothing decided", async () => {
    const { engine, say } = await postAsked();
    act(() => engine.waiting({ ...ruled(POST, ASKS), click_only: true, state_revision: 5 }));
    await waitFor(() => expect(actableCard(POST.id)?.clickOnly).toBe(true));
    expect(await say("yes")).toMatchObject(NEEDS_A_CLICK);
    expect(decides(engine)).toEqual([]);
  });
});

// REVIEW-1-2 fix B: the question is the lit card's; when the light goes to a newer card with no
// target moved (R189's arrival in a chat), the question goes with it.
describe("a chat card's question, and a newer card arriving", () => {
  it("goes from the card the light left: no question, no yes phrase, no clock; yes decides nothing", async () => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Answer Sam{Enter}");
    const first = await engine.nextRun();
    const chatCard = (card: ApprovalCard, sessionId: string, minutesAgo: number) =>
      ruled(
        { ...card, place: "chat", session_id: sessionId, proposed_at: NOW - minutesAgo * 60 },
        ASKS,
      );
    await engineDoes(() => {
      first.proposeCard("call-sam", chatCard(EMAIL, first.sessionId, 10));
      first.complete("It waits for your Send.");
    });
    const asked = await screen.findByRole("region", { name: EMAIL.summary });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(asked)).toBe(true));
    await page.user.click(asked);
    await page.say("send it");
    await within(asked).findByText(QUESTION);

    await page.user.type(messageBox(), "And Ana{Enter}");
    const second = await engine.nextRun();
    await engineDoes(() => {
      second.proposeCard("call-ana", chatCard(OLDER, second.sessionId, 0));
      second.complete("This one too.");
    });
    const newer = await screen.findByRole("region", { name: OLDER.summary });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(newer)).toBe(true));
    expect(document.querySelector("[data-card-question]")).toBeNull();
    expect(document.querySelector("[data-asking-clock]")).toBeNull();
    expect(asked.querySelector("[data-card-say]")).toBeNull();

    await page.say("yes");
    expect(decides(engine)).toEqual([]);
  });
});

// REVIEW-1-2 fix D: a card drawn again mid-wait starts its hairline where the wait stands, not
// full, so the line ends with the store's clock.
describe("the question's clock, drawn mid-wait", () => {
  it("starts at the third left and runs over the 10 s left", async () => {
    const now = Date.now();
    const asking = {
      target: EMAIL.id,
      question: QUESTION,
      waitMs: 30_000,
      endsAt: now + 10_000,
      revision: 1,
      lit: "arrival" as const,
    };
    const { container } = render(<AskingClock asking={asking} />);
    const line = container.querySelector<HTMLElement>("[data-asking-clock] > div");
    const first = parseFloat(line?.style.width ?? "");
    expect(first).toBeGreaterThan(33);
    expect(first).toBeLessThan(34);
    await waitFor(() => expect(line?.style.width).toBe("0%"));
    const ms = parseFloat(/width (\d+)ms/.exec(line?.style.transition ?? "")?.[1] ?? "");
    expect(ms).toBeGreaterThan(9_500);
    expect(ms).toBeLessThanOrEqual(10_000);
  });
});

// REVIEW-FINAL fix E: a question that grows the card brings it into view in one eased move, as a
// row opened on Needs you does (R141), so its keys and its invitation stay on screen; never again
// while it stays open, and nothing moves when it closes.
describe("the question opening, and the card in view", () => {
  afterEach(() => {
    brought.watch = null;
  });

  it("brings its own card into view once, smoothly, and nothing on close", async () => {
    const { say, card } = await arriveWith([ruled(EMAIL, ASKS), OLDER]);
    const moves: [HTMLElement, boolean][] = [];
    brought.watch = (element, smooth) => moves.push([element, smooth]);
    await say("send it");
    await within(card).findByRole("status");
    const frame = card.closest<HTMLElement>("[data-card]");
    await waitFor(() => expect(moves).toHaveLength(1));
    expect(moves[0]?.[0]).toBe(frame);
    expect(moves[0]?.[1]).toBe(true);
    await new Promise((done) => setTimeout(done, 100));
    expect(moves).toHaveLength(1);

    await say("not now");
    await waitFor(() => expect($asking.get()).toBeNull());
    await new Promise((done) => setTimeout(done, 100));
    expect(moves).toHaveLength(1);
  });
});
