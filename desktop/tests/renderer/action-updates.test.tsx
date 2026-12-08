import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { INVITE, openApprovals } from "./approvals-world";

it("shows Sent on Slack rows and adds the book only beside a figure", async () => {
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
