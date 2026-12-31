// The keyboard on Needs you.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { CardFrame, CardMainKey } from "../../src/renderer/components/card-frame";
import { $arrived, $unlit, litNow, show } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";
import { wait } from "./open-session";
import { CLOSE_MS, FOCUS_WAIT_MS } from "../../src/renderer/app/needs/NeedsList";
import { GLIDE_MAX_MS } from "../../src/renderer/lib/scroll-into-view";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const INVITE: ApprovalCard = {
  id: "card-invite",
  session_id: "compose-1",
  kind: "calendar.change",
  account: "rowan@example.com",
  summary: "Invite priya@acme.com: Intro call",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "calendar.change",
    calendar: {
      action: "create",
      title: "Intro call",
      start: "2026-10-15T15:00:00+00:00",
      end: "2026-10-15T15:30:00+00:00",
      attendees: ["priya@acme.com"],
      location: "",
      description: "",
      response: null,
    },
  },
  proposed_at: NOW,
  click_only: false,
  yes_word: "Book",
  place: "approvals",
  category: "answer",
};

const EMAIL: ApprovalCard = {
  ...INVITE,
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  summary: "Email to sam@globex.com: Pricing for Q4",
  yes_word: "Send",
  body: {
    kind: "email.send",
    email: {
      to: ["sam@globex.com"],
      cc: [],
      bcc: [],
      subject: "Re: Pricing for Q4",
      body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
      thread_id: "t-pricing",
    },
  },
  proposed_at: NOW - 600,
};

const FOLLOW_UP: ApprovalCard = {
  ...EMAIL,
  id: "card-follow-up",
  session_id: "session-8",
  summary: "Email to lee@initech.com: Follow-up",
  body: {
    kind: "email.send",
    email: {
      to: ["lee@initech.com"],
      cc: [],
      bcc: [],
      subject: "Follow-up",
      body: "Hi Lee,\n\nFollowing up on Tuesday.\n\nRowan",
      thread_id: "t-lee",
    },
  },
  proposed_at: NOW - 1200,
};

const THANKS: ApprovalCard = {
  ...EMAIL,
  id: "card-thanks",
  session_id: "session-9",
  summary: "Email to kim@hooli.com: Thanks",
  body: {
    kind: "email.send",
    email: {
      to: ["kim@hooli.com"],
      cc: [],
      bcc: [],
      subject: "Thanks",
      body: "Hi Kim,\n\nThanks for today.\n\nRowan",
      thread_id: "t-kim",
    },
  },
  proposed_at: NOW - 1800,
};

async function openNeedsYou(cards = [INVITE, EMAIL]) {
  const engine = new FakeEngine();
  for (const card of cards) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const invite = await screen.findByRole("region", { name: INVITE.summary });
  await waitFor(() => expect(invite.closest(".dotlight")).not.toBeNull());
  // The page change gives focus to the page a frame on, from the rail key that was pressed: let it,
  // or it lands after a test has moved focus back to that key.
  await act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  return { ...page, invite };
}

const lit = () => document.querySelectorAll(".dotlight");

describe("Needs you by keyboard", () => {
  it("enters at the open card, walks to a row, opens it lit, and Escape closes it to its row", async () => {
    const { user } = await openNeedsYou();
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(screen.getByRole("region", { name: INVITE.summary }));
    await user.keyboard("{ArrowDown}");
    const row = screen.getByRole("button", { name: rowOf(EMAIL.summary) });
    expect(document.activeElement).toBe(row);
    expect(screen.getByRole("region", { name: INVITE.summary })).toBeInTheDocument();

    await user.keyboard("{Enter}");
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    expect(screen.getByRole("button", { name: rowOf(INVITE.summary) })).toBeInTheDocument();
    await waitFor(() => expect(lit()).toHaveLength(1));
    expect(lit()[0]?.contains(email)).toBe(true);

    fireEvent.keyDown(email, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull());
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: rowOf(EMAIL.summary) }),
      ),
    );
    // It closes to its tile, and none opens somewhere else in its place.
    expect(screen.getByRole("button", { name: rowOf(INVITE.summary) })).toBeInTheDocument();
    expect(lit()).toHaveLength(0);
  });

  it("Needs you drawn again just after a card closed to its row takes the keyboard at its open card", async () => {
    const { user } = await openNeedsYou();
    await user.click(screen.getByRole("button", { name: rowOf(EMAIL.summary) }));
    fireEvent.keyDown(await screen.findByRole("region", { name: EMAIL.summary }), {
      key: "Escape",
    });
    const row = () => screen.getByRole("button", { name: rowOf(EMAIL.summary) });
    await waitFor(() => expect(document.activeElement).toBe(row()));
    cleanup();

    const again = await openNeedsYou();
    await again.user.keyboard("{ArrowDown}");

    expect(document.activeElement).toBe(screen.getByRole("region", { name: INVITE.summary }));
  });

  it("Home left behind hears no arrow: from rest they are the page's the user went to", async () => {
    const stopped: ApprovalCard = {
      ...EMAIL,
      status: "failed",
      lifecycle: { status: "failed", problem: "The address bounced.", stuck: true },
    };
    const engine = new FakeEngine();
    engine.cards.set(stopped.id, structuredClone(stopped));
    const { user } = await openMainWindow({ engine });
    expect(await screen.findByRole("button", { name: rowOf(EMAIL.summary) })).toBeVisible();
    await railTo(user, /^Needs you/);
    const card = await screen.findByRole("region", { name: EMAIL.summary });
    await act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
    act(() => (document.activeElement as HTMLElement | null)?.blur());

    await user.keyboard("{ArrowDown}");

    expect(card).toHaveFocus();
  });

  it("a card closed keeps focus the user moved as it closed, never pulling it to its tile", async () => {
    const { invite } = await openNeedsYou();
    act(() => invite.focus());
    expect(invite).toHaveFocus();
    vi.useFakeTimers();

    fireEvent.keyDown(invite, { key: "Escape" });
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    const elsewhere = screen.getByRole("button", { name: /^Needs you/ });
    act(() => elsewhere.focus());

    await wait(FOCUS_WAIT_MS);
    expect(elsewhere).toHaveFocus();
  });

  it.each([
    ["down", "ArrowDown", FOLLOW_UP, THANKS],
    ["up", "ArrowUp", FOLLOW_UP, EMAIL],
  ] as const)(
    "a tile the user moves %s to as a card closes keeps focus",
    async (_way, key, opened, beside) => {
      const { user } = await openNeedsYou([INVITE, EMAIL, FOLLOW_UP, THANKS]);
      await user.click(screen.getByRole("button", { name: rowOf(opened.summary) }));
      const card = await screen.findByRole("region", { name: opened.summary });
      await waitFor(() => expect(card).toHaveFocus());
      vi.useFakeTimers();

      fireEvent.keyDown(card, { key: "Escape" });
      await wait(20);
      expect(screen.getByRole("button", { name: rowOf(opened.summary) })).toHaveFocus();
      fireEvent.keyDown(document.activeElement ?? document.body, { key });
      const tile = screen.getByRole("button", { name: rowOf(beside.summary) });
      expect(tile).toHaveFocus();

      await wait(FOCUS_WAIT_MS);
      expect(tile).toHaveFocus();
    },
  );

  it("left and right go through the queue from rest and from the open card, and stop at its ends", async () => {
    const { user } = await openNeedsYou([INVITE, EMAIL, FOLLOW_UP]);
    const region = (card: ApprovalCard) => screen.queryByRole("region", { name: card.summary });

    await user.keyboard("{ArrowRight}");
    expect(region(EMAIL)).toBeVisible();
    expect(region(INVITE)).toBeNull();

    await user.keyboard("{ArrowDown}");
    expect(region(EMAIL)).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    await waitFor(() => expect(region(FOLLOW_UP)).toHaveFocus());
    await user.keyboard("{ArrowRight}");
    expect(region(FOLLOW_UP)).toHaveFocus();
    await user.keyboard("{ArrowLeft}{ArrowLeft}{ArrowLeft}");
    await waitFor(() => expect(region(INVITE)).toBeVisible());
  });

  it("rows above and below a card stay the same rows as it opens and closes", async () => {
    const { user } = await openNeedsYou([INVITE, EMAIL, FOLLOW_UP, THANKS]);
    const rowFor = (card: ApprovalCard) =>
      screen.getByRole("button", { name: rowOf(card.summary) });
    const email = rowFor(EMAIL);
    const thanks = rowFor(THANKS);

    await user.click(rowFor(FOLLOW_UP));
    const followUp = await screen.findByRole("region", { name: FOLLOW_UP.summary });
    expect(rowFor(EMAIL)).toBe(email);
    expect(rowFor(THANKS)).toBe(thanks);

    fireEvent.keyDown(followUp, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: FOLLOW_UP.summary })).toBeNull(),
    );
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    expect(rowFor(EMAIL)).toBe(email);
    expect(rowFor(THANKS)).toBe(thanks);
  });

  it("arrows pressed faster than a card can take the keyboard still end on the open one", async () => {
    const { user, invite } = await openNeedsYou([INVITE, EMAIL, FOLLOW_UP, THANKS]);
    act(() => invite.focus());

    await user.keyboard("{ArrowRight}{ArrowRight}{ArrowRight}");

    const last = await screen.findByRole("region", { name: THANKS.summary });
    await waitFor(() => expect(last).toHaveFocus());
  });

  it("Escape on a row beside the open card closes it to its own row", async () => {
    const { user } = await openNeedsYou();
    await user.keyboard("{ArrowDown}{ArrowDown}");
    const beside = screen.getByRole("button", { name: rowOf(EMAIL.summary) });
    expect(beside).toHaveFocus();
    vi.useFakeTimers();

    fireEvent.keyDown(beside, { key: "Escape" });
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    await wait(FOCUS_WAIT_MS);
    expect(screen.getByRole("button", { name: rowOf(INVITE.summary) })).toHaveFocus();
  });

  it("a card closed just before the user leaves never pulls focus to its row when they come back", async () => {
    const { user } = await openNeedsYou();
    await user.click(screen.getByRole("button", { name: rowOf(EMAIL.summary) }));
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    fireEvent.keyDown(email, { key: "Escape" });
    const row = () => screen.getByRole("button", { name: rowOf(EMAIL.summary) });
    await waitFor(() => expect(row()).toHaveFocus());

    await railTo(user, "Calendar");
    await railTo(user, /^Needs you/);
    await screen.findByRole("region", { name: INVITE.summary });
    const main = screen.getByRole("main");
    await waitFor(() => expect(main.contains(document.activeElement)).toBe(true));
    await act(() => new Promise((done) => setTimeout(done, 100)));
    expect(row()).not.toHaveFocus();
    expect(main).toHaveFocus();
  });

  it("a shut list leaves a card outside it lit, and leaving the page lets its cards in again", async () => {
    const { user } = await openNeedsYou();
    await user.keyboard("{ArrowDown}");
    fireEvent.keyDown(screen.getByRole("region", { name: INVITE.summary }), { key: "Escape" });
    await waitFor(() => expect($unlit.get().size).toBe(2));
    expect(litNow([EMAIL.id, INVITE.id], [EMAIL.id, INVITE.id, "card-elsewhere"])).toBe(
      "card-elsewhere",
    );
    await railTo(user, "Calendar");
    await waitFor(() => expect($unlit.get().size).toBe(0));
  });

  it("Escape in a field being changed stays with the field", async () => {
    const { user } = await openNeedsYou();
    await user.click(screen.getByRole("button", { name: rowOf(EMAIL.summary) }));
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    const field = document.createElement("input");
    field.defaultValue = "a";
    field.value = "ab";
    email.appendChild(field);
    fireEvent.keyDown(field, { key: "Escape" });
    expect(screen.getByRole("region", { name: EMAIL.summary })).toBe(email);
    field.remove();
  });
});

describe("an area's list closes a card where it stood", () => {
  const CARD_TOP = 557;
  const ROW_AT_REST = 695;
  const SETTLED_BY = -24;
  const stuck = (card: ApprovalCard): ApprovalCard => ({
    ...card,
    area: "sales",
    status: "failed",
    lifecycle: { status: "failed", problem: "The address bounced.", stuck: true },
  });

  async function closeFollowUp() {
    const engine = new FakeEngine();
    for (const card of [EMAIL, FOLLOW_UP, THANKS])
      engine.cards.set(card.id, stuck(structuredClone(card)));
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Sales");
    const row = () =>
      screen.getByRole("button", { name: new RegExp(`^${FOLLOW_UP.summary}, needs you`) });
    await waitFor(() => expect(row()).toBeVisible());
    await user.click(row());
    const followUp = await screen.findByRole("region", { name: FOLLOW_UP.summary });
    await waitFor(() => expect(followUp).toHaveFocus());
    await act(() => new Promise<void>((done) => setTimeout(done, GLIDE_MAX_MS + 100)));
    const open = followUp.closest("[data-need]") as HTMLElement;
    const key = open.dataset.need;
    const main = screen.getByRole("main");
    let scroll = 0;
    Object.defineProperty(main, "scrollTop", {
      configurable: true,
      get: () => scroll,
      set: (top: number) => {
        scroll = top;
      },
    });
    const layout = { above: 0 };
    const box = (top: number) => ({ top, bottom: top + 40, height: 40 }) as DOMRect;
    const spy = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      if (this.getAttribute("data-need") === key) return box(CARD_TOP - scroll);
      if (this.getAttribute("data-need-row") === key)
        return box(ROW_AT_REST + layout.above - scroll);
      return box(0);
    });
    onTestFinished(() => spy.mockRestore());
    vi.useFakeTimers();
    onTestFinished(() => void vi.useRealTimers());
    fireEvent.keyDown(followUp, { key: "Escape" });
    expect(open).toHaveClass("animate-close");
    await wait(CLOSE_MS);
    expect(row()).toHaveFocus();
    return {
      layout,
      rowTop: () => row().getBoundingClientRect().top,
      scrollBy: (by: number) => {
        scroll += by;
      },
    };
  }

  it("once the card resting above it has settled", async () => {
    const page = await closeFollowUp();
    expect(page.rowTop()).toBe(CARD_TOP);

    page.layout.above = SETTLED_BY;
    await wait(50);
    expect(page.rowTop()).toBe(CARD_TOP);
  });

  it("and leaves the page where the user scrolled it after that", async () => {
    const page = await closeFollowUp();
    page.scrollBy(200);

    page.layout.above = SETTLED_BY;
    await wait(50);
    expect(page.rowTop()).toBe(CARD_TOP - 200 + SETTLED_BY);
  });
});

describe("Home's card stands over its row", () => {
  it("closed, it gives its leaf the keyboard and never moves the page to where the card was", async () => {
    const engine = new FakeEngine();
    engine.cards.set(EMAIL.id, {
      ...structuredClone(EMAIL),
      status: "failed",
      lifecycle: { status: "failed", problem: "The address bounced.", stuck: true },
    });
    const { user } = await openMainWindow({ engine });
    const leaf = () => screen.getByRole("button", { name: rowOf(EMAIL.summary) });
    await waitFor(() => expect(leaf()).toBeVisible());
    await user.click(leaf());
    const card = await screen.findByRole("region", { name: EMAIL.summary });
    await waitFor(() => expect(card).toHaveFocus());
    await act(() => new Promise<void>((done) => setTimeout(done, GLIDE_MAX_MS + 100)));
    const main = screen.getByRole("main");
    const moved = vi.fn();
    Object.defineProperty(main, "scrollTop", { configurable: true, get: () => 0, set: moved });
    const spy = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      const top = this.hasAttribute("data-need") ? 120 : 700;
      return { top, bottom: top + 40, height: 40 } as DOMRect;
    });
    onTestFinished(() => spy.mockRestore());
    vi.useFakeTimers();
    onTestFinished(() => void vi.useRealTimers());

    fireEvent.keyDown(card, { key: "Escape" });
    await wait(FOCUS_WAIT_MS);

    expect(leaf()).toHaveFocus();
    expect(moved).not.toHaveBeenCalled();
  });
});

describe("⌘Return on a card", () => {
  const card = (lit: boolean, disabled = false) => {
    const yes = vi.fn();
    const view = render(
      <CardFrame id="c1" label="A card" lit={lit}>
        <button type="button">Not now</button>
        <CardMainKey disabled={disabled} onClick={yes}>
          Send
        </CardMainKey>
      </CardFrame>,
    );
    return { yes, view };
  };

  it("presses the lit card's main key once, from anywhere in the card", () => {
    const { yes } = card(true);
    fireEvent.keyDown(screen.getByRole("button", { name: "Not now" }), {
      key: "Enter",
      metaKey: true,
    });
    expect(yes).toHaveBeenCalledTimes(1);
    expect(document.querySelectorAll("[data-card] [data-main-key]")).toHaveLength(1);
  });

  it("does nothing on an unlit card, or with the main key held back", () => {
    const unlit = card(false);
    fireEvent.keyDown(screen.getByRole("region", { name: "A card" }), {
      key: "Enter",
      metaKey: true,
    });
    expect(unlit.yes).not.toHaveBeenCalled();
    unlit.view.unmount();
    const held = card(true, true);
    fireEvent.keyDown(screen.getByRole("region", { name: "A card" }), {
      key: "Enter",
      metaKey: true,
    });
    expect(held.yes).not.toHaveBeenCalled();
  });

  it("presses nothing on a repeat", () => {
    const { yes } = card(true);
    fireEvent.keyDown(screen.getByRole("button", { name: "Not now" }), {
      key: "Enter",
      metaKey: true,
      repeat: true,
    });
    expect(yes).not.toHaveBeenCalled();
  });

  it("does nothing on a plain Return", () => {
    const { yes } = card(true);
    fireEvent.keyDown(screen.getByRole("region", { name: "A card" }), { key: "Enter" });
    expect(yes).not.toHaveBeenCalled();
  });
});

describe("⌘Return held on Needs you", () => {
  it("presses the arrival-lit card once, nothing from rest, and no repeat lands on the next card", async () => {
    const engine = new FakeEngine();
    for (const card of [INVITE, EMAIL]) engine.cards.set(card.id, structuredClone(card));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const invite = await screen.findByRole("region", { name: INVITE.summary });
    await waitFor(() => expect($arrived.get()).toBe(INVITE.id));

    act(() => (document.activeElement as HTMLElement | null)?.blur());
    fireEvent.keyDown(document.body, { key: "Enter", metaKey: true });
    expect(engine.decisions).toEqual([]);

    act(() => invite.focus());
    fireEvent.keyDown(invite, { key: "Enter", metaKey: true });
    fireEvent.keyDown(invite, { key: "Enter", metaKey: true, repeat: true });
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: INVITE.id, decision: "approve" }]),
    );

    const email = await screen.findByRole("region", { name: EMAIL.summary });
    act(() => show(EMAIL.id));
    await waitFor(() => expect(email.closest(".dotlight")).not.toBeNull());
    act(() => email.focus());
    fireEvent.keyDown(email, { key: "Enter", metaKey: true, repeat: true });
    await act(() => new Promise((done) => setTimeout(done, 300)));
    expect(engine.decisions).toHaveLength(1);
    expect(screen.getByRole("region", { name: EMAIL.summary })).toBeInTheDocument();
  });
});
