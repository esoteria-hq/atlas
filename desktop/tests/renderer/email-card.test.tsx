// An email card shows the email as it will arrive: its marks, short links, the email it answers,
// its files.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, EmailDraft, EmailReplyingTo } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import type { FakeRun } from "./fake-run";
import { openMainWindow, pickMore } from "./open-main-window";
import { engineDoes, messageBox, openSettled } from "./open-session";

const REPLYING: EmailReplyingTo = {
  sender: "Priya Shah <priya@acme.com>",
  date: "Mon, 13 Oct 2026 15:02:00 -0700",
  subject: "Pilot",
  preview: "Could you send the proposal again before Thursday?",
};

const DRAFT: EmailDraft = {
  to: ["priya@acme.com"],
  cc: [],
  bcc: [],
  subject: "Re: Pilot",
  body:
    "Hi Priya,\n\n**Next steps**\n- Sign the order form\n- Book kickoff\n\n" +
    "The guide: https://www.northwind.io/resources/guides/getting-started-with-the-pilot-programme?utm=mail" +
    " and [our pricing](https://northwind.io/pricing).",
  thread_id: "thread-1",
  attached: [
    { name: "Acme proposal.pdf", size: 248 * 1024, source: "email" },
    { name: "Signed order.docx", size: null, source: "file" },
  ],
  replying_to: REPLYING,
};

const REPLY: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to priya@acme.com: Re: Pilot",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: DRAFT,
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

const card = () => screen.getByRole("region", { name: "Email to priya@acme.com: Re: Pilot" });
const pane = () => screen.getByRole("complementary", { name: "Preview" });

async function proposed(engine: FakeEngine, proposing: ApprovalCard = REPLY) {
  const opened = await openMainWindow({ engine });
  await opened.user.type(messageBox(), "Answer Priya{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete(
      "call-1",
      "DraftExternalMessage",
      true,
      "Proposed: waiting for the rep's approval.",
    );
    run.proposeCard("call-1", { ...proposing, id: "card-1", session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return opened;
}

describe("an email card", () => {
  it("while it waits, draws the email's marks, and shows a long link short, opening in the browser", async () => {
    await proposed(new FakeEngine());

    const shown = card();
    expect(within(shown).getByText("Next steps").tagName).toBe("STRONG");
    const steps = within(shown)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(steps).toEqual(expect.arrayContaining(["Sign the order form", "Book kickoff"]));
    const guide = within(shown).getByRole("link", { name: /^northwind\.io\/resources\// });
    expect(guide.textContent).toMatch(/…$/);
    expect(guide).toHaveAttribute(
      "href",
      "https://www.northwind.io/resources/guides/getting-started-with-the-pilot-programme?utm=mail",
    );
    expect(guide).toHaveAttribute("target", "_blank");
    expect(guide).toHaveAttribute("title", guide.getAttribute("href"));
    expect(within(shown).getByRole("link", { name: "our pricing" })).toHaveAttribute(
      "href",
      "https://northwind.io/pricing",
    );
    expect(shown).not.toHaveTextContent("**");
  });

  it("a reply shows who it answers, and their whole email in the card, pictures on ask", async () => {
    const engine = new FakeEngine();
    engine.originals.set("card-1", {
      sender: "Priya Shah <priya@acme.com>",
      to: "rowan@example.com",
      cc: "",
      date: "Mon, 13 Oct 2026 15:02:00 -0700",
      subject: "Pilot",
      page: "<p>Could you send the proposal again?</p><img src='PICTURE'>QUOTED On Mon, Dana wrote",
      pictures_left_out: 1,
      has_quoted: true,
      lines: 3,
    });
    const { user, computer } = await proposed(engine);

    const answering = within(card()).getByRole("region", { name: "Replying to" });
    expect(answering).toHaveTextContent("Replying to Priya Shah <priya@acme.com>");
    expect(answering).toHaveTextContent("Could you send the proposal again before Thursday?");

    await user.click(within(answering).getByRole("button", { name: "Show their email" }));
    const frame = await within(answering).findByTitle("Pilot");
    expect(frame.tagName).toBe("IFRAME");
    expect(frame).toHaveAttribute("sandbox", "allow-popups");
    expect(computer.sealedPages).toEqual([
      "<p>Could you send the proposal again?</p><img src='PICTURE'>",
    ]);
    await user.click(
      within(answering).getByRole("button", { name: "Show the earlier emails in it" }),
    );
    await waitFor(() => expect(computer.sealedPages.at(-1)).toContain("QUOTED On Mon"));
    expect(answering).not.toHaveTextContent("before Thursday?");
    expect(screen.queryByRole("complementary", { name: "Preview" })).toBeNull();
    expect(answering).toHaveTextContent("1 picture is hidden.");

    await user.click(within(answering).getByRole("button", { name: "Show pictures" }));
    await waitFor(() => expect(computer.sealedPages.at(-1)).toContain("SHOWN-PICTURE"));
    expect(within(answering).queryByRole("button", { name: "Show pictures" })).toBeNull();

    await user.click(within(answering).getByRole("button", { name: "Hide their email" }));
    expect(within(answering).queryByTitle("Pilot")).toBeNull();
    expect(answering).toHaveTextContent("before Thursday?");

    const served = computer.sealedPages.length;
    await user.click(within(answering).getByRole("button", { name: "Show their email" }));
    expect(await within(answering).findByTitle("Pilot")).toHaveAttribute(
      "src",
      `atlas-page://page-${served + 1}/`,
    );
  });

  it("a reply in a longer thread shows it all, oldest first, the email it answers open", async () => {
    const engine = new FakeEngine();
    const message = (id: string, sender: string, preview: string, mine = false, draft = false) => ({
      message_id: id,
      sender,
      date: "Mon, 13 Oct 2026 15:02:00 -0700",
      preview,
      mine,
      draft,
    });
    engine.threads.set("card-1", [
      message("m1", "Priya Shah <priya@acme.com>", "Is the pilot still on?"),
      message("m2", "Rowan <rowan@example.com>", "Yes, plan attached.", true),
      message("m3", "Priya Shah <priya@acme.com>", "Could you send the proposal again?"),
      message("m4", "Rowan <rowan@example.com>", "Here it is again.", true, true),
    ]);
    const whole = (page: string) => ({
      sender: "Priya Shah <priya@acme.com>",
      to: "rowan@example.com",
      cc: "",
      date: "Mon, 13 Oct 2026 15:02:00 -0700",
      subject: "Pilot",
      page,
      pictures_left_out: 0,
      has_quoted: false,
      lines: 2,
    });
    engine.originals.set("card-1:m3", whole("<p>the newest</p>"));
    engine.originals.set("card-1:m1", whole("<p>the first</p>"));
    const { user, computer } = await proposed(engine, {
      ...REPLY,
      email: { ...DRAFT, replying_to: { ...REPLYING, messages: 4 } },
    });

    const answering = within(card()).getByRole("region", { name: "Replying to" });
    await user.click(within(answering).getByRole("button", { name: "Show the thread · 4 emails" }));

    const thread = await within(answering).findByRole("list", { name: "The thread" });
    const rows = within(thread).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining("Priya ShahIs the pilot still on?"),
      expect.stringContaining("YouYes, plan attached."),
      expect.stringMatching(/^Priya Shah/),
      expect.stringContaining("Your unsent draftHere it is again."),
    ]);
    await waitFor(() => expect(computer.sealedPages).toEqual(["<p>the newest</p>"]));
    await user.click(within(thread).getByRole("button", { name: /^Priya Shah/, expanded: false }));
    await waitFor(() => expect(computer.sealedPages.at(-1)).toBe("<p>the first</p>"));
    expect(within(answering).getByRole("button", { name: "Hide the thread" })).toBeVisible();
  });

  it("their email that can't be read says why, in the card", async () => {
    const { user } = await proposed(new FakeEngine());

    await user.click(within(card()).getByRole("button", { name: "Show their email" }));

    expect(await within(card()).findByRole("alert")).toHaveTextContent(
      "Atlas couldn't open their email. That card isn't a reply.",
    );
  });

  it("a follow-up on the user's own email says so, never that it replies to their own address", async () => {
    const engine = new FakeEngine();
    engine.originals.set("card-1", {
      sender: "rowan@example.com",
      to: "Priya Shah <priya@acme.com>",
      cc: "",
      date: "Mon, 13 Oct 2026 15:02:00 -0700",
      subject: "Acme renewal quote",
      page: "<p>Here is the quote.</p>",
      pictures_left_out: 0,
      has_quoted: false,
      lines: 1,
    });
    const own: EmailReplyingTo = {
      sender: "rowan@example.com",
      date: "Mon, 13 Oct 2026 15:02:00 -0700",
      subject: "Acme renewal quote",
      preview: "Here is the quote.",
      mine: true,
    };
    const { user } = await proposed(engine, { ...REPLY, email: { ...DRAFT, replying_to: own } });

    const following = within(card()).getByRole("region", { name: "Following up on" });
    expect(following).toHaveTextContent("Following up on your email");
    expect(following).not.toHaveTextContent("rowan@example.com");
    expect(within(card()).queryByRole("region", { name: "Replying to" })).toBeNull();

    await user.click(within(following).getByRole("button", { name: "Show your email" }));
    expect(await within(following).findByTitle("Acme renewal quote")).toBeVisible();
    expect(within(following).getByRole("button", { name: "Hide your email" })).toBeVisible();
  });

  it("shows the rep's signature under the words, and a heading or italics without symbols", async () => {
    const email = {
      ...DRAFT,
      body: "### Next steps\n\nIt's *really* close.\n\nBest,\nRowan",
      signature: "Rowan Holland\nFounder, Esoteria",
    };
    await proposed(new FakeEngine(), { ...REPLY, email });

    const shown = card();
    expect(within(shown).getByText("Next steps").tagName).toBe("STRONG");
    expect(within(shown).getByText("really").tagName).toBe("EM");
    expect(shown).not.toHaveTextContent("#");
    expect(shown).not.toHaveTextContent("*");
    expect(within(shown).getByLabelText("Your signature")).toHaveTextContent(
      "Rowan Holland Founder, Esoteria",
    );
  });

  it("shows a campaign email's footer after the signature, as it will arrive", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      email: {
        ...DRAFT,
        body: "Hi Priya,\n\nBest,\nRowan",
        signature: "Rowan Holland",
        footer: 'Acme Inc · 1 Main St\nNot interested? Reply "stop" and I won\'t email again.',
      },
    });

    const footer = within(card()).getByLabelText("Every email ends with");
    expect(footer).toHaveTextContent(
      'Acme Inc · 1 Main St Not interested? Reply "stop" and I won\'t email again.',
    );
    expect(within(card()).getByLabelText("Your signature")).toHaveTextContent("Rowan Holland");
  });

  it("each file it carries is a chip with its size, and one the pane can show opens there", async () => {
    const engine = new FakeEngine();
    engine.cardFiles.set("card-1:0", "%PDF-1.7 proposal");
    const { user } = await proposed(engine);

    const chips = within(card()).getByRole("list", { name: "Attached" });
    expect(chips).toHaveTextContent("Acme proposal.pdf");
    expect(chips).toHaveTextContent("248 KB");
    expect(chips).toHaveTextContent("Signed order.docxFrom your files");

    await user.click(within(chips).getByRole("button", { name: "Open Acme proposal.pdf" }));
    expect(await within(pane()).findByText("Acme proposal.pdf")).toBeInTheDocument();
    expect(within(pane()).getByRole("button", { name: "Download" })).toBeInTheDocument();
    expect(within(chips).getByRole("button", { name: "Hide Acme proposal.pdf" })).toBeVisible();
  });

  it("a Word file or a workbook it carries opens with the words or sheets Atlas reads", async () => {
    const engine = new FakeEngine();
    engine.cardWords.set("card-1:1", "# Order form\n\nSigned by Priya.");
    engine.cardSheets.set("card-1:2", [
      { name: "Pipeline", rows: [["Deal", "Amount"]], truncated: false },
    ]);
    const { user } = await proposed(engine, {
      ...REPLY,
      email: {
        ...DRAFT,
        attached: [
          ...(DRAFT.attached ?? []),
          { name: "Pipeline.xlsx", size: 9_000, source: "message_file" },
        ],
      },
    });

    const chips = within(card()).getByRole("list", { name: "Attached" });
    await user.click(within(chips).getByRole("button", { name: "Open Signed order.docx" }));
    expect(await within(pane()).findByRole("heading", { name: "Order form" })).toBeInTheDocument();
    expect(within(pane()).getByRole("button", { name: "Download" })).toBeInTheDocument();

    await user.click(within(chips).getByRole("button", { name: "Open Pipeline.xlsx" }));
    expect(await within(pane()).findByRole("table", { name: "Pipeline" })).toHaveTextContent(
      "DealAmount",
    );
  });

  it("sent after the rep's edits, it shows what they changed on a tap", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...REPLY,
      status: "sent",
      edited: true,
      email: { ...DRAFT, subject: "Re: Pilot, signed", body: "Hi Priya,\n\nSigned." },
      email_before: DRAFT,
    });

    await openSettled(card());
    expect(card()).not.toHaveTextContent(/after your edits|Sent\./);
    const changed = within(card()).getByRole("region", { name: "What you changed" });
    expect(changed).toHaveTextContent("See what changed");
    expect(changed).not.toHaveTextContent("As Atlas wrote it");

    await user.click(within(changed).getByRole("button", { name: "See what changed" }));
    expect(changed).toHaveTextContent("As Atlas wrote it");
    expect(changed).toHaveTextContent("Subject Re: Pilot");
    expect(changed).toHaveTextContent("Sign the order form");
  });

  it("a card still waiting doesn't offer what changed", async () => {
    await proposed(new FakeEngine(), { ...REPLY, edited: true, email_before: DRAFT });

    expect(within(card()).queryByRole("region", { name: "What you changed" })).toBeNull();
  });

  it("editing a reply leaves its subject alone, so it stays in its thread", async () => {
    await proposed(new FakeEngine());

    expect(within(card()).queryByRole("textbox", { name: "Subject" })).toBeNull();
    expect(card()).toHaveTextContent("Subject Re: Pilot");
    expect(within(card()).getByRole("textbox", { name: "Body" })).toBeInTheDocument();
  });

  it("is edited in place while it waits, its signature under the words, with no Edit key", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      email: { ...DRAFT, thread_id: null, signature: "Rowan Holland" },
    });

    expect(within(card()).getByRole("combobox", { name: "To" })).toHaveValue("priya@acme.com");
    expect(within(card()).queryByRole("combobox", { name: "Cc" })).toBeNull();
    expect(within(card()).getByRole("button", { name: "Add Cc" })).toBeVisible();
    expect(within(card()).getByRole("textbox", { name: "Subject" })).toHaveValue("Re: Pilot");
    expect(within(card()).getByRole("textbox", { name: "Body" })).toHaveTextContent(
      "Sign the order form",
    );
    expect(within(card()).getByLabelText("Your signature")).toHaveTextContent("Rowan Holland");
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(within(card()).queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("sends what its fields say with ⌘Enter, as its Send would", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...REPLY,
      email: { ...DRAFT, thread_id: null },
    });

    const subject = within(card()).getByRole("textbox", { name: "Subject" });
    await user.clear(subject);
    await user.type(subject, "Pilot next steps");
    await user.click(within(card()).getByRole("button", { name: "Add Cc" }));
    await user.type(within(card()).getByRole("combobox", { name: "Cc" }), "sam@acme.com");
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({
          decision: "approve",
          edits: { cc: ["sam@acme.com"], subject: "Pilot next steps" },
        }),
      ]),
    );
  });

  it("turns its words into text to edit on a click, and back into the email as it will arrive", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    const words = within(card()).getByRole("textbox", { name: "Body" });
    expect(words).toHaveFocus();
    expect(words).toHaveValue(DRAFT.body);
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
    await user.type(words, "\n\n**Signed** today.");
    await user.click(within(card()).getByRole("combobox", { name: "To" }));

    const shown = within(card()).getByRole("textbox", { name: "Body" });
    expect(within(shown).getByText("Signed").tagName).toBe("STRONG");
    expect(shown).not.toHaveTextContent("**");
    await user.click(within(card()).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { decision: "approve", edits: { body: `${DRAFT.body}\n\n**Signed** today.` } },
      ]),
    );
  });

  it("saves what its fields say to Drafts with Save to Drafts", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    await user.type(within(card()).getByRole("textbox", { name: "Body" }), " Thanks!");
    await pickMore(user, card(), "Save to Drafts");

    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({
          decision: "save_draft",
          edits: { body: `${DRAFT.body} Thanks!` },
        }),
      ]),
    );
  });

  it("shows why Gmail refused to save a draft without closing the chat card", async () => {
    const engine = new FakeEngine();
    const draft: ApprovalCard = { ...REPLY, place: "chat", email: { ...DRAFT, mailbox: "Gmail" } };
    engine.handlers["approval.decide"] = (
      { approval_id, decision, expected_revision },
      { answer },
    ) => {
      expect(decision).toBe("save_draft");
      answer({
        card: {
          ...draft,
          id: approval_id,
          content_revision: expected_revision,
          state_revision: 4,
          problem:
            "It couldn't be saved: the mailbox needs reconnecting. Press Reconnect on the Connectors page.",
        },
      });
    };
    const { user } = await proposed(engine, draft);
    const save = { name: "Save to Gmail Drafts" };

    expect(within(card()).queryByRole("alert")).toBeNull();
    await user.click(within(card()).getByRole("button", save));

    expect(await within(card()).findByRole("alert")).toHaveTextContent(
      "It couldn't be saved: the mailbox needs reconnecting. Press Reconnect on the Connectors page.",
    );
    expect(within(card()).getByRole("button", save)).toBeEnabled();
  });
});

describe("an email card's To and Cc", () => {
  const NEW_EMAIL: ApprovalCard = { ...REPLY, email: { ...DRAFT, to: [], thread_id: null } };

  function withPeople(): FakeEngine {
    const engine = new FakeEngine();
    for (const [path, name, emails] of [
      ["people/taylor-kim.md", "Taylor Kim", ["taylor@monk.com"]],
      ["people/taylor-reed.md", "Taylor Reed", ["treed@globex.com"]],
      ["people/priya-shah.md", "Priya Shah", ["priya@acme.com"]],
      ["companies/taylor-monk.md", "Taylor Monk", []],
    ] as const)
      engine.rolodexPages.add(pageOf(entryOf({ path, name, emails: [...emails] })));
    return engine;
  }

  const people = () => within(card()).findByRole("listbox", { name: "People" });
  const named = (list: HTMLElement) =>
    within(list)
      .getAllByRole("option")
      .map((option) => option.textContent);

  it("suggests the people in the Rolodex as the user types, and a click fills one in", async () => {
    const engine = withPeople();
    const { user } = await proposed(engine, NEW_EMAIL);

    const to = within(card()).getByRole("combobox", { name: "To" });
    await user.type(to, "taylo");
    const list = await people();
    expect(named(list)).toEqual(["Taylor Kim taylor@monk.com", "Taylor Reed treed@globex.com"]);
    expect(to).toHaveAttribute("aria-expanded", "true");

    await user.click(within(list).getByRole("option", { name: /Taylor Kim/ }));
    expect(to).toHaveValue("Taylor Kim <taylor@monk.com>, ");
    expect(to).toHaveFocus();
    expect(within(card()).queryByRole("listbox")).toBeNull();

    await user.click(within(card()).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { decision: "approve", edits: { to: ["Taylor Kim <taylor@monk.com>"] } },
      ]),
    );
  });

  it("picks one with the arrow keys and Return, which sends nothing", async () => {
    const engine = withPeople();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Add Cc" }));
    const cc = within(card()).getByRole("combobox", { name: "Cc" });
    await user.type(cc, "tay");
    await people();
    await user.keyboard("{ArrowDown}");
    expect(within(card()).getByRole("option", { name: /Taylor Reed/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await user.keyboard("{Enter}");

    expect(cc).toHaveValue("Taylor Reed <treed@globex.com>, ");
    expect(engine.decisions).toEqual([]);
    await user.keyboard("{Meta>}{Enter}{/Meta}");
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { decision: "approve", edits: { cc: ["Taylor Reed <treed@globex.com>"] } },
      ]),
    );
  });

  it("leaves out who is already on it, and Escape closes the list", async () => {
    const engine = withPeople();
    const { user } = await proposed(engine);

    const to = within(card()).getByRole("combobox", { name: "To" });
    await user.type(to, ", pri");
    await waitFor(() =>
      expect(engine.rolodexPages.asked).toContainEqual(expect.objectContaining({ words: "pri" })),
    );
    expect(within(card()).queryByRole("listbox")).toBeNull();

    await user.type(to, "{Backspace}{Backspace}{Backspace}tay");
    await people();
    await user.keyboard("{Escape}");
    expect(within(card()).queryByRole("listbox")).toBeNull();
    expect(to).toHaveValue("priya@acme.com, tay");
  });

  it("starts with the addresses it has, suggesting nothing until the user types", async () => {
    await proposed(withPeople());

    expect(within(card()).getByRole("combobox", { name: "To" })).toHaveValue("priya@acme.com");
    expect(within(card()).queryByRole("listbox")).toBeNull();
  });
});
