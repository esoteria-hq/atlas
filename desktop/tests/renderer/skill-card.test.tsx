// The "Save as a skill?" card on Approvals (the weekly skill review): why Atlas offers it, the
// skill's name and when it is used, its recipe folded, saved only by the user's press.
import { waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { seedWorld } from "../../preview/world";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openCard, openMainWindow, railTo } from "./open-main-window";

const SUMMARY = "Save as a skill: renewal-account-summary";

async function opened() {
  const engine = new FakeEngine();
  const computer = new FakeComputer();
  computer.allowAll();
  seedWorld(engine, computer);
  const window = await openMainWindow({ engine, computer });
  await railTo(window.user, /^Needs you/);
  return { engine, user: window.user, card: within(await openCard(window.user, SUMMARY)) };
}

describe("the Save as a skill? card", () => {
  it("says why it is offered, the skill and when it is used, and that nothing is saved yet", async () => {
    const { card } = await opened();

    expect(card.getByRole("heading", { name: "Save as a skill?" })).toBeInTheDocument();
    expect(card.getByText(/before three renewal calls this week/)).toBeInTheDocument();
    expect(card.getByText("renewal-account-summary")).toBeInTheDocument();
    expect(card.getByText("The recipe")).toBeInTheDocument();
    expect(card.getByText("Nothing is saved until you press it.")).toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("Save skill sends the user's press", async () => {
    const { engine, user, card } = await opened();

    await user.click(card.getByRole("button", { name: "Save skill" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: "c-skill", decision: "approve" }]),
    );
  });
});
