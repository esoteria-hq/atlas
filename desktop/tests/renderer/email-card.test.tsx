// An email card shows the email as it will arrive: its marks, short links, the email it answers,
// its files.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, EmailDraft, EmailReplyingTo } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { openMainWindow, pickMore, reachAtlas } from "./open-main-window";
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
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "email.send", email: DRAFT },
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
  reachAtlas();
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
      body: { kind: "email.send", email: { ...DRAFT, replying_to: { ...REPLYING, messages: 4 } } },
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
    const { user } = await proposed(engine, {
      ...REPLY,
      body: { kind: "email.send", email: { ...DRAFT, replying_to: own } },
    });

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
    await proposed(new FakeEngine(), { ...REPLY, body: { kind: "email.send", email } });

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
      body: {
        kind: "email.send",
        email: {
          ...DRAFT,
          body: "Hi Priya,\n\nBest,\nRowan",
          signature: "Rowan Holland",
          footer: 'Acme Inc · 1 Main St\nNot interested? Reply "stop" and I won\'t email again.',
        },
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
      body: {
        kind: "email.send",
        email: {
          ...DRAFT,
          attached: [
            ...(DRAFT.attached ?? []),
            { name: "Pipeline.xlsx", size: 9_000, source: "message_file" },
          ],
        },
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
      lifecycle: { status: "sent" },
      edited: true,
      body: {
        kind: "email.send",
        email: { ...DRAFT, subject: "Re: Pilot, signed", body: "Hi Priya,\n\nSigned." },
        email_before: DRAFT,
      },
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
    await proposed(new FakeEngine(), {
      ...REPLY,
      edited: true,
      body: { kind: "email.send", email: DRAFT, email_before: DRAFT },
    });

    expect(within(card()).queryByRole("region", { name: "What you changed" })).toBeNull();
  });

  it("editing a reply leaves its subject alone, so it stays in its thread", async () => {
    await proposed(new FakeEngine());

    expect(within(card()).queryByRole("textbox", { name: "Subject" })).toBeNull();
    expect(card()).toHaveTextContent("Subject Re: Pilot");
    expect(within(card()).getByRole("textbox", { name: "Body" })).toBeInTheDocument();
  });

  it("changes a new email's people, its subject and its body where they stand", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      body: {
        kind: "email.send",
        email: { ...DRAFT, thread_id: null, replying_to: null, signature: "Rowan Holland" },
      },
    });

    expect(card()).toHaveTextContent("To priya@acme.com");
    expect(within(card()).getByRole("textbox", { name: "Subject" })).toHaveValue("Re: Pilot");
    expect(within(card()).getByRole("combobox", { name: "Add to To" })).toBeEnabled();
    expect(within(card()).queryByRole("combobox", { name: "Add to Cc" })).toBeNull();
    expect(within(card()).getByRole("button", { name: "Add Cc" })).toBeEnabled();
    expect(within(card()).getByRole("textbox", { name: "Body" })).toHaveTextContent(
      "Sign the order form",
    );
    expect(within(card()).getByLabelText("Your signature")).toHaveTextContent("Rowan Holland");
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(within(card()).queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("sends the edited body with ⌘Enter, as its Send would", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...REPLY,
      body: { kind: "email.send", email: { ...DRAFT, thread_id: null } },
    });

    await user.click(within(card()).getByRole("textbox", { name: "Body" }));
    await user.type(within(card()).getByRole("textbox", { name: "Body" }), " See you Thursday.");
    await user.keyboard("{Meta>}{Enter}{/Meta}");

    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({
          decision: "approve",
          edits: { body: `${DRAFT.body} See you Thursday.` },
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
    await user.tab();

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
});

describe("who an email card goes to", () => {
  it("takes a person off at their face, adds others by address, and Send sends the new list", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Take priya@acme.com off To" }));
    expect(within(card()).getByRole("button", { name: "Send" })).toBeDisabled();
    const to = within(card()).getByRole("combobox", { name: "Add to To" });
    await user.type(to, "raj@acme.com");
    // Words that are nobody yet hold the send, so none is left behind.
    expect(within(card()).getByRole("button", { name: "Send" })).toBeDisabled();
    await user.keyboard("{Enter}");
    await user.click(within(card()).getByRole("button", { name: "Add Cc" }));
    expect(within(card()).getByRole("combobox", { name: "Add to Cc" })).toHaveFocus();
    await user.keyboard("sam@acme.com,");
    expect(card()).toHaveTextContent("Cc sam@acme.com");
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({
          decision: "approve",
          edits: { to: ["raj@acme.com"], cc: ["sam@acme.com"] },
        }),
      ]),
    );
  });

  it("won't take a name that is nobody's address", async () => {
    const { user } = await proposed(new FakeEngine());
    const to = within(card()).getByRole("combobox", { name: "Add to To" });
    await user.type(to, "nobody at all{Enter}");
    expect(to).toHaveValue("nobody at all");
    expect(within(card()).getByRole("button", { name: "Send" })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(to).toHaveValue("");
    expect(within(card()).getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("writes a new email's subject where it stands, and never sends it empty", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...REPLY,
      body: { kind: "email.send", email: { ...DRAFT, thread_id: null, replying_to: null } },
    });
    const subject = within(card()).getByRole("textbox", { name: "Subject" });
    await user.clear(subject);
    expect(within(card()).getByRole("button", { name: "Send" })).toBeDisabled();
    await user.type(subject, "Order form{Enter} for Acme");
    expect(subject).toHaveValue("Order form for Acme");
    await user.click(within(card()).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({ edits: { subject: "Order form for Acme" } }),
      ]),
    );
  });

  it("keeps Cc and Bcc at the end of To until there is someone in them", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      body: { kind: "email.send", email: { ...DRAFT, cc: [], bcc: [], thread_id: null } },
    });

    expect(card()).toHaveTextContent("To priya@acme.com");
    expect(card().querySelector('[data-field="Cc"], [data-field="Bcc"]')).toBeNull();
    for (const name of ["Add Cc", "Add Bcc"])
      expect(within(card()).getByRole("button", { name })).toBeEnabled();
  });

  it("shows Cc and Bcc on lines of their own when the draft has them", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      body: {
        kind: "email.send",
        email: {
          ...DRAFT,
          cc: ["sam@acme.com"],
          bcc: ["crm@acme.com"],
          thread_id: null,
        },
      },
    });

    expect(card()).toHaveTextContent("Cc sam@acme.com");
    expect(card()).toHaveTextContent("Bcc crm@acme.com");
    expect(within(card()).queryByRole("button", { name: /^Add (Cc|Bcc)$/ })).toBeNull();
  });

  it("shows a quiet Forwarding block with preview and skipped attachment note", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      body: {
        kind: "email.send",
        email: {
          ...DRAFT,
          thread_id: null,
          replying_to: null,
          subject: "Fwd: Q3 Plan",
          body: "FYI below.",
          forwarding: {
            sender: "Priya Shah <priya@acme.com>",
            date: "2026-10-09",
            subject: "Q3 Plan",
            preview: "Please review the attached deck.",
            skipped_attachments: ["huge.mp4"],
          },
        },
      },
    });

    const forwarding = within(card()).getByRole("region", { name: "Forwarding" });
    expect(forwarding).toHaveTextContent("Forwarding from Priya Shah <priya@acme.com>");
    expect(forwarding).toHaveTextContent("Please review the attached deck.");
    expect(forwarding).toHaveTextContent("huge.mp4");
  });

  it("renders a From select when multiple from_options exist and submits from_address edit", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...REPLY,
      body: {
        kind: "email.send",
        email: {
          ...DRAFT,
          thread_id: null,
          replying_to: null,
          from_address: "rowan@example.com",
          from_options: [
            {
              address: "rowan@example.com",
              connection_id: "conn-1",
              label: "Rowan <rowan@example.com>",
            },
            {
              address: "sales@example.com",
              connection_id: "conn-1",
              label: "Sales <sales@example.com>",
            },
          ],
        },
      },
    });

    const select = within(card()).getByRole("combobox", { name: "From" });
    expect(select).toHaveValue("rowan@example.com");
    await user.selectOptions(select, "sales@example.com");
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { decision: "approve", edits: { from_address: "sales@example.com" } },
      ]),
    );
  });

  it("keeps From read-only when only one from_option exists and shows From in WhatChanged", async () => {
    await proposed(new FakeEngine(), {
      ...REPLY,
      body: {
        kind: "email.send",
        email: {
          ...DRAFT,
          thread_id: null,
          replying_to: null,
          from_address: "rowan@example.com",
          from_options: [
            { address: "rowan@example.com", connection_id: "conn-1", label: "rowan@example.com" },
          ],
        },
      },
    });
    expect(within(card()).queryByRole("combobox", { name: "From" })).toBeNull();
  });

  it("shows From in What you changed when the sender changed before sending", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...REPLY,
      status: "sent",
      lifecycle: { status: "sent" },
      edited: true,
      body: {
        kind: "email.send",
        email: { ...DRAFT, from_address: "sales@example.com" },
        email_before: { ...DRAFT, from_address: "rowan@example.com" },
      },
    });

    await openSettled(card());
    const changed = within(card()).getByRole("region", { name: "What you changed" });
    await user.click(within(changed).getByRole("button", { name: "See what changed" }));
    expect(changed).toHaveTextContent("From rowan@example.com");
  });
});
