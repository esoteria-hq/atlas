import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $heard, $inView, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { FOLLOW_UPS, followUp, openNeeds } from "./fake-follow-ups";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});

async function openChatGroup(cards: readonly ApprovalCard[] = FOLLOW_UPS) {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Follow up with Priya, Sam and Dana{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    cards.forEach((card, n) =>
      run.proposeCard(`call-${n}`, {
        ...structuredClone(card),
        place: "chat",
        session_id: run.sessionId,
        group: `${run.sessionId}|email.send|google-1`,
      }),
    );
    run.complete("The three follow-ups wait for your Send.");
  });
  const group = await screen.findByRole("region", { name: `${cards.length} emails to send` });
  return { ...page, engine, group };
}

async function openChatSingle(card: ApprovalCard) {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Follow up with Priya{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-single", {
      ...structuredClone(card),
      place: "chat",
      session_id: run.sessionId,
      group: null,
    });
    run.complete("Ready to send.");
  });
  const shown = await screen.findByRole("region", { name: card.summary });
  return { ...page, engine, card: shown };
}

describe("card group paginated draft stepper", () => {
  it("switches to Step through mode with 1 of 3 counter, disabled Back, Next, progress dots, and full ApprovalCardView", async () => {
    const { user, group } = await openChatGroup();

    await user.click(within(group).getByRole("button", { name: "Step through" }));

    expect(within(group).getByRole("button", { name: "Show list" })).toBeVisible();
    const nav = within(group).getByRole("navigation", { name: "Draft batch navigation" });
    expect(within(nav).getByText("1 of 3")).toBeVisible();
    expect(within(nav).getByRole("button", { name: "Back" })).toBeDisabled();
    expect(within(nav).getByRole("button", { name: "Next" })).toBeEnabled();

    const dots = within(nav).getAllByRole("button", { name: /^Draft \d+ of 3:/ });
    expect(dots).toHaveLength(3);
    expect(dots[0]).toHaveAttribute("aria-current", "step");
    expect(dots[1]).not.toHaveAttribute("aria-current");

    const draftOne = within(group).getByRole("region", {
      name: "Email to priya@acme.com: Following up",
    });
    expect(within(draftOne).getByRole("button", { name: /^Send/ })).toBeEnabled();
    expect(within(draftOne).getByRole("button", { name: "Discard" })).toBeEnabled();
    expect(within(draftOne).getByRole("textbox", { name: "Body" })).toBeVisible();
  });

  it("steps via Next, Back, progress dots, and Arrow keys without hijacking arrows inside the Body textbox", async () => {
    const { user, group } = await openChatGroup();
    await user.click(within(group).getByRole("button", { name: "Step through" }));

    const nav = within(group).getByRole("navigation", { name: "Draft batch navigation" });
    await user.click(within(nav).getByRole("button", { name: "Next" }));
    expect(within(nav).getByText("2 of 3")).toBeVisible();
    expect(
      within(group).getByRole("region", { name: "Email to sam@globex.com: Following up" }),
    ).toBeVisible();

    await user.click(within(nav).getByRole("button", { name: "Back" }));
    expect(within(nav).getByText("1 of 3")).toBeVisible();
    expect(
      within(group).getByRole("region", { name: "Email to priya@acme.com: Following up" }),
    ).toBeVisible();

    const nextButton = within(nav).getByRole("button", { name: "Next" });
    fireEvent.keyDown(nextButton, { key: "ArrowRight" });
    expect(within(nav).getByText("2 of 3")).toBeVisible();

    const body = within(
      within(group).getByRole("region", { name: "Email to sam@globex.com: Following up" }),
    ).getByRole("textbox", { name: "Body" });
    fireEvent.keyDown(body, { key: "ArrowRight" });
    fireEvent.keyDown(body, { key: "ArrowLeft" });
    expect(within(nav).getByText("2 of 3")).toBeVisible();

    await user.click(body);
    const activeBody = within(
      within(group).getByRole("region", { name: "Email to sam@globex.com: Following up" }),
    ).getByRole("textbox", { name: "Body" });
    fireEvent.keyDown(activeBody, { key: "ArrowRight" });
    fireEvent.keyDown(activeBody, { key: "ArrowLeft" });
    expect(within(nav).getByText("2 of 3")).toBeVisible();

    fireEvent.keyDown(nextButton, { key: "ArrowRight" });
    expect(within(nav).getByText("3 of 3")).toBeVisible();
    expect(nextButton).toBeDisabled();
    expect(
      within(group).getByRole("region", { name: "Email to dana@initech.com: Following up" }),
    ).toBeVisible();

    const backButton = within(nav).getByRole("button", { name: "Back" });
    fireEvent.keyDown(backButton, { key: "ArrowLeft" });
    expect(within(nav).getByText("2 of 3")).toBeVisible();

    await user.click(within(nav).getByRole("button", { name: /^Draft 1 of 3:/ }));
    expect(within(nav).getByText("1 of 3")).toBeVisible();
  });

  it("auto-advances to draft 2 when draft 1 is sent in stepper mode", async () => {
    const { user, engine, group } = await openChatGroup();
    await user.click(within(group).getByRole("button", { name: "Step through" }));

    const draftOne = within(group).getByRole("region", {
      name: "Email to priya@acme.com: Following up",
    });
    await user.click(within(draftOne).getByRole("button", { name: /^Send/ }));

    await waitFor(() => expect(engine.cards.get("card-priya")?.status).toBe("sending"));
    const nav = within(group).getByRole("navigation", { name: "Draft batch navigation" });
    await waitFor(() => expect(within(nav).getByText("2 of 3")).toBeVisible());
    expect(
      within(group).getByRole("region", { name: "Email to sam@globex.com: Following up" }),
    ).toBeVisible();
    expect(within(nav).getByRole("button", { name: /^Draft 1 of 3:/ })).toHaveAttribute(
      "data-step-state",
      "sent",
    );
  });

  it("auto-advances and wraps to an earlier pending draft when the last draft is discarded", async () => {
    const { user, engine, group } = await openChatGroup();
    await user.click(within(group).getByRole("button", { name: "Step through" }));

    const nav = within(group).getByRole("navigation", { name: "Draft batch navigation" });
    await user.click(within(nav).getByRole("button", { name: /^Draft 3 of 3:/ }));
    expect(within(nav).getByText("3 of 3")).toBeVisible();

    const draftThree = within(group).getByRole("region", {
      name: "Email to dana@initech.com: Following up",
    });
    await user.click(within(draftThree).getByRole("button", { name: "Discard" }));

    await waitFor(() => expect(engine.cards.get("card-dana")?.status).toBe("dismissed"));
    await waitFor(() => expect(within(nav).getByText("1 of 3")).toBeVisible());
    expect(
      within(group).getByRole("region", { name: "Email to priya@acme.com: Following up" }),
    ).toBeVisible();
    expect(within(nav).getByRole("button", { name: /^Draft 3 of 3:/ })).toHaveAttribute(
      "data-step-state",
      "dismissed",
    );
  });

  it("keeps Send all, Dismiss all, and the unsent-edits guard working in stepper mode", async () => {
    const { user, engine, group } = await openChatGroup();
    await user.click(within(group).getByRole("button", { name: "Step through" }));

    const draftOne = within(group).getByRole("region", {
      name: "Email to priya@acme.com: Following up",
    });
    await user.type(within(draftOne).getByRole("textbox", { name: "Body" }), " Thanks!");
    await user.click(within(group).getByRole("button", { name: "Send all 3" }));

    expect(await within(group).findByText(/Finish your edits to .* first/)).toBeVisible();
    expect(engine.requests.filter((r) => r.method === "approval.decide_all")).toEqual([]);

    await user.click(within(group).getByRole("button", { name: "Dismiss all" }));
    await waitFor(() =>
      expect(engine.requests.filter((r) => r.method === "approval.decide_all")).toHaveLength(1),
    );
    expect(engine.requests.find((r) => r.method === "approval.decide_all")?.params).toMatchObject({
      decision: "dismiss",
    });
  });

  it("restores the accordion list cleanly when clicking Show list", async () => {
    const { user, group } = await openChatGroup();
    await user.click(within(group).getByRole("button", { name: "Step through" }));
    expect(within(group).queryByRole("list", { name: "3 emails to send" })).toBeNull();

    await user.click(within(group).getByRole("button", { name: "Show list" }));
    const list = within(group).getByRole("list", { name: "3 emails to send" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
    expect(within(group).getByRole("button", { name: "Step through" })).toBeVisible();
  });

  it("steps directly between drafts inside an opened row in list mode", async () => {
    const { user, group } = await openChatGroup();

    await user.click(within(group).getByRole("button", { name: /priya@acme\.com/ }));
    expect(
      within(group).getByRole("region", { name: "Email to priya@acme.com: Following up" }),
    ).toBeVisible();
    expect(within(group).getByRole("button", { name: "Previous" })).toBeDisabled();

    await user.click(within(group).getByRole("button", { name: "Next" }));
    expect(
      within(group).getByRole("region", { name: "Email to sam@globex.com: Following up" }),
    ).toBeVisible();
    expect(
      within(group).queryByRole("region", { name: "Email to priya@acme.com: Following up" }),
    ).toBeNull();
  });

  it("keeps Step through mode and the active draft after navigating away and back", async () => {
    const { user } = await openNeeds(FOLLOW_UPS);
    const group = await screen.findByRole("region", { name: "3 emails to send" });

    await user.click(within(group).getByRole("button", { name: "Step through" }));
    const nav = within(group).getByRole("navigation", { name: "Draft batch navigation" });
    await user.click(within(nav).getByRole("button", { name: "Next" }));
    expect(within(nav).getByText("2 of 3")).toBeVisible();

    await railTo(user, "Home");
    await railTo(user, /^Needs you/);

    const reopened = await screen.findByRole("region", { name: "3 emails to send" });
    expect(within(reopened).getByRole("button", { name: "Show list" })).toBeVisible();
    const reopenedNav = within(reopened).getByRole("navigation", {
      name: "Draft batch navigation",
    });
    expect(within(reopenedNav).getByText("2 of 3")).toBeVisible();
    expect(
      within(reopened).getByRole("region", { name: "Email to sam@globex.com: Following up" }),
    ).toBeVisible();
  });
});

describe("subtle typed yes hint on pending chat cards", () => {
  it("shows Or type “yes” in chat on a lit pending non-click_only chat card", async () => {
    const { card } = await openChatSingle(followUp("card-priya", "priya@acme.com", 1));
    await waitFor(() => expect(within(card).getByText("Or type “yes” in chat")).toBeVisible());
  });

  it("does not show the typed yes hint on click_only chat cards", async () => {
    const { card: clickOnly } = await openChatSingle({
      ...followUp("card-priya", "priya@acme.com", 1),
      click_only: true,
    });
    expect(within(clickOnly).queryByText("Or type “yes” in chat")).toBeNull();
  });

  it("does not show the typed yes hint when typed_yes_ok is false (floor-locked card)", async () => {
    const { card: floorLocked } = await openChatSingle({
      ...followUp("card-priya", "priya@acme.com", 1),
      click_only: false,
      typed_yes_ok: false,
    });
    expect(within(floorLocked).queryByText("Or type “yes” in chat")).toBeNull();
  });

  it("does not show the typed yes hint on Needs you cards", async () => {
    await openNeeds([followUp("card-sam", "sam@globex.com", 1)]);
    const needsCard = await screen.findByRole("region", {
      name: "Email to sam@globex.com: Following up",
    });
    expect(within(needsCard).queryByText("Or type “yes” in chat")).toBeNull();
  });
});
