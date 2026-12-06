// The note card in the chat: words Atlas would add to a note others can see, the heading naming the
// note, a click on its words to edit them only, then what became of it.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const ADDITION: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "notes.append",
  account: "Rowan's MacBook Pro",
  summary: "Add to “Acme call” in Notes",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: {
    mac: "Rowan's MacBook Pro",
    title: "Acme call",
    folder: "Deals",
    account: "iCloud",
    shared: true,
    text: "Next: send pricing by Friday.",
  },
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
  yes_word: "Add to note",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: ADDITION.summary });

async function proposed(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Add the next steps to my Acme note{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "notes_append", {});
    run.toolComplete("call-1", "notes_append", true, "Proposed: waiting for the rep's approval.");
    run.proposeCard("call-1", { ...ADDITION, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("the note card", () => {
  it("shows the words added and who else sees them, the heading naming the note", async () => {
    await proposed(new FakeEngine());

    expect(card()).toHaveTextContent(/^Notes/);
    expect(within(card()).getByRole("heading", { name: ADDITION.summary })).toBeVisible();
    expect(card()).not.toHaveTextContent("Note Acme call (Deals, iCloud)");
    expect(card()).not.toHaveTextContent("On Rowan's MacBook Pro");
    expect(within(card()).getByText("Next: send pricing by Friday.")).toBeInTheDocument();
    expect(within(card()).getByRole("list", { name: "Before you say yes" })).toHaveTextContent(
      "Other people can see this note",
    );
  });

  it("a click on its words changes the words only, and its yes sends just those", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
    await user.click(within(card()).getByText("Next: send pricing by Friday."));
    const words = within(card()).getByRole("textbox", { name: "Words to add" });
    await user.clear(words);
    await user.type(words, "Send pricing Friday.");
    await user.click(within(card()).getByRole("button", { name: "Add to note" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-1",
          decision: "approve",
          by: "pressed",
          edits: { text: "Send pricing Friday." },
        },
      ]),
    );
  });
});
