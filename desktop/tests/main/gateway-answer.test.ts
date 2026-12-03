// Reading the gateway's account answers: a whole answer only in its contract's shape, an answer's
// fields, none for an answer that isn't an object of fields, and the gateway's words for a refusal
// only when they are text.
import { describe, expect, it } from "vitest";
import {
  type AccountView,
  isAccountSignOutResult,
  isAccountView,
  isBillingView,
  isPlanView,
  type PlanView,
} from "../../src/contract/generated";
import { answerOf, contractAnswer, refusalOf } from "../../src/shared/gateway-answer";

const answer = (body: string) => new Response(body, { status: 400 });

describe("an answer's fields", () => {
  it("are the object the gateway sent", async () => {
    expect(await answerOf(answer(JSON.stringify({ error: "Plan locked" })))).toEqual({
      error: "Plan locked",
    });
  });

  it.each([
    ["no answer", null],
    ["not JSON", answer("<html>Bad gateway</html>")],
    ["null", answer("null")],
    ["a list", answer('["Plan locked"]')],
    ["text", answer('"Plan locked"')],
    ["nothing", answer("")],
  ])("are none for an answer that isn't an object of fields: %s", async (_, response) => {
    expect(await answerOf(response)).toEqual({});
  });
});

describe("the gateway's words for a refusal", () => {
  it("are its error, when that is text", () => {
    expect(refusalOf({ error: "Plan locked" })).toBe("Plan locked");
  });

  it.each([
    ["no error", {}],
    ["an error that isn't text", { error: { code: "locked" } }],
    ["a null error", { error: null }],
  ])("are none otherwise: %s", (_, body) => {
    expect(refusalOf(body)).toBeUndefined();
  });
});

const ACCOUNT: AccountView = {
  email: "rowan@example.com",
  signed_in_with: "google",
  devices: [
    {
      id: "dev-1",
      kind: "desktop",
      label: "Rowan's MacBook Pro",
      signed_in_at: 1_791_558_000,
      last_seen: 1_791_559_000,
      here: true,
    },
  ],
  shared_key: false,
  mac_app: null,
};

const PLAN: PlanView = {
  plan: "ok",
  kind: "paid",
  until: 1_794_000_000,
  since: 1_791_558_000,
  kept_until: null,
  ended_at: null,
  renews: true,
  payment_failed: false,
  works_until: null,
  manage: "https://atlas.esoteria.ai/plan",
  price: "$259/mo",
  can_pay: true,
};

const json = (body: unknown) => new Response(JSON.stringify(body));

describe("a whole contract answer", () => {
  it("is the answer, in its contract's shape", async () => {
    expect(await contractAnswer(json(ACCOUNT), isAccountView)).toEqual(ACCOUNT);
    expect(await contractAnswer(json(PLAN), isPlanView)).toEqual(PLAN);
    const billing = {
      card: { brand: "visa", last4: "4242" },
      invoices: [{ id: "in_1", at: 1_791_558_000, amount: "$259.00", paid: true, url: null }],
      can_manage: true,
      answered: true,
      card_box: false,
    };
    expect(await contractAnswer(json(billing), isBillingView)).toEqual(billing);
    expect(await contractAnswer(json({ signed_out: 2 }), isAccountSignOutResult)).toEqual({
      signed_out: 2,
    });
  });

  it("takes fields a newer gateway sends beside the contract's", async () => {
    const newer = { ...PLAN, paused_until: null };
    expect(await contractAnswer(json(newer), isPlanView)).toEqual(newer);
  });

  it.each([
    ["a field missing", { ...ACCOUNT, shared_key: undefined }],
    ["a field of another type", { ...ACCOUNT, email: 7 }],
    ["a word the contract doesn't name", { ...ACCOUNT, signed_in_with: "github" }],
    ["a list that isn't one", { ...ACCOUNT, devices: "none" }],
    ["a list item of another shape", { ...ACCOUNT, devices: [{ id: "dev-1" }] }],
    ["not an object", [ACCOUNT]],
  ])("rejects an answer outside its contract, as for a refusal: %s", async (_, body) => {
    await expect(contractAnswer(json(body), isAccountView)).rejects.toThrow(
      "The server's answer isn't one this Atlas can read.",
    );
  });

  it("rejects a body that isn't JSON, so the caller fails as for a refusal", async () => {
    await expect(
      contractAnswer(new Response("<html>Bad gateway</html>"), isAccountView),
    ).rejects.toThrow();
  });
});
