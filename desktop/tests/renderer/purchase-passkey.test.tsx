// Approving a purchase with this computer's passkey: every card that
// spends says what it spends once, with its yes and Deny. Its yes
// with no passkey here offers to add one, then asks Touch ID; Touch ID signs the engine's challenge
// and the yes goes with the signature; cancelling Touch ID pays nothing; and at the website, which
// has no passkey, nothing is paid.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, CardCharge, CreditSpend } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakePasskeyBridge } from "./fake-passkeys";
import { engineDoes, messageBox } from "./open-session";
import { openMainWindow } from "./open-main-window";

const CHARGE: CardCharge = { shop: "Apollo", amount: "200 credits", method: "Your Apollo credits" };

const EMAILS: CreditSpend = {
  app: "Apollo",
  action: "Get work emails",
  prospect_list: "Sustainability heads",
  count: 200,
  most: 200,
  unit: "people",
  credits_each: 1,
  estimated_credits: 200,
  balance: 1250,
  left_out: 0,
  warnings: [],
  outcome: null,
};

const SPEND: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "credits.spend",
  account: "rowan@example.com",
  summary: "Get emails from Apollo for “Sustainability heads”",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  browser: null,
  finance: null,
  purchase: null,
  spend: EMAILS,
  app_action: null,
  app_launch: null,
  campaign: null,
  proposed_at: 1_791_558_000,
  click_only: true,
  charge: CHARGE,
  yes_word: "Spend credits",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: SPEND.summary });

async function proposed(passkey: FakePasskeyBridge | null, failed = false) {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({
    engine,
    bridge: { passkey: passkey?.bridge },
  });
  await user.type(messageBox(), "Get their emails{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", {
      ...structuredClone(SPEND),
      session_id: run.sessionId,
      ...(failed ? { status: "failed", stuck: true, problem: "Apollo was unavailable." } : {}),
    });
    run.complete("It waits for your yes.");
  });
  return { engine, user };
}

describe("a card that spends", () => {
  it("enrolls a new computer's passkey before retrying a failed purchase", async () => {
    const passkey = new FakePasskeyBridge();
    const { engine, user } = await proposed(passkey, true);

    await user.click(within(card()).getByRole("button", { name: "Try again" }));
    await user.click(await within(card()).findByRole("button", { name: "Add passkey" }));

    await waitFor(() => expect(engine.cards.get("card-1")?.status).toBe("sending"));
    expect(passkey.signed).toHaveLength(1);
    expect(engine.decisions.at(-1)).toMatchObject({
      decision: "try_again",
      passkey: { challenge_id: "challenge-1" },
    });
  });

  it("says what it spends once, with no shop, amount or payment lines, with its yes and Deny", async () => {
    await proposed(new FakePasskeyBridge());

    expect(card()).toHaveTextContent("Sustainability heads · about 200 credits of your 1,250");
    expect(card()).not.toHaveTextContent("Shop Apollo");
    expect(card()).not.toHaveTextContent("Pay with Your Apollo credits");
    expect(within(card()).getByRole("button", { name: "Spend credits" })).toBeVisible();
    expect(within(card()).getByRole("button", { name: "Deny" })).toBeVisible();
    expect(within(card()).queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("with no passkey here, offers to add one, then asks Touch ID and pays", async () => {
    const passkey = new FakePasskeyBridge();
    const { engine, user } = await proposed(passkey);

    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));

    await waitFor(() =>
      expect(card()).toHaveTextContent(
        "No passkeys yet. Add one to approve purchases from this computer.",
      ),
    );
    expect(engine.cards.get("card-1")?.status).toBe("pending");
    await user.click(within(card()).getByRole("button", { name: "Add passkey" }));

    await waitFor(() => expect(engine.cards.get("card-1")?.status).toBe("sending"));
    expect(engine.passkeys.registered.get("this-mac")).toBe("cHVibGljLWtleQ==");
    expect(passkey.signed).toHaveLength(1);
    expect(engine.decisions.at(-1)).toMatchObject({
      approval_id: "card-1",
      decision: "approve",
      by: "pressed",
      passkey: { challenge_id: "challenge-1" },
    });
  });

  it("gives Add passkey back when making the passkey fails, and a second press pays", async () => {
    const passkey = new FakePasskeyBridge();
    const { engine, user } = await proposed(passkey);
    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));
    passkey.breaking = true;

    await user.click(await within(card()).findByRole("button", { name: "Add passkey" }));

    await waitFor(() =>
      expect(within(card()).getByRole("button", { name: "Add passkey" })).toBeEnabled(),
    );
    expect(card()).toHaveTextContent("This computer couldn't make a passkey, so nothing was paid.");
    expect(engine.cards.get("card-1")?.status).toBe("pending");

    passkey.breaking = false;
    await user.click(within(card()).getByRole("button", { name: "Add passkey" }));
    await waitFor(() => expect(engine.cards.get("card-1")?.status).toBe("sending"));
  });

  it("with a passkey, Touch ID signs and it pays at once", async () => {
    const passkey = new FakePasskeyBridge();
    passkey.made = true;
    const { engine, user } = await proposed(passkey);
    engine.passkeys.registered.set("this-mac", "cHVibGljLWtleQ==");

    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));

    await waitFor(() => expect(engine.cards.get("card-1")?.status).toBe("sending"));
    expect(card()).not.toHaveTextContent("No passkeys yet");
  });

  it("pays nothing when the user cancels Touch ID", async () => {
    const passkey = new FakePasskeyBridge();
    passkey.made = true;
    passkey.cancelling = true;
    const { engine, user } = await proposed(passkey);
    engine.passkeys.registered.set("this-mac", "cHVibGljLWtleQ==");

    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));

    await waitFor(() =>
      expect(within(card()).getByRole("alert")).toHaveTextContent(
        "Touch ID was cancelled, so nothing was paid.",
      ),
    );
    expect(engine.cards.get("card-1")?.status).toBe("pending");
    expect(engine.decisions.every((decision) => !decision.passkey)).toBe(true);
  });

  it("pays nothing where there is no passkey, as at the website", async () => {
    const { engine, user } = await proposed(null);

    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));

    await waitFor(() =>
      expect(within(card()).getByRole("alert")).toHaveTextContent(
        "Approve purchases in the Atlas app on your computer: nothing was paid.",
      ),
    );
    expect(engine.cards.get("card-1")?.status).toBe("pending");
  });
});
