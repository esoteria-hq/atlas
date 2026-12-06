// The CRM card in the chat: the CRM, each field from what the CRM holds now to the new value and
// the note it adds; a click on its words edits the new values only (a deal's stage chosen among its
// pipeline's) and the note; once decided, no keys and no status line however it went.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, CrmChange } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import type { FakeRun } from "./fake-run";
import { engineDoes, openSessionPage, openSettled } from "./open-session";

const STAGES = [
  "Appointment scheduled",
  "Qualified to buy",
  "Presentation scheduled",
  "Decision maker bought-in",
  "Contract sent",
  "Closed won",
  "Closed lost",
];

const PILOT: CrmChange = {
  crm: "HubSpot",
  kind: "deal",
  record: "deal 18273645",
  name: "Acme pilot",
  changes: [
    { field: "stage", label: "Stage", old: "Presentation scheduled", new: "Contract sent" },
    { field: "close_date", label: "Close date", old: "", new: "2026-11-30" },
  ],
  note: "Priya signs Thursday.",
  stages: STAGES,
};

const CHANGE: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "crm.change",
  account: "maya@northwind.io",
  summary: "Change Acme pilot in HubSpot: stage to Contract sent, close date to 2026-11-30",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  crm: PILOT,
  browser: null,
  finance: null,
  purchase: null,
  note: null,
  text_message: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Update",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: CHANGE.summary });

/** The rep asks, and Atlas's run proposes the change after its crm_change step. */
async function proposed(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Move the Acme pilot to Contract sent{Enter}");
  const run: FakeRun = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "crm_change", {});
    run.toolComplete("call-1", "crm_change", true, "Proposed: waiting for the rep's approval.");
    run.proposeCard("call-1", { ...CHANGE, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

describe("the CRM card", () => {
  it("shows the CRM and each field from what the CRM holds now to the new value", async () => {
    await proposed(new FakeEngine());

    const shown = card();
    expect(shown).toHaveTextContent(/^HubSpot/);
    expect(shown).toHaveTextContent("Acme pilot");
    expect(shown).not.toHaveTextContent("In HubSpot, deal 18273645");
    expect(shown).toHaveTextContent("Stage Presentation scheduled → Contract sent");
    expect(shown).toHaveTextContent("Close date empty → 2026-11-30");
    expect(shown).toHaveTextContent("Note Priya signs Thursday.");
    for (const name of ["Update", "Deny"])
      expect(within(shown).getByRole("button", { name })).toBeEnabled();
    expect(within(shown).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("a click on its words changes the new values, the stage among the deal's own, and its yes sends only those changed", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByText("Priya signs Thursday."));
    const stage = within(card()).getByRole("combobox", { name: "Stage" });
    expect(
      within(stage)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(STAGES);
    await user.selectOptions(stage, "Closed won");
    const note = within(card()).getByRole("textbox", { name: "Note" });
    await user.clear(note);
    await user.type(note, "Signed.");
    await user.click(within(card()).getByRole("button", { name: "Update" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        {
          approval_id: "card-1",
          decision: "approve",
          by: "pressed",
          edits: { stage: "Closed won", note: "Signed." },
        },
      ]),
    );
    await waitFor(() =>
      expect(card()).toHaveTextContent("Stage Presentation scheduled → Closed won"),
    );
  });

  it("never says Done, Not done or couldn't confirm: once decided it has no keys and no status line", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Update" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(card()).not.toHaveTextContent("Doing it…");

    await engineDoes(() => engine.settleCard("card-1", "sent"));
    await openSettled(card());
    expect(card()).not.toHaveTextContent("Done.");

    // The settled line's toggle is all it has left to press, beside the fold of its note.
    expect(
      within(card())
        .getAllByRole("button")
        .map((key) => key.getAttribute("aria-label") ?? key.textContent),
    ).toEqual(["Hide the card", "Details"]);
  });

  it("a change that failed with nothing changed stays a stuck card saying why", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Update" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));

    await engineDoes(() =>
      engine.settleCard("card-1", "failed", "HubSpot refused the change: Amount is too high."),
    );

    expect(card()).not.toHaveTextContent("Not done");
    expect(card()).toHaveTextContent("HubSpot refused the change: Amount is too high.");
    expect(within(card()).getByRole("button", { name: "Try again" })).toBeVisible();
  });
});
