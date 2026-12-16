// Batch inbox cleanup multi-select card: checklist, live counts, chat dispatch, monthly prompt.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { InboxCleanupCard as InboxCleanupCardModel } from "../../src/contract/generated";
import { InboxCleanupCard } from "../../src/renderer/app/cards/InboxCleanupCard";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const CLEANUP_CARD: InboxCleanupCardModel = {
  kind: "inbox_cleanup",
  title: "Inbox cleanup",
  account: "rowan@example.com",
  senders: [
    {
      address: "deals@store.example",
      label: "Daily Deals",
      email_count: 14,
      category: "Promotions",
    },
    {
      address: "digest@news.example",
      label: "Morning Digest",
      email_count: 6,
      category: "Newsletter",
    },
    {
      address: "alerts@vendor.example",
      email_count: 3,
      selected: false,
    },
  ],
};

describe("InboxCleanupCard", () => {
  it("shows pre-checked senders, updates live counts on toggle, Select all, and Clear", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    const onScheduleMonthly = vi.fn();

    render(
      <InboxCleanupCard
        card={CLEANUP_CARD}
        onSubmit={onSubmit}
        onScheduleMonthly={onScheduleMonthly}
      />,
    );

    const region = screen.getByRole("region", { name: "Inbox cleanup" });
    const checkboxes = within(region).getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(3);
    expect(checkboxes[0]).toBeChecked();
    expect(checkboxes[1]).toBeChecked();
    expect(checkboxes[2]).not.toBeChecked();

    const submit = within(region).getByRole("button", {
      name: "Archive & unsubscribe 2 senders (20 emails)",
    });
    expect(submit).toBeEnabled();

    const third = checkboxes[2];
    const second = checkboxes[1];
    if (!third || !second) throw new Error("expected three checkboxes");

    await user.click(third);
    expect(
      within(region).getByRole("button", { name: "Archive & unsubscribe 3 senders (23 emails)" }),
    ).toBeEnabled();

    await user.click(within(region).getByRole("button", { name: "Clear" }));
    const disabledSubmit = within(region).getByRole("button", {
      name: "Archive & unsubscribe 0 senders (0 emails)",
    });
    expect(disabledSubmit).toBeDisabled();

    await user.click(within(region).getByRole("button", { name: "Select all" }));
    await user.click(second);
    await user.click(
      within(region).getByRole("button", { name: "Archive & unsubscribe 2 senders (17 emails)" }),
    );

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith([CLEANUP_CARD.senders[0], CLEANUP_CARD.senders[2]]);

    const monthlyButton = within(region).getByRole("button", {
      name: "Run this cleanup monthly?",
    });
    expect(monthlyButton).toBeVisible();
    await user.click(monthlyButton);
    expect(onScheduleMonthly).toHaveBeenCalledTimes(1);
    expect(
      within(region).getByRole("button", { name: "Monthly cleanup requested" }),
    ).toBeDisabled();
  });

  it("renders through InfoCards in chat and dispatches both cleanup and monthly quick-reply", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Clean up my inbox{Enter}");

    const firstRun = await engine.nextRun();
    await engineDoes(() => {
      firstRun.showInfoCards("call-cleanup", [CLEANUP_CARD], { quiet: true });
      firstRun.complete("Pick which senders to clean up.");
    });

    const region = await screen.findByRole("region", { name: "Inbox cleanup" });
    await user.click(
      within(region).getByRole("button", { name: "Archive & unsubscribe 2 senders (20 emails)" }),
    );

    const cleanupRun = await engine.nextRun();
    expect(cleanupRun.prompt).toContain("Archive & unsubscribe 2 senders (20 emails)");
    expect(cleanupRun.prompt).toContain("deals@store.example");
    expect(cleanupRun.prompt).toContain("digest@news.example");
    expect(cleanupRun.prompt).not.toContain("alerts@vendor.example");
    await engineDoes(() => cleanupRun.complete("Archived and unsubscribed."));

    await user.click(within(region).getByRole("button", { name: "Run this cleanup monthly?" }));
    const monthlyRun = await engine.nextRun();
    expect(monthlyRun.prompt.toLowerCase()).toContain("monthly");
    await engineDoes(() => monthlyRun.complete("Monthly cleanup routine created."));
  });
});
