// The keyboard on Needs you.
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { CardFrame, CardMainKey } from "../../src/renderer/components/card-frame";
import { $arrived, $unlit, litNow, show } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";
import { wait } from "./open-session";
import { CLOSE_MS, FOCUS_WAIT_MS } from "../../src/renderer/app/needs/NeedsList";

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
  await waitFor(() => expect(document.activeElement?.tagName).toBe("MAIN"));
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  return page;
}

const lit = () => document.querySelectorAll(".dotlight");

const frames = (count: number) =>
  new Promise<void>((done) => {
    const step = (left: number) => (left ? requestAnimationFrame(() => step(left - 1)) : done());
    step(count);
  });

afterEach(() => {
  vi.useRealTimers();
});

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
    const closing = email.closest("[data-need]") as HTMLElement;
    expect(closing).toHaveClass("animate-close");
    await waitFor(() => expect(screen.queryByRole("region", { name: EMAIL.summary })).toBeNull());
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

  it("a card closing keeps focus the user moved while it closed, never pulling it to its row", async () => {
    const { user } = await openNeedsYou();
    await user.keyboard("{ArrowDown}");
    const open = screen.getByRole("region", { name: INVITE.summary });
    expect(document.activeElement).toBe(open);
    vi.useFakeTimers({ shouldAdvanceTime: true });

    fireEvent.keyDown(open, { key: "Escape" });
    expect(open.closest("[data-need]")).toHaveClass("animate-close");
    const elsewhere = screen.getByRole("button", { name: /^Needs you/ });
    act(() => elsewhere.focus());

    await wait(CLOSE_MS + FOCUS_WAIT_MS);
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    expect(document.activeElement).toBe(elsewhere);
  });

  it("a card closed just before the user left never pulls focus to its row when they come back", async () => {
    const { user } = await openNeedsYou();
    await user.click(screen.getByRole("button", { name: rowOf(EMAIL.summary) }));
    fireEvent.keyDown(await screen.findByRole("region", { name: EMAIL.summary }), {
      key: "Escape",
    });
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: rowOf(EMAIL.summary) }),
      ),
    );

    await railTo(user, "Calendar");
    await railTo(user, /^Needs you/);
    const invite = await screen.findByRole("region", { name: INVITE.summary });
    await waitFor(() => expect(document.activeElement?.tagName).toBe("MAIN"));
    await act(() => frames(2));
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(invite);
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
