// Changing a draft in words.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $heard, $target, UNDO_MS } from "../../src/renderer/store/voice";
import { WAITING } from "../../preview/world-cards";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { wait } from "./open-session";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;
const SHORTER = "Hi Sam, Thursday at 2 works. Rowan";

const EMAIL: ApprovalCard = {
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam, thanks for the call today. Thursday at 2 works for the pricing review. Rowan",
    thread_id: "t-pricing",
  },
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const byId = (id: string) => WAITING.find((card) => card.id === id) as ApprovalCard;

async function openWith(cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  const say = (words: string, change: string) => {
    engine.reader.reads(words, { verb: "revise", words: change });
    return page.say(words);
  };
  const card = await screen.findByRole("region", { name: cards[0]?.summary });
  return { ...page, engine, say, card };
}

const shorterEmail = (card: ApprovalCard): ApprovalCard => ({
  ...card,
  email: { ...(card.email as NonNullable<ApprovalCard["email"]>), body: SHORTER },
});

afterEach(() => {
  vi.useRealTimers();
  $target.set(null);
  $heard.set({});
});

describe("a change in words", () => {
  it("says what was heard while Atlas changes it, then shows the new version still waiting", async () => {
    const { engine, say, card } = await openWith([EMAIL]);
    engine.revisions.rewrite = shorterEmail;
    const release = engine.revisions.holdNext();

    await say("Hmm, make it shorter", "make it shorter");

    expect(await within(card).findByRole("status")).toHaveTextContent(
      "Heard “make it shorter”. Changing it…",
    );
    release();
    expect(await within(card).findByText(SHORTER)).toBeInTheDocument();
    expect(within(card).getByRole("status")).toHaveTextContent("Heard “make it shorter”.");
    expect(within(card).getByRole("button", { name: "Undo" })).toBeInTheDocument();
    expect(engine.revisions.asked).toMatchObject([
      { approval_id: EMAIL.id, words: "make it shorter" },
    ]);
    expect(engine.decisions).toMatchObject([]);
    expect(engine.cards.get(EMAIL.id)?.status).toBe("pending");
  });

  it("a spoken yes while Atlas changes it waits for the change, deciding nothing meanwhile", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, say, compose, card } = await openWith([EMAIL]);
    engine.revisions.rewrite = shorterEmail;
    const release = engine.revisions.holdNext();
    await say("make it shorter", "make it shorter");
    await within(card).findByText(/Changing it…/);

    await act(async () => void (await compose.say("send it", {})));

    expect(await within(card).findByText("Wait for the change first.")).toBeInTheDocument();
    await wait(UNDO_MS);
    expect(engine.decisions).toEqual([]);
    release();
  });

  it("a spoken yes said while Atlas changes it never goes by itself once the change lands", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine, say, compose, card } = await openWith([EMAIL]);
    engine.revisions.rewrite = shorterEmail;
    const release = engine.revisions.holdNext();
    await say("make it shorter", "make it shorter");
    await within(card).findByText(/Changing it…/);
    await act(async () => void (await compose.say("send it", {})));
    expect(await within(card).findByText("Wait for the change first.")).toBeInTheDocument();

    release();

    expect(await within(card).findByText(SHORTER)).toBeInTheDocument();
    expect(await within(card).findByText("Changed. It waits for your yes.")).toBeInTheDocument();
    await wait(UNDO_MS);
    expect(engine.decisions).toEqual([]);
    expect(within(card).queryByText(/Nothing was sent/)).toBeNull();
    expect(within(card).queryByText("Wait for the change first.")).toBeNull();
  });

  it("Undo puts back the version before", async () => {
    const { user, engine, say, card } = await openWith([EMAIL]);
    engine.revisions.rewrite = shorterEmail;
    await say("make it shorter", "make it shorter");
    await within(card).findByText(SHORTER);

    await user.click(within(card).getByRole("button", { name: "Undo" }));

    expect(await within(card).findByText(EMAIL.email?.body as string)).toBeInTheDocument();
    expect(engine.revisions.undone).toEqual([EMAIL.id]);
    expect(within(card).queryByText(/Heard/)).toBeNull();
    expect(engine.decisions).toMatchObject([]);
  });

  it("offers no click for a change in words; the card's keys are its own", async () => {
    const { card } = await openWith([EMAIL]);
    expect(within(card).queryByRole("button", { name: /Make it shorter|Change it/ })).toBeNull();
    expect(within(card).getByRole("button", { name: "Send" })).toBeInTheDocument();
  });

  it("a change said to a card without words to shorten rewrites it", async () => {
    const invite = byId("c-invite");
    const { engine, say, card } = await openWith([invite]);

    await say("say Friday instead", "say Friday instead");

    await waitFor(() =>
      expect(engine.revisions.asked).toMatchObject([
        { approval_id: invite.id, words: "say Friday instead" },
      ]),
    );
    await waitFor(() =>
      expect(engine.cards.get(invite.id)?.calendar?.start).not.toBe(invite.calendar?.start),
    );
    expect(new Date(engine.cards.get(invite.id)?.calendar?.start ?? "").getDay()).toBe(5);
    expect(await within(card).findByRole("button", { name: "Undo" })).toBeInTheDocument();
  });

  it("a change Atlas couldn't make says why and leaves the draft as it was", async () => {
    const { engine, say, card } = await openWith([EMAIL]);
    engine.revisions.refusal = "Atlas couldn't make that change. The draft is as it was.";

    await say("make it rhyme", "make it rhyme");

    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "Atlas couldn't make that change. The draft is as it was.",
    );
    expect(within(card).getByText(EMAIL.email?.body as string)).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Undo" })).toBeNull();
    expect(within(card).getByRole("button", { name: /^Send$/ })).toBeInTheDocument();
  });

  it.each([
    "c-email",
    "c-invite",
    "c-slack",
    "c-crm",
    "c-note",
    "c-text",
    "c-browser",
    "c-credits",
  ])("works on every editable kind of card: %s", async (id) => {
    const { engine, say, card } = await openWith([byId(id)]);

    await say("make it shorter", "make it shorter");

    expect(await within(card).findByRole("button", { name: "Undo" })).toBeInTheDocument();
    expect(engine.cards.get(id)?.edited).toBe(true);
    expect(engine.cards.get(id)?.status).toBe("pending");
    expect(engine.decisions).toMatchObject([]);
  });
});
