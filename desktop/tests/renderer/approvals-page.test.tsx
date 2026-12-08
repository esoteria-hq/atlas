// The Approvals page: every card waiting for the user's yes, its keys, what was decided, and the
// rail's count.
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setPressUndoMs, undoHeard } from "../../src/renderer/store/voice";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { MainWindowPage } from "../../src/preload/bridge";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { moreItems, openCard, openMainWindow, pickMore, railTo, rowOf } from "./open-main-window";
import { wait } from "./open-session";
import {
  NOW,
  INVITE,
  EMAIL,
  TO_THE_LIST,
  said,
  openApprovals,
  waiting,
  card,
} from "./approvals-world";

describe("the Approvals page", () => {
  it("lists every card waiting, newest first, the first open and the rest a line, and the rail counts them", async () => {
    const { user } = await openApprovals();

    const invite = await screen.findByRole("region", {
      name: "Invite priya@acme.com: Intro call",
    });
    expect(waiting()).toEqual([
      "Invite priya@acme.com: Intro call",
      "Email to sam@globex.com: Pricing for Q4",
    ]);
    for (const name of [/^(Send|Book)$/, "Discard"])
      expect(within(invite).getByRole("button", { name })).toBeEnabled();
    expect(within(invite).queryByRole("button", { name: "Edit" })).toBeNull();
    const email = await openCard(user, "Email to sam@globex.com: Pricing for Q4");
    for (const name of [/^(Send|Book)$/, "Discard"])
      expect(within(email).getByRole("button", { name })).toBeEnabled();
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(rail).getByRole("button", { name: /^Needs you/ })).toHaveTextContent(
      "Needs you2",
    );
  });

  it("leaves out a card raised in a chat: it is decided in its chat, and the rail doesn't count it", async () => {
    const IN_CHAT: ApprovalCard = {
      ...EMAIL,
      id: "card-chat",
      summary: "Email to priya@northwind.io: Q1 pricing",
      place: "chat",
    };
    await openApprovals([INVITE, EMAIL, IN_CHAT]);

    await screen.findByRole("region", { name: "Invite priya@acme.com: Intro call" });
    expect(waiting()).toEqual([
      "Invite priya@acme.com: Intro call",
      "Email to sam@globex.com: Pricing for Q4",
    ]);
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(rail).getByRole("button", { name: /^Needs you/ })).toHaveTextContent(
      "Needs you2",
    );
  });

  it("a card holding one action reads Deny and Allow once, Always allow behind More, with its risk above them", async () => {
    const HELD: ApprovalCard = {
      ...INVITE,
      id: "card-crm",
      kind: "crm.change",
      summary: "Delete 14 bounced contacts",
      calendar: null,
      yes_word: "Allow once",
      no_word: "Deny",
      always_allow: true,
      risk: "This can't be undone.",
    };
    const { user, engine } = await openApprovals([HELD]);

    const card = await screen.findByRole("region", { name: "Delete 14 bounced contacts" });
    const shown = within(card);
    expect(shown.getByRole("list", { name: "Before you say yes" })).toHaveTextContent(
      "This can't be undone.",
    );
    for (const name of ["More", "Not now", "Deny", "Allow once"])
      expect(shown.getByRole("button", { name })).toBeEnabled();
    expect(shown.queryByRole("button", { name: "Always allow" })).toBeNull();
    await pickMore(user, card, "Always allow");

    await waitFor(() =>
      expect(engine.decisions.map((d) => [d.approval_id, d.decision])).toContainEqual([
        "card-crm",
        "always_allow",
      ]),
    );
  });

  it("a command for the user's computer also offers Never, which runs nothing", async () => {
    const COMMAND: ApprovalCard = {
      ...INVITE,
      id: "card-command",
      kind: "tool.action",
      summary: "Run a command on your computer",
      calendar: null,
      yes_word: "Allow once",
      no_word: "Deny",
      always_allow: true,
      never_allow: true,
    };
    const { user, engine } = await openApprovals([COMMAND]);

    const card = await screen.findByRole("region", { name: "Run a command on your computer" });
    const shown = within(card);
    for (const name of ["More", "Not now", "Deny", "Allow once"])
      expect(shown.getByRole("button", { name })).toBeEnabled();
    await user.click(shown.getByRole("button", { name: "More" }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Never",
      "Always allow",
    ]);
    await user.click(screen.getByRole("menuitem", { name: "Never" }));

    await waitFor(() =>
      expect(engine.decisions.map((d) => [d.approval_id, d.decision])).toContainEqual([
        "card-command",
        "never",
      ]),
    );
  });

  it("an email card offers Save draft, which saves it and sends nothing", async () => {
    const { user, engine } = await openApprovals([EMAIL]);

    const shown = within(await screen.findByRole("region", { name: EMAIL.summary }));
    await pickMore(
      user,
      shown.getByRole("button", { name: "More" }).closest("section") as HTMLElement,
      "Save draft",
    );

    await waitFor(() =>
      expect(engine.decisions.map((d) => [d.approval_id, d.decision])).toContainEqual([
        "card-email",
        "save_draft",
      ]),
    );
  });

  it("Save draft keeps the edited body and the files still shown", async () => {
    if (!EMAIL.email) throw new Error("The email fixture needs its draft");
    const { user, engine } = await openApprovals([
      {
        ...EMAIL,
        email: {
          ...EMAIL.email,
          attached: [{ name: "proposal.pdf", source: "file", size: 120 }],
        },
      },
    ]);
    const shown = within(await screen.findByRole("region", { name: EMAIL.summary }));
    await user.click(shown.getByRole("button", { name: "Take proposal.pdf off this send" }));
    await user.click(shown.getByText(/Thursday at 2 works/));
    await user.click(shown.getByRole("textbox", { name: "Body" }));
    await user.clear(shown.getByRole("textbox", { name: "Body" }));
    await user.type(shown.getByRole("textbox", { name: "Body" }), "Friday at 3 works.");

    await pickMore(
      user,
      shown.getByRole("button", { name: "More" }).closest("section") as HTMLElement,
      "Save draft",
    );

    await waitFor(() =>
      expect(engine.decisions).toContainEqual(
        expect.objectContaining({
          approval_id: "card-email",
          decision: "save_draft",
          expected_revision: 1,
          edits: { body: "Friday at 3 works.", files: [] },
        }),
      ),
    );
  });

  it("Save draft leaves out attachments removed without opening the editor", async () => {
    if (!EMAIL.email) throw new Error("The email fixture needs its draft");
    const { user, engine } = await openApprovals([
      {
        ...EMAIL,
        email: {
          ...EMAIL.email,
          attached: [{ name: "proposal.pdf", source: "file", size: 120 }],
        },
      },
    ]);
    const shown = within(await screen.findByRole("region", { name: EMAIL.summary }));
    await user.click(shown.getByRole("button", { name: "Take proposal.pdf off this send" }));
    await pickMore(
      user,
      shown.getByRole("button", { name: "More" }).closest("section") as HTMLElement,
      "Save draft",
    );
    await waitFor(() =>
      expect(engine.decisions).toContainEqual(
        expect.objectContaining({ decision: "save_draft", edits: { files: [] } }),
      ),
    );
  });

  it("a card shows exactly what would go out, and once its yes goes it retains an action receipt", async () => {
    const { user, engine } = await openApprovals();
    const email = "Email to sam@globex.com: Pricing for Q4";
    expect(
      within(await openCard(user, email)).getByText(/Thursday at 2 works/),
    ).toBeInTheDocument();

    await user.click(within(card(email)).getByRole("button", { name: /^(Send|Book)$/ }));
    await waitFor(() => expect(screen.queryByRole("region", { name: email })).toBeNull());
    act(() => engine.settleCard("card-email", "sent"));

    await waitFor(() =>
      expect(
        within(screen.getByRole("region", { name: "Action updates" })).getByRole("status"),
      ).toHaveTextContent(/^Sent$/),
    );
    expect(screen.queryByRole("region", { name: "Decided" })).toBeNull();
    expect(waiting()).toEqual(["Invite priya@acme.com: Intro call"]);
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-email", decision: "approve", by: "pressed" },
    ]);
  });

  it("shows Sent on Slack receipt rows and adds the book only beside a figure", async () => {
    const decided = Date.now() / 1000;
    const post: ApprovalCard = {
      ...INVITE,
      id: "slack-deals",
      kind: "slack.send",
      status: "sent",
      heading: "Post in #deals",
      summary: "Slack to #deals: Synthetic update",
      calendar: null,
      yes_word: "Send",
      decided_at: decided,
    };
    await openApprovals([
      post,
      {
        ...post,
        id: "slack-pipeline",
        heading: "Post in #pipeline",
        summary: "Slack to #pipeline: Synthetic order",
        decided_at: decided - 60,
        category: "grow",
        value: {
          deal_id: null,
          amount_cents: 1_400_000,
          currency: "USD",
          book: "grow",
          basis: "Your figure",
          how: "The order is worth $14,000.",
          source: "You said",
          by: "rep",
        },
      },
    ]);
    const receipts = within(await screen.findByRole("region", { name: "Action updates" }));
    for (const [name, status] of [
      ["Post in #deals", "Sent"],
      ["Post in #pipeline", "Sent · $14,000 Grow"],
    ]) {
      expect(within(receipts.getByRole("listitem", { name })).getByRole("status").textContent).toBe(
        status,
      );
    }
  });

  it("a card decided somewhere else stops waiting at once; one proposed now joins the top", async () => {
    const { engine } = await openApprovals();
    await screen.findByRole("region", {
      name: "Invite priya@acme.com: Intro call",
    });

    await act(async () => engine.settleCard("card-email", "dismissed"));
    await act(async () =>
      engine.waiting({
        ...EMAIL,
        id: "card-new",
        summary: "Email to dana@umbrella.com: Intro",
        proposed_at: NOW + 60,
      }),
    );

    await waitFor(() =>
      expect(waiting()).toEqual([
        "Email to dana@umbrella.com: Intro",
        "Invite priya@acme.com: Intro call",
      ]),
    );
  });

  it("says when nothing waits for the rep once the last card is decided", async () => {
    const { engine } = await openApprovals([EMAIL]);
    await screen.findByRole("region", { name: /^Email/ });

    await act(async () => engine.settleCard("card-email", "dismissed"));

    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    expect(screen.queryByText(/Atlas will bring the next thing here/)).toBeNull();
    expect(screen.getByRole("button", { name: "“What did you do today?”" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /See all in What Atlas did/ })).toBeInTheDocument();
  });

  it("asks “What did you do today?” in a new chat when the empty screen's door is clicked", async () => {
    const { engine, user } = await openApprovals([]);
    const door = await screen.findByRole("button", { name: "“What did you do today?”" });

    await user.click(door);

    expect((await engine.nextRun()).prompt).toBe("What did you do today?");
    expect(screen.queryByRole("heading", { level: 1, name: "What Atlas did" })).toBeNull();
  });

  it("is in the rail and palette even without a pending decision", async () => {
    const { user } = await openMainWindow();
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(rail).getByRole("button", { name: /^Needs you/ })).toBeInTheDocument();
    await user.keyboard("{Meta>}k{/Meta}");
    const search = await screen.findByRole("dialog", { name: "Search" });
    expect(within(search).getByRole("option", { name: /Needs you/ })).toBeInTheDocument();
  });

  it("shows on Home the first few cards holding Atlas's work up, and opens Needs you from All N in Needs you", async () => {
    const engine = new FakeEngine();
    for (let i = 0; i < 6; i++) {
      const card = {
        ...structuredClone(EMAIL),
        id: `card-${i}`,
        proposed_at: NOW - 600 - i * 60,
        status: "failed" as const,
        problem: "Gmail said the address bounced.",
        stuck: true,
      };
      card.summary = `Email to sam${i}@globex.com: Pricing ${i}`;
      engine.cards.set(card.id, card);
    }
    const { user } = await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: "Stopping Atlas" });
    expect(await within(held).findAllByRole("region", { name: /^Email to sam/ })).toHaveLength(1);
    expect(within(held).getAllByRole("button", { name: /(^|: )Email to sam/ })).toHaveLength(2);
    const more = within(held).getByRole("button", { name: "All 6" });
    await user.click(more);
    expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeInTheDocument();
  });

  it("the Dock's badge counts only what needs the user now: a yes from today doesn't, a stuck card does", async () => {
    const badges: number[] = [];
    const engine = new FakeEngine();
    engine.cards.set(EMAIL.id, structuredClone(EMAIL));
    const { user } = await openMainWindow({
      engine,
      bridge: { dock: { setBadge: (count: number) => badges.push(count) } },
    });
    await railTo(user, /^Needs you/);
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    expect(badges.at(-1)).toBe(0);

    await user.click(within(email).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.decisions.length).toBe(1));
    await act(async () => engine.settleCard(EMAIL.id, "failed", "Gmail said the address bounced."));

    await waitFor(() => expect(badges.at(-1)).toBe(1));
  });

  it("a card that failed with nothing gone never vanishes: it stays as a stuck card, counted so", async () => {
    const { engine, user } = await openApprovals([EMAIL]);
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    await user.click(within(email).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.decisions.length).toBe(1));

    await act(async () => engine.settleCard(EMAIL.id, "failed", "Gmail said the address bounced."));

    const stuck = await screen.findByRole("region", { name: EMAIL.summary });
    expect(stuck).toHaveTextContent(/^Email/);
    expect(stuck).toHaveTextContent("Gmail said the address bounced.");
    expect(within(stuck).getByRole("button", { name: /^(Connect|Reconnect) / })).toBeVisible();
    expect(await moreItems(user, stuck)).toEqual(["Try again"]);
    expect(screen.getByText(/^Atlas is stopped on 1 thing\./)).toBeInTheDocument();
    await railTo(user, "Home");
    expect(
      within(await screen.findByRole("region", { name: "Stopping Atlas" })).getByRole("region", {
        name: EMAIL.summary,
      }),
    ).toHaveTextContent("Gmail said the address bounced.");
  });

  it("Home and Needs you say the same set in the same words: a draft and an invite", async () => {
    const { user } = await openApprovals();
    expect(
      await screen.findByText(/^Atlas is waiting on your yes for 2 things\./),
    ).toBeInTheDocument();
    await railTo(user, "Home");
    expect(
      await screen.findByText(/^Atlas is waiting on your yes for 2 things\./),
    ).toBeInTheDocument();
  });

  it("the open card's keys stay put under the pointer: the first Discard discards it", async () => {
    const { engine, user } = await openApprovals();
    const email = await openCard(user, EMAIL.summary);
    const dismiss = within(email).getByRole("button", { name: "Discard" });

    await user.hover(dismiss);

    expect(email.closest(".dotlight")).not.toBeNull();
    const said = email.querySelector("[data-card-say]");
    expect(said).toHaveTextContent("“Not now”");
    expect(dismiss.parentElement?.parentElement?.contains(said)).toBe(true);
    expect(within(email).getByRole("button", { name: "Discard" })).toBe(dismiss);
    await user.click(dismiss);
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "dismiss", by: "pressed" },
      ]),
    );
  });

  it("a pressed Approve goes at once, with no Undo, though a proposal's press would wait", async () => {
    const { engine, user } = await openApprovals();
    setPressUndoMs(5_000);
    try {
      const email = await openCard(user, EMAIL.summary);
      await user.click(within(email).getByRole("button", { name: /^(Send|Book)$/ }));

      await waitFor(() =>
        expect(engine.decisions).toMatchObject([
          { approval_id: EMAIL.id, decision: "approve", by: "pressed" },
        ]),
      );
      expect(within(email).queryByRole("button", { name: "Undo" })).toBeNull();
    } finally {
      setPressUndoMs(0);
    }
  });

  it("edited in place goes at once with the edits", async () => {
    const { engine, user } = await openApprovals();
    const email = await openCard(user, EMAIL.summary);
    await waitFor(() => expect(email.contains(document.activeElement)).toBe(true));
    await user.click(within(email).getByRole("textbox", { name: "Body" }));
    const body = within(email).getByRole("textbox", { name: "Body" });
    await user.clear(body);
    await user.type(body, "Thursday works.");

    await user.click(within(email).getByRole("button", { name: /^(Send|Book)$/ }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: EMAIL.id,
          decision: "approve",
          by: "pressed",
          edits: { body: "Thursday works." },
        },
      ]),
    );
  });
});

describe("Needs you with its approval list answering after the work list", () => {
  it("says nothing and draws no row until both lists are read, then draws both", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "paused-work",
      {
        title: "Main still red",
        needs_you: true,
        stuck_reason: "Atlas couldn't read why main is failing.",
        stuck_fix: "try_again",
      },
      { status: "waiting", wait_reason: "try-again" },
    );
    engine.cards.set(EMAIL.id, structuredClone(EMAIL));
    const list = engine.handlers["approval.list"];
    const late: (() => void)[] = [];
    engine.handlers["approval.list"] = (params, exchange) =>
      list(params, { ...exchange, answer: (answer) => late.push(() => exchange.answer(answer)) });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const page = await screen.findByRole("main");
    await waitFor(() => expect(late.length).toBeGreaterThan(0));
    await waitFor(() => expect(engine.calls).toContain("execution.list"));
    const cards = screen.getByRole("region", { name: "What needs you" });

    expect(within(cards).queryByText("Main still red")).toBeNull();
    expect(page).not.toHaveTextContent(/Atlas is stopped|waits? for you/);

    await act(async () => {
      for (const answer of late.splice(0)) answer();
    });

    expect(await within(cards).findByText("Main still red")).toBeInTheDocument();
    expect(within(cards).getByRole("button", { name: rowOf(EMAIL.summary) })).toBeVisible();
    expect(page).toHaveTextContent(/Atlas is stopped on 1 thing/);
  });
});

describe("an email's yes", () => {
  it("says Send, never who it reaches, however the people change", async () => {
    const { user, engine } = await openApprovals([{ ...EMAIL, yes_key: "Send to Sam" }]);
    const email = await screen.findByRole("region", { name: EMAIL.summary });
    expect(within(email).getByRole("button", { name: "Send" })).toBeEnabled();
    expect(within(email).queryByRole("button", { name: /Send to/ })).toBeNull();

    expect(within(email).queryByRole("combobox", { name: "Cc" })).toBeNull();
    await user.click(within(email).getByRole("button", { name: "Add Cc" }));
    const cc = within(email).getByRole("combobox", { name: "Cc" });
    await user.type(cc, "priya@globex.com");
    expect(within(email).queryByRole("button", { name: /Send to/ })).toBeNull();
    expect(within(email).getByRole("button", { name: "Send" })).toBeEnabled();

    await user.clear(cc);
    expect(within(email).getByRole("button", { name: "Send" })).toBeEnabled();
    await user.type(within(email).getByRole("combobox", { name: "To" }), ", lee@globex.com");
    await user.click(within(email).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: EMAIL.id,
          decision: "approve",
          by: "pressed",
          edits: { to: ["sam@globex.com", "lee@globex.com"] },
        },
      ]),
    );
  });
});

describe("a card with the user's edits in it", () => {
  afterEach(() => void vi.useRealTimers());

  it("is held as the user's while it has their edits, and let go once they take them back", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine } = await openApprovals();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const email = await openCard(user, EMAIL.summary);
    expect(engine.editing).toEqual([]);

    await user.click(within(email).getByRole("textbox", { name: "Body" }));
    const body = within(email).getByRole("textbox", { name: "Body" });
    await user.type(body, "!");
    await waitFor(() =>
      expect(engine.editing).toEqual([
        { approval_id: EMAIL.id, editor: expect.any(String), editing: true },
      ]),
    );
    const editor = engine.editing[0]?.editor;

    await act(async () => {
      await vi.advanceTimersByTimeAsync(engine.editingHoldSeconds * 1000);
    });
    expect(engine.editing.length).toBeGreaterThan(1);
    expect(engine.editing.every((said) => said.editor === editor && said.editing)).toBe(true);

    await user.type(body, "{Backspace}");
    await waitFor(() =>
      expect(engine.editing.at(-1)).toEqual({
        approval_id: EMAIL.id,
        editor,
        editing: false,
      }),
    );
    const said = engine.editing.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(engine.editingHoldSeconds * 1000);
    });
    expect(engine.editing).toHaveLength(said);
    vi.useRealTimers();
  });

  it("renews its hold more than once before the hold the engine answered could lapse", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { engine } = await openApprovals();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const email = await openCard(user, EMAIL.summary);
    await user.type(within(email).getByRole("textbox", { name: "Body" }), "!");
    await waitFor(() => expect(engine.editing).toHaveLength(1));

    await wait(engine.editingHoldSeconds * 1000 - 1_000);

    expect(engine.editing.filter((said) => said.editing).length).toBeGreaterThanOrEqual(3);
  });
});

describe("an email's words being written", () => {
  it("stay as written until a key pressed meanwhile has taken its click, then show as they'll arrive", async () => {
    const { user } = await openApprovals();
    const email = await openCard(user, EMAIL.summary);
    await user.click(within(email).getByRole("textbox", { name: "Body" }));
    const writing = () => email.querySelector("textarea[aria-label='Body']") !== null;
    expect(writing()).toBe(true);
    const key = within(email).getByRole("button", { name: "Add Cc" });
    let writingAtClick: boolean | null = null;
    key.addEventListener("click", () => {
      writingAtClick = writing();
    });

    await user.click(key);

    expect(writingAtClick).toBe(true);
    await waitFor(() => expect(writing()).toBe(false));
  });
});

describe("a spoken yes while the rep edits", () => {
  it("waits for their edits rather than sending the card as it was", async () => {
    const { user, engine } = await openApprovals();
    const email = await openCard(user, EMAIL.summary);
    await user.click(within(email).getByRole("textbox", { name: "Body" }));
    await user.type(within(email).getByRole("textbox", { name: "Body" }), " Thanks.");

    await said(EMAIL.id, "approve", "send it");

    expect(within(email).getByRole("status")).toHaveTextContent("Finish your edits first");
    expect(engine.decisions).toHaveLength(0);
    act(() => undoHeard(EMAIL.id));
  });
});

describe("⌘K with drafts waiting", () => {
  it("leads with Needs you and how many wait, before anything is typed", async () => {
    const engine = new FakeEngine();
    for (const card of [INVITE, EMAIL]) engine.cards.set(card.id, structuredClone(card));
    const { user } = await openMainWindow({ engine });
    await screen.findByRole("button", { name: /^Needs you/ });
    await user.keyboard("{Meta>}k{/Meta}");
    const results = within(screen.getByRole("dialog", { name: "Search" })).getByRole("listbox", {
      name: "Results",
    });
    const [first] = await within(results).findAllByRole("option");
    expect(first).toHaveTextContent("Needs you · 2");
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeInTheDocument();
  });
});

describe("deciding by voice on Approvals", () => {
  it("a spoken approve sends an everyday card once its Undo runs out, as spoken", async () => {
    const { engine, user } = await openApprovals();
    await openCard(user, EMAIL.summary);

    said(EMAIL.id, "approve", "send it");

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: EMAIL.id, decision: "approve", by: "spoken" },
      ]),
    );
  });

  it("a spoken approve on a click-only card says it needs a click and sends nothing; a click still sends it", async () => {
    const { engine, user } = await openApprovals([TO_THE_LIST]);
    const shown = await screen.findByRole("region", {
      name: TO_THE_LIST.summary,
    });

    said(TO_THE_LIST.id, "approve", "approve");

    expect(await within(shown).findByText("This one needs a click.")).toBeInTheDocument();
    await act(async () => new Promise((done) => setTimeout(done, 50)));
    expect(engine.decisions).toMatchObject([]);
    expect(engine.cards.get(TO_THE_LIST.id)?.status).toBe("pending");

    await user.click(within(shown).getByRole("button", { name: /^Send$/ }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: TO_THE_LIST.id, decision: "approve", by: "pressed" },
      ]),
    );
  });

  it("\u201cnot now\u201d still sets a click-only card aside by voice", async () => {
    const { engine } = await openApprovals([TO_THE_LIST]);
    await screen.findByRole("region", { name: TO_THE_LIST.summary });

    said(TO_THE_LIST.id, "not_now", "not now");

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: TO_THE_LIST.id, decision: "not_now", by: "spoken" },
      ]),
    );
  });

  it("the lit click-only card never offers \u201cApprove\u201d as something to say", async () => {
    await openApprovals([TO_THE_LIST]);
    const shown = await screen.findByRole("region", {
      name: TO_THE_LIST.summary,
    });

    expect(shown.closest(".dotlight")).not.toBeNull();
    expect(within(shown).queryByText("“Approve”")).toBeNull();
  });

  it("the capsule's Open in Needs you opens the page with that card lit", async () => {
    const engine = new FakeEngine();
    for (const each of [INVITE, EMAIL, TO_THE_LIST])
      engine.cards.set(each.id, structuredClone(each));
    let destination: MainWindowPage | null = {
      section: "approvals",
      card: TO_THE_LIST.id,
    };
    await openMainWindow({
      engine,
      bridge: {
        mainWindow: {
          isFullScreen: async () => false,
          onFullScreen: () => () => undefined,
          isShown: async () => true,
          onShown: () => () => undefined,
          takeNavigation: async () => {
            const page = destination;
            destination = null;
            return page;
          },
          onNavigate: () => () => undefined,
        },
      },
    });

    expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeInTheDocument();
    const lit = await screen.findByRole("region", {
      name: TO_THE_LIST.summary,
    });
    expect(lit.closest(".dotlight")).not.toBeNull();
    expect(screen.getByRole("button", { name: rowOf(INVITE.summary) })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: INVITE.summary })).toBeNull();
  });
});

describe("Show me the next one, from what is open", () => {
  it("with a question open, the first press opens the newest draft, never the one after it", async () => {
    const engine = new FakeEngine();
    for (const each of [INVITE, EMAIL]) engine.cards.set(each.id, structuredClone(each));
    atlasWork(
      engine,
      "asks",
      { title: "Weekly prospects", needs_you: true },
      { status: "waiting", wait_reason: "answer" },
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q",
        questions: [
          {
            question: "Which region?",
            options: ["Europe"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    expect(await screen.findByRole("region", { name: "Which region?" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "“Show me the next one”" }));
    expect(await screen.findByRole("region", { name: INVITE.summary })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "“Show me the next one”" }));
    expect(await screen.findByRole("region", { name: EMAIL.summary })).toBeVisible();
  });
});

describe("the keyboard on Needs you (Apple HIG)", () => {
  it("a line opened from the keyboard hands focus to its card", async () => {
    const { user } = await openApprovals();
    await screen.findByRole("region", { name: INVITE.summary });
    screen.getByRole("button", { name: rowOf(EMAIL.summary) }).focus();

    await user.keyboard("{Enter}");

    const email = await screen.findByRole("region", { name: EMAIL.summary });
    await waitFor(() => expect(email.contains(document.activeElement)).toBe(true));
  });
});

describe("the day a card was drafted", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("moves a card drafted today to Whenever once midnight passes, the page left open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 9, 14, 23, 59, 30));
    const drafted = new Date(2026, 9, 14, 23, 40).getTime() / 1000;
    await openApprovals([{ ...EMAIL, proposed_at: drafted }]);
    const group = (label: string) => screen.queryByRole("region", { name: label });
    expect(within(group("Today") as HTMLElement).getByText(EMAIL.summary)).toBeInTheDocument();

    await wait(60_000);

    expect(group("Today")).toBeNull();
    expect(within(group("Whenever") as HTMLElement).getByText(EMAIL.summary)).toBeInTheDocument();
  });
});
