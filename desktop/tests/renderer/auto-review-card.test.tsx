// An Auto Review card in Atlas's reply and on Approvals: the blocked action, its keys, a failed
// review.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, AutoReviewBlock } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, messageBox, openSettled } from "./open-session";
import { openMainWindow, cardOf, reachAtlas } from "./open-main-window";

const RULE = "Update deal stages in HubSpot when the user asks";

const BLOCK: AutoReviewBlock = {
  reason: "This moves the Acme pilot to Contract sent. Nobody asked for that change.",
  rule: RULE,
  review_failed: false,
  why_failed: null,
  app: "CRM",
  lines: [
    { label: "Record", value: "companies/acme.md#Acme pilot" },
    { label: "Changes", value: '{"stage": "Contract sent"}' },
  ],
};

const blocked = (block: AutoReviewBlock): ApprovalCard => ({
  id: "card-1",
  session_id: "session-1",
  kind: "auto_review.action",
  account: "maya@northwind.io",
  summary: "Change Acme pilot in HubSpot: stage to Contract sent",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "auto_review.action", auto_review: block },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Allow once",
  place: "approvals",
  category: "answer",
});

const card = () => screen.getByRole("region", { name: cardOf(blocked(BLOCK).summary) });

async function proposed(block: AutoReviewBlock = BLOCK, more: Partial<ApprovalCard> = {}) {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine });
  reachAtlas();
  await user.type(messageBox(), "Move the Acme pilot to Contract sent{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", {
      ...structuredClone(blocked(block)),
      ...more,
      session_id: run.sessionId,
    });
    run.complete("It waits for your Allow.");
  });
  return { engine, user };
}

describe("an Auto Review card", () => {
  it("shows the action, its Auto Review reason, the Always allow rule preview, and Deny, Always allow and Allow once", async () => {
    await proposed();

    expect(within(card()).getByText("Acme pilot")).toBeVisible();
    expect(card()).toHaveTextContent("Where Acme pilot");
    expect(card()).toHaveTextContent("Change stage to Contract sent");
    expect(card()).not.toHaveTextContent("companies/acme.md");
    expect(card()).toHaveTextContent(`Paused because ${BLOCK.reason}`);
    expect(card()).toHaveTextContent(`Always allow will save “${RULE}”`);
    expect(
      within(card()).queryByRole("region", { name: cardOf("Adding to your Allow rules") }),
    ).toBeNull();
    expect(card()).not.toHaveTextContent("covers the rest of this request");
    const keys = within(card())
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(keys.slice(-3)).toEqual(["Deny", "Always allow", "Allow once"]);
  });

  it("hides the rule preview once settled and keeps the saved rule box only when Always allow was chosen", async () => {
    await proposed(BLOCK, {
      status: "sent",
      lifecycle: { status: "sent", always_allowed: true },
    });

    await openSettled(card());
    expect(card()).not.toHaveTextContent("Always allow will save");
    expect(
      within(card()).getByRole("region", { name: cardOf("Added to your Allow rules") }),
    ).toHaveTextContent(RULE);
  });

  it("sends Always allow as its own decision", async () => {
    const { engine, user } = await proposed();

    await user.click(within(card()).getByRole("button", { name: "Always allow" }));

    await waitFor(() => expect(engine.cards.get("card-1")?.status).toBe("sending"));
    expect(engine.decisions.at(-1)).toMatchObject({
      approval_id: "card-1",
      decision: "always_allow",
      by: "pressed",
    });
  });

  it("allows it once with Allow once", async () => {
    const { engine, user } = await proposed();

    await user.click(within(card()).getByRole("button", { name: "Allow once" }));

    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("approve"));
  });

  it("denies it with Deny", async () => {
    const { engine, user } = await proposed();

    await user.click(within(card()).getByRole("button", { name: "Deny" }));

    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("dismiss"));
  });

  it("is titled with the app and what it does there, as the engine names it", async () => {
    await proposed(BLOCK, { heading: "Allow Atlas to make changes in HubSpot?" });

    expect(
      within(card()).getByRole("heading", { name: "Allow Atlas to make changes in HubSpot?" }),
    ).toBeVisible();
  });

  it("says the user's Ask first rule paused it, naming the rule", async () => {
    const ask = "Always ask before changing a deal stage";
    await proposed(
      { ...BLOCK, rule: null, reason: `Your Ask first rule “${ask}” asks you first.` },
      { paused_by_rule: ask },
    );

    expect(
      within(card()).getByRole("region", { name: cardOf("Paused by your Ask first rule") }),
    ).toHaveTextContent(ask);
    expect(card()).not.toHaveTextContent("asks you first.");
    expect(within(card()).queryByRole("button", { name: "Always allow" })).toBeNull();
  });

  it("shows a command on the cloud computer as code, exactly as it would run", async () => {
    await proposed({
      ...BLOCK,
      app: "Cloud computer",
      lines: [
        { label: "Command", value: "rm -rf work/old" },
        { label: "Description", value: "Clears last week's files." },
      ],
    });

    expect(within(card()).getByLabelText("Command")).toHaveTextContent("rm -rf work/old");
    expect(within(card()).getByLabelText("Command").tagName).toBe("PRE");
    expect(card()).toHaveTextContent("Description Clears last week's files.");
  });

  it.each(["Cloud computer", "Mac", "PC", "Windows", "Linux", "Computer"])(
    "shows hidden and bidi Unicode pills on %s Auto Review command cards",
    async (app) => {
      await proposed(
        {
          ...BLOCK,
          app,
          lines: [
            { label: "Command", value: "echo\u00a0\u202eok\u200b" },
            { label: "Folder", value: "~" },
          ],
        },
        { id: `card-${app}`, summary: `Run command in ${app}` },
      );
      const region = screen.getByRole("region", { name: cardOf(`Run command in ${app}`) });
      const pre = within(region).getByLabelText("Command");
      expect(pre.tagName).toBe("PRE");
      expect(pre).toHaveAttribute("dir", "ltr");
      const escapes = [...pre.querySelectorAll('[data-local-tool-escape="true"]')].map(
        (node) => node.textContent,
      );
      expect(escapes).toEqual(["U+00A0", "U+202E", "U+200B"]);
      expect(pre.textContent).not.toContain("\u202e");
    },
  );

  it("offers no Always allow when the reviewer suggested no rule, says Allow, and says a failed review", async () => {
    const { engine, user } = await proposed(
      { ...BLOCK, rule: null, review_failed: true, why_failed: null },
      { yes_word: "Allow" },
    );

    expect(within(card()).getByText("Auto Review couldn't check this one.")).toBeVisible();
    expect(card()).not.toHaveTextContent("Paused because");
    expect(card()).not.toHaveTextContent("Always allow will save");
    expect(within(card()).queryByRole("button", { name: "Always allow" })).toBeNull();
    expect(within(card()).queryByRole("button", { name: "Allow once" })).toBeNull();
    await user.click(within(card()).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("approve"));
  });

  it("says why Auto Review couldn't check this one", async () => {
    await proposed(
      { ...BLOCK, rule: null, review_failed: true, why_failed: "Its model was busy." },
      { yes_word: "Allow" },
    );

    expect(
      within(card()).getByText("Auto Review couldn't check this one. Its model was busy."),
    ).toBeVisible();
  });

  it("shows website attribution, Needs approval pause label, and U+XXXX pills on non-command fields", async () => {
    await proposed(
      {
        ...BLOCK,
        site: "stripe.com",
        lines: [{ label: "Target", value: "Submit\u202epayment" }],
      },
      { pause_source: "needs_approval" },
    );

    expect(card()).toHaveTextContent("Website");
    expect(card()).toHaveTextContent("stripe.com");
    expect(within(card()).getByText("Paused by your Needs approval setting")).toBeVisible();
    expect(within(card()).getByRole("button", { name: "Edit setting" })).toBeVisible();
    const escapes = [...card().querySelectorAll('[data-local-tool-escape="true"]')].map(
      (node) => node.textContent,
    );
    expect(escapes).toEqual(["U+202E"]);
  });
});
