import { test } from "node:test";
import assert from "node:assert/strict";
import { cloud, type Profile } from "../src/connection";
import { account, invoiceLink } from "../src/cloud/account";
import { planStatus } from "../src/cloud/status";
import type { PlanView } from "../../desktop/src/contract/generated";

const profile: Profile = {
  name: "Atlas Cloud",
  kind: "cloud",
  serverUrl: cloud,
  id: "me",
  deviceId: "dev_aaaaaaaaaaaaaaaa",
  token: "example-only",
};
const paired: Profile = {
  ...profile,
  kind: "paired",
  serverUrl: "https://personal.example",
};
const data = (value: unknown, status = 200) =>
  new Response(JSON.stringify(value), { status });

test("a paired iPhone reads the local device list and never calls Cloud", async () => {
  const calls: string[] = [];
  const q = account(paired, async (url) => {
    calls.push(String(url));
    return data({
      devices: [
        {
          id: "mine",
          current: true,
          created_at: "2026-01-03T00:00:00+00:00",
          name: "Phone",
        },
      ],
      can_manage: false,
    });
  });
  assert.equal((await q.devices()).devices[0].here, true);
  await assert.rejects(q.invite());
  await assert.rejects(q.plan());
  await assert.rejects(q.billing());
  await assert.rejects(q.signOut("dev_1111111111111111"));
  await assert.rejects(q.renew(false));
  assert.deepEqual(calls, ["https://personal.example/pairing/devices"]);
});

test("the session uses the device key only on the configured origin and rejects unreadable answers", async () => {
  const q = account(profile, async (url, opts) => {
    assert.equal(url, cloud + "/account");
    assert.equal(opts?.redirect, "error");
    assert.equal(opts?.credentials, "omit");
    assert.equal(
      new Headers(opts?.headers).get("authorization"),
      "Bearer example-only",
    );
    return data({ devices: [] });
  });
  await assert.rejects(q.devices(), /isn't one this Atlas can read/);
  await assert.rejects(
    account({ ...profile, serverUrl: "https://other.invalid" }, async () => {
      throw new Error("unexpected network");
    }).devices(),
    /Cloud/,
  );
});

test("device management protects this phone and encodes only gateway device ids", async () => {
  const calls: string[] = [];
  const q = account(profile, async (url, opts) => {
    assert.equal(opts?.method, "POST");
    calls.push(String(url));
    return data({ signed_out: 1 });
  });
  await assert.rejects(q.signOut(profile.deviceId));
  await assert.rejects(q.signOut("../sign-out-others"));
  assert.equal(await q.signOut("dev_bbbbbbbbbbbbbbbb"), 1);
  assert.equal(await q.signOut("others"), 1);
  assert.deepEqual(calls, [
    cloud + "/account/devices/dev_bbbbbbbbbbbbbbbb/sign-out",
    cloud + "/account/sign-out-others",
  ]);
});

test("renewal changes send the chosen cancellation reason only when cancelling", async () => {
  const calls: unknown[] = [];
  const q = account(profile, async (url, opts) => {
    assert.equal(opts?.method, "POST");
    calls.push([url, JSON.parse(String(opts?.body))]);
    return data({ renews: String(url).endsWith("/keep"), until: 12345 });
  });
  assert.equal((await q.renew(false, "unused")).renews, false);
  assert.equal((await q.renew(true)).renews, true);
  assert.deepEqual(calls, [
    [cloud + "/account/billing/cancel", { reason: "unused" }],
    [cloud + "/account/billing/keep", {}],
  ]);
  await assert.rejects(
    account(profile, async () => data({ renews: true, until: null })).renew(
      false,
    ),
  );
});

test("payment destinations are limited to Stripe and the Atlas card page", async () => {
  const q = account(profile, async (url, opts) => {
    assert.equal(url, cloud + "/account/billing/stripe");
    assert.equal(opts?.body, JSON.stringify({ to: "card" }));
    return data({ url: "https://billing.stripe.com/p/session" });
  });
  assert.equal(
    await q.portal("card", false),
    "https://billing.stripe.com/p/session",
  );
  assert.equal(await q.portal("card", true), cloud + "/?card=1#billing");
  await assert.rejects(
    account(profile, async () =>
      data({ url: "https://billing.stripe.com.invalid/" }),
    ).portal("invoices", false),
  );
  assert.equal(
    invoiceLink("https://invoice.stripe.com/i/abc"),
    "https://invoice.stripe.com/i/abc",
  );
  for (const bad of [
    null,
    "intent:bad",
    "http://invoice.stripe.com/i/bad",
    "https://invoice.stripe.com@evil.example/",
    "https://invoice.stripe.com.invalid/i/bad",
  ])
    assert.equal(invoiceLink(bad), null);
});

test("invites only expose the actual guest link and never the user's phone page", async () => {
  const link = cloud + "/invite/abc_def-123";
  const invite = {
    link,
    phone_page: link + "/show",
    places: 5,
    places_left: 4,
    guests: [],
  };
  const q = account(profile, async (url, opts) => {
    if (opts?.method === "POST") {
      assert.equal(url, cloud + "/account/invite/email");
      return new Response(null, { status: 202 });
    }
    return data(invite);
  });
  assert.equal((await q.invite())?.link, link);
  await q.email();
  assert.equal(
    await account(
      profile,
      async () => new Response(null, { status: 404 }),
    ).invite(),
    null,
  );
  for (const bad of [
    link + "/show",
    link + "?key=secret",
    "https://bad.example/invite/abc_def-123",
  ])
    await assert.rejects(
      account(profile, async () => data({ ...invite, link: bad })).invite(),
    );
});

test("the plan distinguishes renewal, access ending, expired data and a failed payment", () => {
  const plan: PlanView = {
    kind: "paid",
    price: "$259 a month",
    plan: "ok",
    until: 1800000000,
    since: null,
    kept_until: null,
    works_until: null,
    payment_failed: false,
    renews: true,
    ended_at: null,
    can_pay: true,
    manage: "/plan",
  };
  assert.match(planStatus(plan), /Renews on/);
  assert.match(planStatus({ ...plan, renews: false }), /Ends on/);
  assert.match(
    planStatus({ ...plan, kind: "free", renews: false }),
    /Free until/,
  );
  assert.match(
    planStatus({ ...plan, payment_failed: true, works_until: 1800012345 }),
    /Update your card/,
  );
  assert.match(
    planStatus({ ...plan, plan: "locked", kept_until: 1800123456 }),
    /kept until/,
  );
  assert.match(
    planStatus({ ...plan, plan: "no-plan", kind: null }),
    /No active plan/,
  );
});
