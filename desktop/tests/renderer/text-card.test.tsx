// The text card in the chat: a text Atlas would send from Messages on the rep's Mac, to whom (a
// person, a group and its people) and what it answers, its words edited in place, the files it
// carries as chips that open beside the chat and come off with ✕ (the words and each file arrive as
// their own bubbles), its keys (Discard, Always allow {person} when offered, Send), then what
// became of it, with Messages named when Atlas can't tell whether it went.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, TextDraft } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const TEXT: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "imessage.send",
  account: "Rowan's MacBook Pro",
  summary: "Text to Acme deal",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: null,
  text_message: {
    mac: "Rowan's MacBook Pro",
    to: "Acme deal",
    group: true,
    people: ["+15551234567", "sam@acme.com"],
    replying_to: { sender: "sam@acme.com", text: "Can someone send pricing?" },
    text: "Sending it now.",
  },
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

const card = () => screen.getByRole("region", { name: TEXT.summary });

const WITH_FILES: ApprovalCard = {
  ...TEXT,
  text_message: {
    ...(TEXT.text_message as TextDraft),
    attached: [
      { name: "One-pager.pdf", size: 248 * 1024, source: "published" },
      { name: "card.png", size: 2048, source: "message_file" },
    ],
  },
};

async function proposed(engine: FakeEngine, proposing: ApprovalCard = TEXT) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Tell the Acme group I'm sending pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete(
      "call-1",
      "DraftExternalMessage",
      true,
      "Proposed: waiting for the rep's approval.",
    );
    run.proposeCard("call-1", { ...proposing, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

const files = () => within(card()).getByRole("list", { name: "Files" });

describe("the text card", () => {
  it("shows who it goes to, how many are in the group, what it answers and the words, never the Mac", async () => {
    await proposed(new FakeEngine());

    expect(card()).toHaveTextContent("To Acme deal (a group of 2)");
    expect(card()).not.toHaveTextContent("+15551234567");
    expect(card()).toHaveTextContent("Replying to sam@acme.com: Can someone send pricing?");
    expect(card()).not.toHaveTextContent("Messages on Rowan's MacBook Pro");
    expect(within(card()).getByText("Sending it now.")).toBeInTheDocument();
  });

  it("its words are edited in place, and Send sends just those", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
    const words = within(card()).getByRole("textbox", { name: "Text" });
    await user.clear(words);
    await user.type(words, "Pricing is on its way.");
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-1",
          decision: "approve",
          by: "pressed",
          edits: { text: "Pricing is on its way." },
        },
      ]),
    );
  });

  it("shows the files it carries, each opening beside the chat, and says they arrive apart", async () => {
    const engine = new FakeEngine();
    engine.cardFiles.set("card-1:0", "%PDF-1.7 the one-pager");
    const { user } = await proposed(engine, WITH_FILES);

    expect(files()).toHaveTextContent("One-pager.pdf248 KB");
    expect(card()).toHaveTextContent("The words and each file arrive as separate bubbles.");
    await user.click(within(files()).getByRole("button", { name: "Open One-pager.pdf" }));

    const pane = screen.getByRole("complementary", { name: "Preview" });
    expect(await within(pane).findByText("One-pager.pdf")).toBeInTheDocument();
  });

  it("a picture it carries opens large in the middle of the window, never beside the chat", async () => {
    const engine = new FakeEngine();
    engine.cardFiles.set("card-1:1", "the picture's bytes");
    const { user } = await proposed(engine, WITH_FILES);

    await user.click(within(files()).getByRole("button", { name: "Open card.png" }));

    const viewer = await screen.findByRole("dialog", { name: "card.png" });
    expect(within(viewer).getByRole("figure", { name: "card.png" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Preview" })).toBeNull();
  });

  it("✕ takes a file off, and Send sends the positions of those still shown", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, WITH_FILES);

    await user.click(
      within(files()).getByRole("button", { name: "Take One-pager.pdf off this send" }),
    );
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed", edits: { files: [1] } },
      ]),
    );
    // The card as the engine answered it goes with the file still shown, and no ✕.
    await waitFor(() => expect(card()).toHaveTextContent("Sending"));
    expect(files()).toHaveTextContent("card.png");
    expect(files()).not.toHaveTextContent("One-pager.pdf");
    expect(within(files()).queryByRole("button", { name: /off this send$/ })).toBeNull();
  });

  it("a text without words keeps its last file: it has no ✕", async () => {
    const engine = new FakeEngine();
    const wordless = {
      ...WITH_FILES,
      text_message: { ...(WITH_FILES.text_message as TextDraft), text: "" },
    };
    const { user } = await proposed(engine, wordless);
    expect(card()).toHaveTextContent("Each file arrives as its own bubble.");

    await user.click(within(files()).getByRole("button", { name: "Take card.png off this send" }));

    expect(
      within(files()).queryByRole("button", { name: "Take One-pager.pdf off this send" }),
    ).toBeNull();
    expect(card()).not.toHaveTextContent("own bubble");
  });

  it("Send takes no words while a file still goes, and waits for words once none does", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, WITH_FILES);

    await user.clear(within(card()).getByRole("textbox", { name: "Text" }));
    const send = within(card()).getByRole("button", { name: "Send" });
    expect(send).toBeEnabled();
    for (const name of ["One-pager.pdf", "card.png"]) {
      await user.click(within(card()).getByRole("button", { name: `Take ${name} off this send` }));
    }
    expect(send).toBeDisabled();
  });

  it("Always allow names the person and sends the text when clicked", async () => {
    const engine = new FakeEngine();
    const toSam = {
      ...TEXT,
      place: "chat" as const,
      always_allow: true,
      text_message: {
        ...(TEXT.text_message as TextDraft),
        to: "Sam Ortiz",
        group: false,
        people: ["+15551234567"],
      },
    };
    const { user } = await proposed(engine, toSam);

    const keys = within(card())
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(keys.slice(-3)).toEqual(["Discard", "Always allow Sam Ortiz", "Send"]);

    await user.click(within(card()).getByRole("button", { name: "Always allow Sam Ortiz" }));
    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ decision: "always_allow", by: "pressed" }]),
    );
    await waitFor(() => expect(card()).toHaveTextContent("Sending"));
    expect(engine.draftModes.rulesSaved).toEqual([]);
  });

  it("a group chat card offers Discard and Send", async () => {
    await proposed(new FakeEngine(), { ...TEXT, place: "chat" });

    const keys = within(card())
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(keys.slice(-2)).toEqual(["Discard", "Send"]);
    expect(keys).not.toContain("Not now");
    expect(within(card()).queryByRole("button", { name: /^Always allow/ })).toBeNull();
  });
});
