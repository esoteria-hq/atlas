// The keyboard on Needs you (REDESIGN-R5 3.3, FIX-SPEC-R5 R3): from rest ArrowDown lands on the
// open card, the arrows walk the rows, Return opens a row as the one lit card, Escape closes it to
// its row with focus and the raise there and nothing lit; ⌘Return presses only a lit card's main key.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { CardFrame, CardMainKey } from "../../src/renderer/components/card-frame";
import { $arrived, $unlit, litNow, show } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const INVITE: ApprovalCard = {
  id: "card-invite",
  session_id: "compose-1",
  kind: "calendar.change",
  account: "rowan@example.com",
  summary: "Invite priya@acme.com: Intro call",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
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
  calendar: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
  },
  proposed_at: NOW - 600,
};

async function openNeedsYou() {
  const engine = new FakeEngine();
  for (const card of [INVITE, EMAIL]) engine.cards.set(card.id, structuredClone(card));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await screen.findByRole("region", { name: INVITE.summary });
  // At rest: nothing focused.
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  return page;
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
    // Walking the raise lights nothing new: the invite is still the open card.
    expect(screen.getByRole("region", { name: INVITE.summary })).toBeInTheDocument();

    await user.keyboard("{Enter}");
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    expect(screen.getByRole("button", { name: rowOf(INVITE.summary) })).toBeInTheDocument();
    await waitFor(() => expect(lit()).toHaveLength(1));
    expect(lit()[0]?.contains(email)).toBe(true);

    fireEvent.keyDown(email, { key: "Escape" });
    // It fades (150 ms) before it becomes its row.
    const closing = email.closest("[data-need]") as HTMLElement;
    expect(closing).toHaveClass("animate-close");
    await waitFor(() => expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull());
    // Rule A.5 (RULINGS-R5-VERDICT, bar 8.3 amended): the page goes back to its arrival state, the
    // invite open and lit again, and the keyboard's place stays on the row it closed.
    const again = await screen.findByRole("region", { name: INVITE.summary });
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: rowOf(EMAIL.summary) }),
      ),
    );
    await waitFor(() => expect(lit()).toHaveLength(1));
    expect(lit()[0]?.contains(again)).toBe(true);
    expect($unlit.get().size).toBe(0);
  });

  it("a shut list leaves a card outside it lit, and leaving the page lets its cards in again", async () => {
    const { user } = await openNeedsYou();
    await user.keyboard("{ArrowDown}");
    fireEvent.keyDown(screen.getByRole("region", { name: INVITE.summary }), { key: "Escape" });
    await waitFor(() => expect($unlit.get().size).toBe(2));
    // A card open elsewhere on the page (a chat's, a routine's) still takes its word.
    expect(litNow([EMAIL.id, INVITE.id], [EMAIL.id, INVITE.id, "card-elsewhere"])).toBe(
      "card-elsewhere",
    );
    // Unmounting the list clears its ids.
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
    expect(email.closest("[data-need]")).not.toHaveClass("animate-close");
    field.remove();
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

  // R39: a held chord repeats; only its first keydown presses.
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

// R39 with the window: on a card lit by arrival, one ⌘Return with the keyboard's place inside it
// presses its yes once; from the page's rest it presses nothing; and the chord's repeats press
// nothing on the card that opens next. Every press here is on the fake engine's cards.
describe("⌘Return held on Needs you", () => {
  it("presses the arrival-lit card once, nothing from rest, and no repeat lands on the next card", async () => {
    const engine = new FakeEngine();
    for (const card of [INVITE, EMAIL]) engine.cards.set(card.id, structuredClone(card));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const invite = await screen.findByRole("region", { name: INVITE.summary });
    await waitFor(() => expect($arrived.get()).toBe(INVITE.id));

    // From rest (focus on the page), nothing.
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    fireEvent.keyDown(document.body, { key: "Enter", metaKey: true });
    expect(engine.decisions).toEqual([]);

    // With the keyboard's place inside it: once.
    act(() => invite.focus());
    fireEvent.keyDown(invite, { key: "Enter", metaKey: true });
    fireEvent.keyDown(invite, { key: "Enter", metaKey: true, repeat: true });
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: INVITE.id, decision: "approve" }]),
    );

    // The next card opens; the chord still held repeats on it: nothing.
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    // Lit, so a press would reach it.
    act(() => show(EMAIL.id));
    await waitFor(() => expect(email.closest(".dotlight")).not.toBeNull());
    act(() => email.focus());
    fireEvent.keyDown(email, { key: "Enter", metaKey: true, repeat: true });
    await act(() => new Promise((done) => setTimeout(done, 300)));
    expect(engine.decisions).toHaveLength(1);
    expect(screen.getByRole("region", { name: EMAIL.summary })).toBeInTheDocument();
  });
});
