// An email or Slack draft card's approval menu, Grok Bot's "Needs approval ▾" at the left of its
// keys (`.scratch/card-parity/issues/07-draft-card.md`; words from the design page): Allow these
// recipients rides with the user's Send and is added to the Allow rules only once the send went,
// the card saying which; Send without a draft turns the account's drafts off and leaves this card
// waiting; Manage rules opens Settings. A card a block brought the user says no Auto Review reason,
// and one the user's own Ask first rule paused has no menu.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { engineDoes, messageBox } from "./open-session";
import { openMainWindow, settingsTo } from "./open-main-window";

const RULE = "Send emails from vivek@esoteria.ai to sam@acme.com without a draft card";

const DRAFT: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  place: "chat",
  kind: "email.send",
  account: "vivek@esoteria.ai",
  summary: "Email to sam@acme.com: Follow-up",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@acme.com"],
    cc: [],
    bcc: [],
    subject: "Follow-up",
    body: "Hi Sam,\n\nChecking in on the pilot.",
    thread_id: null,
    attached: [],
    replying_to: null,
  },
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: null,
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
  yes_word: "Send",
  draft_mode: "draft",
  draft_rule: RULE,
  draft_rule_saved: false,
};

const card = () => screen.getByRole("region", { name: DRAFT.summary });
const menu = (name = "Needs approval") => within(card()).getByRole("button", { name });

async function proposed(given: Partial<ApprovalCard> = {}) {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
  await user.type(messageBox(), "Email Sam a follow-up{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", { ...structuredClone(DRAFT), ...given, session_id: run.sessionId });
    run.complete("It waits for your Send.");
  });
  return { engine, user };
}

describe("a draft card's keys", () => {
  it("are Discard, Save draft and Send, with Needs approval on the left and no Edit", async () => {
    await proposed();

    const keys = within(card())
      .getAllByRole("button")
      .map((key) => key.textContent);
    expect(keys.slice(-4)).toEqual(["Needs approval", "Discard", "Save draft", "Send"]);
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
  });
});

describe("a draft card's Needs approval menu", () => {
  it("offers Allow these recipients, Needs approval (chosen), Send without a draft and Manage rules", async () => {
    const { user } = await proposed();

    await user.click(menu());

    const choices = screen.getAllByRole("menuitemradio");
    expect(choices.map((choice) => choice.textContent)).toEqual([
      "Allow these recipients",
      "Needs approval",
      "Send without a draft",
    ]);
    expect(screen.getByRole("menuitemradio", { name: "Needs approval" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(screen.getByRole("menuitem", { name: "Manage rules" })).toBeVisible();
  });

  it("offers no Allow these recipients on a draft reaching no one it can name", async () => {
    const { user } = await proposed({ draft_rule: null });

    await user.click(menu());

    expect(screen.queryByRole("menuitemradio", { name: "Allow these recipients" })).toBeNull();
  });

  it("adds Allow these recipients only once the Send went, and the card says so", async () => {
    const { engine, user } = await proposed();

    await user.click(menu());
    await user.click(screen.getByRole("menuitemradio", { name: "Allow these recipients" }));

    expect(menu("Allow these recipients")).toBeVisible();
    expect(
      within(card()).getByRole("region", { name: "Adding to your Allow rules" }),
    ).toHaveTextContent(RULE);
    // Nothing is saved by choosing it.
    expect(engine.autoReview.rules).toEqual([]);
    expect(engine.draftModes.rulesSaved).toEqual([]);

    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({ decision: "approve", allow_recipients: true }),
      ]),
    );
    expect(engine.autoReview.rules).toEqual([]);
    await engineDoes(() => engine.settleCard("card-1", "sent"));

    await waitFor(() =>
      expect(card()).toHaveTextContent("sam@acme.com · Added to your Allow rules"),
    );
    await settingsTo(user, "Auto-review");
    const rules = await screen.findByRole("table", { name: "Your rules" });
    expect(within(rules).getByRole("row", { name: new RegExp(RULE) })).toHaveTextContent("Allow");
  });

  it("shows the rule for the recipients typed, and saves exactly that sentence once it went", async () => {
    const { engine, user } = await proposed();
    const typed =
      "Send emails from vivek@esoteria.ai to sam@acme.com and priya@acme.com without a draft card";
    await user.click(menu());
    await user.click(screen.getByRole("menuitemradio", { name: "Allow these recipients" }));

    await user.click(within(card()).getByRole("button", { name: "Add Cc" }));
    await user.type(within(card()).getByRole("combobox", { name: "Cc" }), "priya@acme.com");

    const box = within(card()).getByRole("region", { name: "Adding to your Allow rules" });
    await waitFor(() => expect(box).toHaveTextContent(typed));
    await user.click(within(card()).getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(engine.decisions).toEqual([
        expect.objectContaining({ allow_recipients: true, edits: { cc: ["priya@acme.com"] } }),
      ]),
    );
    await engineDoes(() => engine.settleCard("card-1", "sent"));
    await waitFor(() => expect(engine.autoReview.rules.map((rule) => rule.text)).toEqual([typed]));
  });

  it("says Allow these recipients wasn't added when the send didn't go", async () => {
    const { engine, user } = await proposed();
    await user.click(menu());
    await user.click(screen.getByRole("menuitemradio", { name: "Allow these recipients" }));
    await user.click(within(card()).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));

    await engineDoes(() => engine.settleCard("card-1", "failed", "Gmail refused it."));

    await waitFor(() =>
      expect(card()).toHaveTextContent("Not added to your Allow rules, as it didn't send"),
    );
    expect(engine.autoReview.rules).toEqual([]);
  });

  it("sends with no rule once Needs approval is chosen again", async () => {
    const { engine, user } = await proposed();
    await user.click(menu());
    await user.click(screen.getByRole("menuitemradio", { name: "Allow these recipients" }));
    await user.click(menu("Allow these recipients"));
    await user.click(screen.getByRole("menuitemradio", { name: "Needs approval" }));

    expect(within(card()).queryByRole("region", { name: "Adding to your Allow rules" })).toBeNull();
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(engine.decisions[0]?.allow_recipients).toBeUndefined();
  });

  it("falls back to Needs approval, saying why, when the recipients typed can't be allowed", async () => {
    const { engine, user } = await proposed();
    await user.click(menu());
    await user.click(screen.getByRole("menuitemradio", { name: "Allow these recipients" }));

    const many = Array.from({ length: 10 }, (_, n) => `guest${n}@acme.com`).join(", ");
    await user.click(within(card()).getByRole("button", { name: "Add Cc" }));
    // Pasted: typed, its 170 keys each drew the card again, over a second of the test's five.
    await user.click(within(card()).getByRole("combobox", { name: "Cc" }));
    await user.paste(many);

    await waitFor(() =>
      expect(within(card()).getByRole("status")).toHaveTextContent(
        "Can't allow these recipients: more than 10 people.",
      ),
    );
    expect(menu("Needs approval")).toBeVisible();
    expect(within(card()).queryByRole("region", { name: "Adding to your Allow rules" })).toBeNull();
    await user.click(within(card()).getByRole("button", { name: "Send" }));

    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(engine.decisions[0]?.allow_recipients).toBeUndefined();
  });

  it("turns the account's drafts off with Send without a draft and still waits for Send", async () => {
    const { engine, user } = await proposed();

    await user.click(menu());
    await user.click(screen.getByRole("menuitemradio", { name: "Send without a draft" }));

    await waitFor(() => expect(engine.draftModes.asked).toEqual(["card-1"]));
    await waitFor(() => expect(menu("Send without a draft")).toBeVisible());
    expect(engine.cards.get("card-1")?.status).toBe("pending");
    expect(engine.decisions).toEqual([]);
    expect(within(card()).getByRole("button", { name: "Send" })).toBeVisible();
  });

  it("opens Settings with Manage rules", async () => {
    const { user } = await proposed();

    await user.click(menu());
    await user.click(screen.getByRole("menuitem", { name: "Manage rules" }));

    expect(await screen.findByRole("heading", { name: "Auto-review" })).toBeVisible();
  });

  it("isn't on a card that isn't a draft", async () => {
    await proposed({ draft_mode: null });

    expect(within(card()).queryByRole("button", { name: "Needs approval" })).toBeNull();
  });
});

describe("why a draft card waits", () => {
  it("says no Auto Review reason on a card a block brought the user, as Grok Bot's draft says none", async () => {
    await proposed({
      auto_review_reason: "Nobody asked to send this to Sam without a draft.",
    });

    expect(card()).not.toHaveTextContent("Auto Review held it");
    expect(card()).not.toHaveTextContent("Nobody asked to send this to Sam without a draft.");
    expect(within(card()).getByRole("button", { name: "Send" })).toBeVisible();
  });

  it("shows the user's Ask first rule that paused it, Not now, and no menu", async () => {
    const ask = "Always ask before emailing a client";
    await proposed({
      auto_review_reason: `Your Ask first rule “${ask}” asks you first.`,
      paused_by_rule: ask,
    });

    // Said once, in its rule box (`paused-by-rule.test.tsx`), never as a line of its own.
    expect(
      within(card()).getByRole("region", { name: "Paused by your Ask first rule" }),
    ).toHaveTextContent(ask);
    expect(card()).not.toHaveTextContent(`“${ask}”`);
    expect(card()).not.toHaveTextContent("Auto Review held it");
    expect(within(card()).queryByRole("button", { name: "Needs approval" })).toBeNull();
    expect(within(card()).getByRole("button", { name: "Not now" })).toBeVisible();
  });
});
