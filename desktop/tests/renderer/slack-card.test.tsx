// The Slack card in the chat: the workspace, where the message goes (and the message a reply
// answers), the words as Slack shows them, the warnings above the buttons, the words alone
// edited in place; once it went, a link to the message in Slack and never a status line.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, SlackMessage } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { ANY_STEP } from "./fake-run";
import type { FakeRun } from "./fake-run";
import { engineDoes, openSessionPage } from "./open-session";

const MESSAGE: SlackMessage = {
  workspace: "Esoteria",
  workspace_address: "esoteria.slack.com",
  destination: {
    channel_id: "C0ACME",
    label: "#acme-deal",
    kind: "channel",
    shared: true,
    members: 42,
  },
  thread: {
    thread_ts: "1791554400.000100",
    author: "Priya Rao",
    preview: "Can we meet @Rowan Holland on Thursday?",
  },
  text: "@channel Thursday works, @Priya Rao.",
  markup: "<!channel> Thursday works, <@U0PRIYA>.",
  warnings: ["Shared with another company", "Notifies everyone in #acme-deal (42 people)"],
};

const REPLY: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "slack.send",
  account: "rowan@example.com",
  summary: "Slack reply to #acme-deal in Esoteria",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  browser: null,
  finance: null,
  purchase: null,
  slack: MESSAGE,
  crm: null,
  note: null,
  text_message: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Send",
  place: "approvals",
  category: "answer",
};

const GROUP_DM: ApprovalCard = {
  ...REPLY,
  id: "card-2",
  summary: "Slack message to Priya Rao, Sam Lee in Esoteria",
  slack: {
    ...MESSAGE,
    destination: {
      channel_id: "G0MP2",
      label: "Priya Rao, Sam Lee",
      kind: "group_dm",
      shared: false,
      members: 3,
    },
    thread: null,
    text: "Thursday?",
    markup: "Thursday?",
    warnings: [],
  },
};

const LINK = "https://esoteria.slack.com/archives/C0ACME/p1791558000000001";

const card = (summary = REPLY.summary) => screen.getByRole("region", { name: summary });

/** The rep asks, and Atlas's run proposes `proposed` after its DraftExternalMessage step. */
async function proposed(engine: FakeEngine, proposed: ApprovalCard = REPLY) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Tell Priya on Slack{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete(
      "call-1",
      "DraftExternalMessage",
      true,
      "Proposed: waiting for the rep's approval.",
    );
    run.proposeCard("call-1", { ...proposed, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("the Slack card", () => {
  it("shows the workspace, where it goes, the message it answers and the words as Slack shows them", async () => {
    await proposed(new FakeEngine());

    const shown = card();
    expect(shown).toHaveTextContent("Workspace Esoteria");
    expect(shown).not.toHaveTextContent("esoteria.slack.com");
    expect(shown).toHaveTextContent("To #acme-deal");
    expect(shown).toHaveTextContent(
      "Replying to Priya Rao: Can we meet @Rowan Holland on Thursday?",
    );
    expect(within(shown).getByText("@channel Thursday works, @Priya Rao.")).toBeInTheDocument();
    expect(shown).not.toHaveTextContent("<@U0PRIYA>");
  });

  it("warns above the buttons when the channel is shared and the message notifies everyone", async () => {
    await proposed(new FakeEngine());

    const warnings = within(card()).getByRole("list", { name: "Before you say yes" });
    expect(
      within(warnings)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Shared with another company", "Notifies everyone in #acme-deal (42 people)"]);
    const approve = within(card()).getByRole("button", { name: "Send" });
    expect(
      warnings.compareDocumentPosition(approve) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    for (const name of ["Send", "Discard"])
      expect(within(card()).getByRole("button", { name })).toBeEnabled();
  });

  it("names a group DM's people and says it is a group DM, with no warnings", async () => {
    await proposed(new FakeEngine(), GROUP_DM);

    const shown = card(GROUP_DM.summary);
    expect(shown).toHaveTextContent("To Priya Rao, Sam Lee (group DM)");
    expect(within(shown).queryByRole("list", { name: "Before you say yes" })).toBeNull();
    expect(shown).not.toHaveTextContent("Replying to");
  });

  it("lists each file shared with the message beside its words edited in place", async () => {
    const withFiles: ApprovalCard = {
      ...REPLY,
      slack: {
        ...MESSAGE,
        attached: [
          { name: "Acme proposal.pdf", size: 248 * 1024, source: "published" },
          { name: "Pricing, Q3.xlsx", size: null, source: "file" },
        ],
      },
    };
    await proposed(new FakeEngine(), withFiles);

    const names = () =>
      within(within(card(withFiles.summary)).getByRole("list", { name: "Files" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent);
    expect(names()).toEqual(["Acme proposal.pdf248 KB", "Pricing, Q3.xlsxFrom your files"]);
    expect(within(card(withFiles.summary)).getByRole("textbox", { name: "Message" })).toBeVisible();
    expect(names()).toEqual(["Acme proposal.pdf248 KB", "Pricing, Q3.xlsxFrom your files"]);
  });

  it("keeps the warnings above the buttons while the words are edited, and drops notifying everyone once its @channel is gone", async () => {
    const { user } = await proposed(new FakeEngine());

    const warned = () =>
      within(within(card()).getByRole("list", { name: "Before you say yes" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent);
    expect(warned()).toEqual([
      "Shared with another company",
      "Notifies everyone in #acme-deal (42 people)",
    ]);
    const warnings = within(card()).getByRole("list", { name: "Before you say yes" });
    const approve = within(card()).getByRole("button", { name: "Send" });
    expect(
      warnings.compareDocumentPosition(approve) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    const words = within(card()).getByRole("textbox", { name: "Message" });
    await user.clear(words);
    await user.type(words, "Thursday works, @Priya Rao.");
    expect(warned()).toEqual(["Shared with another company"]);

    await user.type(words, " @here");
    expect(warned()).toEqual(["Shared with another company"]);
  });

  it("while editing, @here the message already had notifies everyone active", async () => {
    const here: ApprovalCard = {
      ...REPLY,
      slack: {
        ...MESSAGE,
        destination: { ...MESSAGE.destination, shared: false },
        text: "@here @channel Thursday works.",
        markup: "<!here> <!channel> Thursday works.",
        warnings: ["Notifies everyone in #acme-deal (42 people)"],
      },
    };
    const { user } = await proposed(new FakeEngine(), here);

    const words = within(card()).getByRole("textbox", { name: "Message" });
    await user.clear(words);
    await user.type(words, "@here Thursday works.");

    expect(
      within(within(card()).getByRole("list", { name: "Before you say yes" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Notifies everyone active in #acme-deal (up to 42 people)"]);
  });

  it("its words alone are edited in place, and Send sends just them", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
    const words = within(card()).getByRole("textbox", { name: "Message" });
    expect(words).toHaveValue("@channel Thursday works, @Priya Rao.");
    expect(within(card()).getAllByRole("textbox")).toHaveLength(1);
    await user.clear(words);
    await user.type(words, "Friday works, @Priya Rao.");
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-1",
          decision: "approve",
          by: "pressed",
          edits: { text: "Friday works, @Priya Rao." },
        },
      ]),
    );
    await waitFor(() => expect(card()).toHaveTextContent("Friday works, @Priya Rao."));
  });

  it("once it went, links to the message in Slack, with a compact outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(within(card()).queryByRole("link")).toBeNull();
    await engineDoes(() => engine.settleCard("card-1", "sent", null, LINK));

    expect(card()).not.toHaveTextContent(/Sending…|Sent\./);
    const open = within(card()).getByRole("link", { name: "Open in Slack" });
    expect(open).toHaveAttribute("href", LINK);
    expect(open).toHaveAttribute("target", "_blank");
  });

  it("puts Not now and Discard first and its yes rightmost, as a Mac's default key", async () => {
    const engine = new FakeEngine();
    await proposed(engine);
    const keys = within(card())
      .getAllByRole("button")
      .map((button) => button.textContent);
    expect(keys.slice(-3)).toEqual(["Not now", "Discard", "Send"]);
  });

  it("a failed post has no link: it stays a stuck card saying why, with Not now, Discard and Try again", async () => {
    const engine = new FakeEngine();
    // Slack is still connected: the channel, not the connection, is the problem.
    engine.connectSlack("rowan@example.com", "Rowan", {
      name: "Northwind",
      address: "northwind.slack.com",
    });
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await engineDoes(() =>
      engine.settleCard("card-1", "failed", "That Slack channel is archived."),
    );

    expect(card()).toHaveTextContent("That Slack channel is archived.");
    expect(within(card()).queryByRole("link")).toBeNull();
    expect(
      within(card())
        .getAllByRole("button")
        .map((button) => button.textContent),
      // Its workspace folds under Details, on the keys' line (FIX-SPEC-R5 R8).
    ).toEqual(["Details", "Not now", "Discard", "Try again"]);
  });

  it("Discard drops its keys, saying nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Discard" }));

    await waitFor(() =>
      expect(within(card()).queryByRole("button", { name: "Discard" })).toBeNull(),
    );
    expect(card()).not.toHaveTextContent("Dismissed.");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "dismiss", by: "pressed" },
    ]);
  });

  it("a stored session shows a sent Slack card with its link", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [
      ["rep", "Tell Priya on Slack"],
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
            card: { ...REPLY, session_id: "acme", status: "sent", edited: true, link: LINK },
          },
          { kind: "text", text: "It's waiting for your approval." },
        ],
      ],
    ]);
    const { user } = await openSessionPage(engine);

    await user.click(await screen.findByRole("button", { name: "Tell Priya on Slack" }));

    expect(await within(card()).findByRole("link", { name: "Open in Slack" })).toHaveAttribute(
      "href",
      LINK,
    );
    expect(card()).not.toHaveTextContent("Sent, after your edits.");
  });
});
