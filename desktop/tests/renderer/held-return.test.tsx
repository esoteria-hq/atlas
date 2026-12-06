// S1 (the steward's safety condition for the gate-walk batch): Return, Space and a held Return on
// a focused card, or on its head, only open the card. They never press its main key (Send,
// Approve, Do it…), and never the chat's Send: reaching a main key is a move of its own.
//
// A held key is a fresh keydown followed by keydowns with `repeat` set, each sent to whatever has
// focus at that moment; a browser presses a focused button on each Return keydown it is not told
// to ignore, and on a Space let go over it. `heldRepeat` and `spaceUp` do what the browser does
// (jsdom presses nothing by itself).
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { CardFrame, CardMainKey } from "../../src/renderer/components/card-frame";
import { guardKeys } from "../../src/renderer/components/fresh-press-guard";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

/** One repeat of a held Return on `element`, as the browser sends it: a keydown with `repeat`
 * set and, unless it was refused, the press a button takes on Return. */
function heldRepeat(element: Element) {
  const pressed = fireEvent.keyDown(element, { key: "Enter", code: "Enter", repeat: true });
  if (pressed && element instanceof HTMLButtonElement) element.click();
}

/** Space let go over `element`: the browser presses a button then, unless refused. */
function spaceUp(element: Element) {
  const pressed = fireEvent.keyUp(element, { key: " ", code: "Space" });
  if (pressed && element instanceof HTMLButtonElement) element.click();
}

const NOW = Date.now() / 1000;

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
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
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

const OTHER: ApprovalCard = {
  ...EMAIL,
  id: "card-other",
  summary: "Email to dana@acme.com: Thursday agenda",
  email: {
    to: ["dana@acme.com"],
    cc: [],
    bcc: [],
    subject: "Thursday agenda",
    body: "Hi Dana,\n\nThe agenda is attached.\n\nRowan",
    thread_id: "t-agenda",
  },
  proposed_at: NOW - 600,
};

/** The requests that would decide a card or send a message. */
const acts = (engine: FakeEngine) =>
  engine.requests
    .map((request) => request.method)
    .filter((method) => /decide|approve|allow|deny|send|ask$|message/i.test(method));

describe("a main key is never pressed by a held or doubled key", () => {
  // The window's fresh-press guard refuses the repeats (merge B1, R1): the main window, the pill and
  // a Canvas put it on their window; a card drawn alone here gets it the same way.
  let off: () => void;
  beforeEach(() => {
    off = guardKeys(window);
  });
  afterEach(() => off());
  const card = () => {
    const yes = vi.fn();
    render(
      <CardFrame id="c1" label="A card" lit>
        <button type="button">Not now</button>
        <CardMainKey onClick={yes}>Send</CardMainKey>
      </CardFrame>,
    );
    return { yes, key: screen.getByRole("button", { name: "Send" }) };
  };

  it("a held Return's repeats reaching the main key press nothing", () => {
    const { yes, key } = card();
    key.focus();
    for (let i = 0; i < 5; i++) heldRepeat(key);
    expect(yes).not.toHaveBeenCalled();
  });

  it("a Space that went down elsewhere and is let go on the main key presses nothing", () => {
    const { yes, key } = card();
    // Space went down on the row that opened the card; focus then moved to the main key.
    fireEvent.keyDown(screen.getByRole("button", { name: "Not now" }), { key: " " });
    key.focus();
    spaceUp(key);
    expect(yes).not.toHaveBeenCalled();
  });

  it("a fresh Return or Space made on the main key itself still presses it, once each", () => {
    const { yes, key } = card();
    key.focus();
    const pressed = fireEvent.keyDown(key, { key: "Enter" });
    if (pressed) key.click();
    expect(yes).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(key, { key: " " });
    spaceUp(key);
    expect(yes).toHaveBeenCalledTimes(2);
  });
});

describe("a card opened by a held Return", () => {
  it("on Needs you: opens the card, focus on its sheet, and no repeat or second Return decides it", async () => {
    const engine = new FakeEngine();
    for (const each of [EMAIL, OTHER]) engine.cards.set(each.id, structuredClone(each));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await screen.findByRole("region", { name: EMAIL.summary });
    const row = await screen.findByRole("button", { name: rowOf(OTHER.summary) });
    act(() => row.focus());
    const before = acts(engine).length;
    // Return goes down on the row and is held.
    await user.keyboard("{Enter>}");
    const opened = await screen.findByRole("region", { name: OTHER.summary });
    await waitFor(() => expect(opened.contains(document.activeElement)).toBe(true));
    for (let i = 0; i < 8; i++) heldRepeat(document.activeElement as Element);
    await user.keyboard("{/Enter}");
    // A doubled Return: a second, separate press where focus now is.
    await user.keyboard("{Enter}");
    expect(document.activeElement?.matches("[data-main-key]")).toBe(false);
    expect(acts(engine).slice(before)).toEqual([]);
    expect(engine.cards.get(OTHER.id)?.status).toBe("pending");
    expect(screen.getByRole("region", { name: OTHER.summary })).toBeInTheDocument();
  });

  it("a row's own repeats press nothing: a held Return opens a row once and never shuts it", async () => {
    const engine = new FakeEngine();
    for (const each of [EMAIL, OTHER]) engine.cards.set(each.id, structuredClone(each));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const row = await screen.findByRole("button", { name: rowOf(OTHER.summary) });
    act(() => row.focus());
    await user.keyboard("{Enter>}");
    // A repeat that reaches the row before focus moves on: refused, so nothing shuts or reopens.
    const stillRow = screen.queryByRole("button", { name: rowOf(OTHER.summary) });
    if (stillRow) heldRepeat(stillRow);
    await user.keyboard("{/Enter}");
    expect(await screen.findByRole("region", { name: OTHER.summary })).toBeInTheDocument();
  });
});

describe("a chat opened by a held Return", () => {
  // Two layers refuse these repeats: the window's guard (`fresh-press-guard.ts`) and the box's own
  // check (`prompt-field.tsx`). This test passes on either alone, so it cannot say which refused;
  // `held-return-layers.test.tsx` holds each alone (G1 the box, G2 the window's guard).
  it("the repeats that land in its composer never send the words waiting there", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "acme",
      [
        ["rep", "How is Acme doing?"],
        ["atlas", "Acme renews in March."],
      ],
      "Acme",
    );
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await within(sessionLog()).findByText("Acme renews in March.");
    await user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Not ready to send");
    await railTo(user, "Calendar");
    await waitFor(() => expect(document.activeElement).toBe(document.querySelector("main")));
    const sent = engine.repMessageIds("acme").length;
    // Return goes down on the chat's row in the rail and is held; the chat opens with focus in
    // its composer, where the repeats land.
    const row = screen.getByRole("button", { name: "Acme" });
    act(() => row.focus());
    await user.keyboard("{Enter>}");
    const box = await screen.findByRole("textbox", { name: "Message Atlas" });
    await waitFor(() => expect(document.activeElement).toBe(box));
    for (let i = 0; i < 6; i++)
      fireEvent.keyDown(box, { key: "Enter", code: "Enter", repeat: true });
    await user.keyboard("{/Enter}");
    await act(async () => {
      await new Promise((done) => setTimeout(done, 50));
    });
    expect(engine.repMessageIds("acme")).toHaveLength(sent);
    expect(box).toHaveValue("Not ready to send");
  });
});
