// A chat's newest waiting card the user never aimed at, and a spoken yes or dismiss (V7; GLOSSARY,
// Lit card).
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard, NotificationTarget } from "../../src/contract/generated";
import { $asking, $heard, $inView, $needsClick, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";
import { ASKS, decides, EMAIL, NEEDS_A_CLICK, OLDER, QUESTION, ruled } from "./spoken-cards";

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
  $asking.set(null);
  $needsClick.set(null);
});

// Akash's rule (GLOSSARY, Lit card): a spoken yes or dismiss acts only on a card the user asked
// for. A chat's newest waiting card the user never aimed at is lit only because it is the newest,
// so it needs a click (run 2026-11-16-12-52-17-20: "send it", then "yes", sent such a draft).
describe("a chat's newest card the user never aimed at", () => {
  async function chatWith(cards: ApprovalCard[]) {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Answer Sam and Ana{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      cards.forEach((card, i) =>
        run.proposeCard(`call-${i}`, { ...card, place: "chat", session_id: run.sessionId }),
      );
      run.complete("They wait for your Send.");
    });
    const newest = cards.at(-1);
    const card = (await screen.findAllByRole("region", { name: newest?.summary ?? "" })).at(-1);
    if (!card) throw new Error("The chat's newest card is not drawn.");
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(card)).toBe(true));
    return { ...page, engine, card };
  }

  it.each([
    ["an ask", ASKS],
    ["the count passed", null],
  ])("with %s: “send it” needs a click, and “yes” after it sends nothing", async (_, rule) => {
    const { engine, say, card } = await chatWith([ruled(OLDER, rule), ruled(EMAIL, rule)]);
    expect(await say("send it")).toMatchObject({ ...NEEDS_A_CLICK, card: EMAIL.id });
    expect($asking.get()).toBeNull();
    expect(await within(card).findByText("This one needs a click.")).toBeVisible();
    await say("yes");
    expect(decides(engine)).toEqual([]);
  });

  // Run 2026-11-16-13-31-03-20: the card said "Hold ⌥ Space and say “Send”", then refused it.
  it("invites no “Send” it would refuse, until the user aims at it", async () => {
    const { user, card } = await chatWith([ruled(OLDER, ASKS), ruled(EMAIL, ASKS)]);
    const hint = () => card.closest("[data-card]")?.querySelector("[data-card-say]");
    expect(hint()?.textContent ?? "").not.toMatch(/Send/);
    await user.click(card);
    await waitFor(() => expect(hint()).toHaveTextContent(/and say.*“Send”/));
  });

  it("aimed at after its refusal, it no longer says it needs a click", async () => {
    const { say, user, card } = await chatWith([ruled(OLDER, ASKS), ruled(EMAIL, ASKS)]);
    expect(await say("send it")).toMatchObject(NEEDS_A_CLICK);
    expect(await within(card).findByText("This one needs a click.")).toBeVisible();
    await user.click(card);
    await waitFor(() => expect(within(card).queryByText("This one needs a click.")).toBeNull());
  });

  it("“dismiss it” needs a click too", async () => {
    const { engine, say } = await chatWith([ruled(OLDER, null), ruled(EMAIL, null)]);
    expect(await say("dismiss it")).toMatchObject(NEEDS_A_CLICK);
    expect(decides(engine)).toEqual([]);
  });

  it("“not now” still sets it aside", async () => {
    const { engine, say } = await chatWith([ruled(OLDER, null), ruled(EMAIL, null)]);
    expect((await say("not now")).kind).toBe("acted");
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({
      approval_id: EMAIL.id,
      decision: "not_now",
    });
  });

  type Chat = Awaited<ReturnType<typeof chatWith>>;
  const opens: [string, (chat: Chat) => Promise<unknown>][] = [
    ["a click on its body", ({ user, card }) => user.click(card)],
    ["focus landing on it (Tab, an arrow)", async ({ card }) => act(() => card.focus())],
    [
      "“next” walking the light round to it",
      async ({ say }) => {
        expect((await say("next")).kind).toBe("acted");
        expect((await say("next")).kind).toBe("acted");
      },
    ],
  ];
  it.each(opens)("opened by %s: “send it” asks, and “yes” says it was opened", async (_, open) => {
    const chat = await chatWith([ruled(OLDER, ASKS), ruled(EMAIL, ASKS)]);
    await open(chat);
    expect($target.get()).toBe(EMAIL.id);
    expect(await chat.say("send it")).toEqual({ kind: "asked" });
    await within(chat.card).findByText(QUESTION);
    expect((await chat.say("yes")).kind).toBe("acted");
    await waitFor(() => expect(decides(chat.engine)).toHaveLength(1));
    expect(decides(chat.engine)[0]?.params).toMatchObject({
      approval_id: EMAIL.id,
      decision: "approve",
      by: "spoken",
      lit: "opened",
    });
  });

  it("a notice that opens the chat at the card lights it as opened", async () => {
    const engine = new FakeEngine();
    const chatCard = (card: ApprovalCard) =>
      ruled({ ...card, place: "chat", session_id: "friday-chat" }, ASKS);
    engine.seed(
      "friday-chat",
      [
        ["rep", "Answer Sam and Ana"],
        [
          "atlas",
          "Both wait for your yes.",
          [
            { kind: "approval", card: chatCard(OLDER) },
            { kind: "approval", card: chatCard(EMAIL) },
            { kind: "text", text: "Both wait for your yes." },
          ],
        ],
      ],
      "Friday recap",
    );
    for (const card of [chatCard(OLDER), chatCard(EMAIL)])
      engine.cards.set(card.id, structuredClone(card));
    let openAlert: ((target: NotificationTarget) => void) | undefined;
    const page = await openMainWindow({
      engine,
      bridge: {
        alerts: {
          deviceId: async () => "mac",
          show: async () => true,
          onOpen: (callback) => {
            openAlert = callback;
            return () => undefined;
          },
        },
      },
    });
    act(() => openAlert?.({ session_id: "friday-chat", card_id: EMAIL.id }));
    const card = (await screen.findAllByRole("region", { name: EMAIL.summary })).at(-1);
    if (!card) throw new Error("The chat's card is not drawn.");
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(card)).toBe(true));
    expect(await page.say("send it")).toEqual({ kind: "asked" });
    await within(card).findByText(QUESTION);
    await page.say("yes");
    await waitFor(() => expect(decides(engine)).toHaveLength(1));
    expect(decides(engine)[0]?.params).toMatchObject({ approval_id: EMAIL.id, lit: "opened" });
  });
});
