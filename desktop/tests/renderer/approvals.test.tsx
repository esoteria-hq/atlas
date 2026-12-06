// Approval cards in the chat: the whole email inside Atlas's reply, edited in place, its yes and
// Discard; once decided the card stays in the reply as its settled line, opening to the card with
// no keys and no status line, however it went.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { ANY_STEP } from "./fake-run";
import type { FakeRun } from "./fake-run";
import { engineDoes, openSessionPage, openSettled } from "./open-session";
import { cardOf } from "./open-main-window";

const EMAIL: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to priya@acme.com: Contract",
  heading: "Send Priya the contract",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["priya@acme.com"],
    cc: ["raj@acme.com"],
    bcc: [],
    subject: "Contract",
    body: "Hi Priya,\n\nThursday works.",
    thread_id: null,
    attached: [{ name: "Acme proposal.pdf", size: 248_000, source: "file" }],
    replying_to: null,
  },
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: null,
  text_message: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const INVITE: ApprovalCard = {
  ...EMAIL,
  id: "card-2",
  kind: "calendar.change",
  summary: "Invite priya@acme.com: Acme pricing, Tue Oct 13, 3:00 PM",
  heading: "",
  yes_word: "Book",
  email: null,
  calendar: {
    action: "create",
    title: "Acme pricing",
    start: "2026-10-13T15:00:00-04:00",
    end: "2026-10-13T15:30:00-04:00",
    attendees: ["priya@acme.com"],
    location: "",
    description: "",
    response: null,
  },
};

const TASK: ApprovalCard = {
  ...EMAIL,
  id: "card-3",
  kind: "google.request",
  summary: "Add a task: Call Priya",
  heading: "",
  yes_word: "Run",
  email: null,
  request: {
    app: "Google",
    method_id: "tasks.tasks.insert",
    http_method: "POST",
    url: "https://tasks.googleapis.com/tasks/v1/lists/@default/tasks",
    body: '{\n  "title": "Call Priya"\n}',
  },
};

const INMAIL: ApprovalCard = {
  ...EMAIL,
  id: "card-4",
  kind: "browser.send",
  account: "www.linkedin.com",
  summary: "LinkedIn message to Priya Rao",
  heading: "LinkedIn message to Priya Rao",
  email: null,
  browser: {
    url: "https://www.linkedin.com/sales/inbox/compose",
    site: "LinkedIn",
    title: "Message Priya Rao",
    button: "Send",
    fields: [
      { label: "Subject", value: "Q3 numbers" },
      { label: "Message", value: "Hi Priya,\nthe numbers are in." },
    ],
  },
};

const card = () =>
  screen.getByRole("region", { name: cardOf("Email to priya@acme.com: Contract") });

/** The rep asks, and Atlas's run proposes `proposed` after its DraftExternalMessage step. */
async function proposed(engine: FakeEngine, proposed: ApprovalCard = EMAIL) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Email Priya{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete(
      "call-1",
      "DraftExternalMessage",
      true,
      "Proposed: waiting for the rep's approval.",
    );
    // A chat's card, as the engine places it (no Not now, and a chat card's keys).
    run.proposeCard("call-1", { ...proposed, place: "chat", session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("approval cards", () => {
  it("show the whole email Atlas wrote inside its reply", async () => {
    await proposed(new FakeEngine());

    const shown = card();
    // What it is about heads the card, its subject a field; with one account to send from, the
    // card doesn't name it.
    expect(within(shown).getByRole("heading", { name: "Send Priya the contract" })).toBeVisible();
    expect(shown).not.toHaveTextContent("rowan@example.com");
    // Its fields are inputs while it waits (a draft edited in place).
    expect(within(shown).getByRole("combobox", { name: "To" })).toHaveValue("priya@acme.com");
    expect(within(shown).getByRole("combobox", { name: "Cc" })).toHaveValue("raj@acme.com");
    expect(within(shown).getByRole("textbox", { name: "Subject" })).toHaveValue("Contract");
    expect(within(shown).getByRole("list", { name: "Attached" })).toHaveTextContent(
      "Acme proposal.pdf",
    );
    expect(within(shown).getByRole("textbox", { name: "Body" })).toHaveTextContent(
      "Thursday works.",
    );
    for (const name of [/^(Send|Book|Run)$/, "Discard"])
      expect(within(shown).getByRole("button", { name })).toBeEnabled();
    expect(within(shown).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("the email waits for Send on its inline card, says Sending… while it goes, then stays in the reply with a compact outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    expect(engine.decisions).toMatchObject([]);
    const reply = card().closest("article[data-role='atlas']") as HTMLElement;
    expect(within(reply).getAllByRole("region")).toHaveLength(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(within(card()).queryByRole("button", { name: "Apply" })).not.toBeInTheDocument();
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed" },
      ]),
    );
    expect(within(card()).queryByRole("button", { name: /^(Send|Book|Run)$/ })).toBeNull();
    expect(card()).toHaveTextContent("Sending…");
    await engineDoes(() => engine.settleCard("card-1", "sent"));
    expect(card()).not.toHaveTextContent(/Sending…|Sent\.|Done\./);
  });

  it("its fields are changed in place, and Send sends only what they changed", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    const subject = within(card()).getByRole("textbox", { name: "Subject" });
    await user.clear(subject);
    await user.type(subject, "Signed contract");
    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    const body = within(card()).getByRole("textbox", { name: "Body" });
    await user.clear(body);
    await user.type(body, "Done.");
    expect(engine.decisions).toMatchObject([]);
    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-1",
          decision: "approve",
          by: "pressed",
          edits: { subject: "Signed contract", body: "Done." },
        },
      ]),
    );
    await waitFor(() => expect(card()).toHaveTextContent("Subject Signed contract"));
  });

  it("Ctrl+Enter in any of its fields sends it as it stands", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.type(within(card()).getByRole("textbox", { name: "Subject" }), ", signed");
    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    await user.keyboard("{Control>}{Enter}{/Control}");

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { decision: "approve", edits: { subject: `${EMAIL.email?.subject}, signed` } },
      ]),
    );
  });

  it("names the account it goes from when the rep has more than one", async () => {
    await proposed(new FakeEngine(), { ...EMAIL, acts_from: "rowan@example.com" });

    expect(card()).toHaveTextContent("From rowan@example.com");
  });

  it("Discard drops the card's keys without sending and keeps its outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Discard" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "dismiss", by: "pressed" },
      ]),
    );
    await waitFor(() =>
      expect(within(card()).queryByRole("button", { name: "Discard" })).toBeNull(),
    );
    expect(card()).not.toHaveTextContent("Dismissed.");
  });

  it("a send that failed with nothing gone stays in the reply as a stuck card: why, Try again, Discard", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await engineDoes(() =>
      engine.settleCard("card-1", "failed", "Google answered with an error (500)."),
    );

    expect(await within(card()).findByText("Google answered with an error (500).")).toBeVisible();
    expect(within(card()).getByText("Didn't send")).toBeVisible();
    // It names its app and kind as it did while it waited.
    expect(card()).toHaveTextContent(/^Email/);
    await user.click(within(card()).getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(engine.decisions.at(-1)).toMatchObject({
        approval_id: "card-1",
        decision: "try_again",
        by: "pressed",
      }),
    );
    await engineDoes(() => engine.settleCard("card-1", "failed", "Google still says no."));
    await user.click(await within(card()).findByRole("button", { name: "Discard" }));
    await waitFor(() =>
      expect(within(card()).queryByRole("button", { name: "Try again" })).toBeNull(),
    );
    expect(engine.decisions.at(-1)?.decision).toBe("dismiss");
  });

  it("a send Atlas couldn't confirm says so and leaves nothing to press", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await engineDoes(() =>
      engine.settleCard(
        "card-1",
        "unknown",
        "Atlas can't tell whether it went: check your Sent folder.",
      ),
    );

    expect(card()).toHaveTextContent("Atlas can't tell whether it went: check your Sent folder.");
    // Only the file it carries still opens; nothing decides it again.
    expect(
      within(card())
        .queryAllByRole("button")
        .map((button) => button.getAttribute("aria-label")),
    ).toEqual(["Open Acme proposal.pdf"]);
  });

  it("a decision the engine refuses says why, and the card can be decided again", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    engine.decisionRefusal = "Atlas isn't connected right now.";

    await user.click(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await waitFor(() =>
      expect(within(card()).getByRole("alert")).toHaveTextContent(
        "Atlas couldn't do that. Atlas isn't connected right now.",
      ),
    );
    expect(within(card()).getByRole("button", { name: /^(Send|Book|Run)$/ })).toBeEnabled();
  });

  it("a card decided on another computer changes here too", async () => {
    const engine = new FakeEngine();
    await proposed(engine);

    await engineDoes(() => engine.settleCard("card-1", "dismissed"));

    expect(within(card()).queryByRole("button", { name: /^(Send|Book|Run)$/ })).toBeNull();
    expect(card()).not.toHaveTextContent("Dismissed.");
    expect(within(card()).getByRole("status")).toHaveTextContent(`Withdrawn${EMAIL.summary}`);
  });

  it("a calendar card shows the meeting and who would be told", async () => {
    await proposed(new FakeEngine(), INVITE);

    const shown = screen.getByRole("region", { name: cardOf(INVITE.summary) });
    // The heading says it is a new meeting; the body doesn't say it again.
    expect(shown).not.toHaveTextContent("New meeting");
    expect(shown).toHaveTextContent("Acme pricing");
    expect(shown).toHaveTextContent("Guests priya@acme.com");
    for (const name of [/^(Send|Book|Run)$/, "Discard"])
      expect(within(shown).getByRole("button", { name })).toBeEnabled();
    expect(within(shown).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("a calendar card never says Done once the change is made", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, INVITE);
    const shown = () => screen.getByRole("region", { name: cardOf(INVITE.summary) });

    await user.click(within(shown()).getByRole("button", { name: /^(Send|Book|Run)$/ }));
    await engineDoes(() => engine.settleCard("card-2", "sent"));

    expect(within(shown()).queryByRole("button", { name: "Book" })).toBeNull();
    expect(shown()).not.toHaveTextContent("Done.");
  });

  it("the rep can retitle a meeting before approving, and only that is sent", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, INVITE);
    const shown = () => screen.getByRole("region", { name: cardOf(INVITE.summary) });

    // A click on the card's words opens its editor.
    await user.click(within(shown()).getByText("priya@acme.com"));
    const title = within(shown()).getByRole("textbox", { name: "Title" });
    await user.clear(title);
    await user.type(title, "Acme pricing review");
    await user.click(within(shown()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-2",
          decision: "approve",
          by: "pressed",
          edits: { title: "Acme pricing review" },
        },
      ]),
    );
  });

  it("an any-product card says what will change, with the exact request a tap away", async () => {
    const { user } = await proposed(new FakeEngine(), TASK);
    const shown = () => screen.getByRole("region", { name: cardOf(TASK.summary) });

    expect(shown()).toHaveTextContent("Add a task: Call Priya");
    expect(within(shown()).queryByRole("button", { name: "Edit" })).toBeNull();
    await user.click(within(shown()).getByText("Details"));

    expect(shown()).toHaveTextContent(
      "POST https://tasks.googleapis.com/tasks/v1/lists/@default/tasks",
    );
    expect(shown()).toHaveTextContent('"title": "Call Priya"');
  });

  it("a stored session shows each decided card with no keys and no status line", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "Email Priya"],
      [
        "atlas",
        "It's waiting for your approval.",
        [
          {
            kind: "tool",
            tool_call_id: "call-1",
            name: "DraftExternalMessage",
            arguments: {},
            ...ANY_STEP,
            ok: true,
            summary: "Proposed.",
          },
          {
            kind: "approval",
            card: { ...EMAIL, session_id: "acme", status: "sent", edited: true },
          },
          { kind: "text", text: "It's waiting for your approval." },
        ],
      ],
    ]);
    const { user } = await openSessionPage(engine);

    await user.click(await screen.findByRole("button", { name: "Email Priya" }));

    await waitFor(() => expect(within(card()).getByRole("status")).toHaveTextContent("Sent"));
    await openSettled(card());
    expect(card()).toHaveTextContent(/Thursday works\./);
    expect(within(card()).queryByRole("button", { name: /^(Send|Book|Run)$/ })).toBeNull();
    expect(card()).not.toHaveTextContent("Sent, after your edits.");
  });
});

describe("a send on a website", () => {
  const inmail = () =>
    screen.getByRole("region", { name: cardOf("LinkedIn message to Priya Rao") });

  it("is named by its site and says what it sends, never just 'a website'", async () => {
    await proposed(new FakeEngine(), INMAIL);

    const head = within(inmail()).getByRole("banner");
    expect(head).toHaveTextContent("LinkedIn");
    expect(within(head).getByRole("heading")).toHaveTextContent("LinkedIn message to Priya Rao");
    expect(inmail()).not.toHaveTextContent(/website/i);
  });

  it("shows its words, the button and the picture Atlas took, the page named once by its title", async () => {
    const engine = new FakeEngine();
    engine.pictures.set("card-4", "cGljdHVyZQ==");
    await proposed(engine, INMAIL);

    const shown = inmail();
    expect(shown).not.toHaveTextContent("Page Message Priya Rao");
    expect(within(shown).getByRole("button", { name: "Send" })).toBeInTheDocument();
    expect(shown).toHaveTextContent("Subject Q3 numbers");
    expect(within(shown).getByText(/the numbers are in\./)).toBeInTheDocument();
    const picture = await within(shown).findByRole("img", { name: "The page Atlas filled" });
    expect(picture).toHaveAttribute("src", "data:image/jpeg;base64,cGljdHVyZQ==");
    expect(within(shown).getByRole("button", { name: /^(Send|Book|Run)$/ })).toBeEnabled();
    expect(within(shown).getByRole("button", { name: "Discard" })).toBeEnabled();
  });

  it("a click on its words lets the user reword a field, and Send sends only the words they changed", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, INMAIL);

    await user.click(within(inmail()).getByText("Q3 numbers"));
    const message = within(inmail()).getByRole("textbox", { name: "Message" });
    await user.clear(message);
    await user.type(message, "Hi Priya, numbers attached.");
    await user.click(within(inmail()).getByRole("button", { name: /^(Send|Book|Run)$/ }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-4",
          decision: "approve",
          by: "pressed",
          edits: { fields: { Message: "Hi Priya, numbers attached." } },
        },
      ]),
    );
    await waitFor(() => expect(inmail()).toHaveTextContent("Message Hi Priya, numbers attached."));
  });

  it.each([
    ["a meeting", INVITE, ["Discard", "Book"]],
    ["a website's page", INMAIL, ["Discard", "Send it myself", "Send"]],
  ])("in a chat, %s keeps its own yes rightmost, Discard first", async (_, given, keys) => {
    await proposed(new FakeEngine(), { ...given, place: "chat" });

    const shown = screen.getByRole("region", { name: cardOf(given.summary) });
    const pressed = within(shown)
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(pressed.slice(-keys.length)).toEqual(keys);
    expect(pressed).not.toContain("Not now");
  });

  it("Send it myself sets the card aside and opens the Screen with the rep in control", async () => {
    const engine = new FakeEngine();
    const { user, run } = await proposed(engine, INMAIL);

    await user.click(within(inmail()).getByRole("button", { name: "Send it myself" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-4", decision: "do_it_myself", by: "pressed" },
      ]),
    );
    await waitFor(() =>
      expect(within(inmail()).queryByRole("button", { name: "Send it myself" })).toBeNull(),
    );
    expect(inmail()).not.toHaveTextContent("You're sending it yourself");
    expect(screen.getByRole("complementary", { name: "Screen" })).toBeInTheDocument();
    // Handing back after sending carries Atlas on.
    await waitFor(() =>
      expect(engine.screenControl).toEqual([{ asked: "take_over", session: run.sessionId }]),
    );
  });

  it("shows the card without a picture when the engine has none", async () => {
    await proposed(new FakeEngine(), INMAIL);

    await waitFor(() => expect(inmail()).toHaveTextContent("Subject Q3 numbers"));
    expect(within(inmail()).queryByRole("img")).toBeNull();
  });
});
