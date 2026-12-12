import { test } from "node:test";
import assert from "node:assert/strict";
import { review, editsFor, meetingTime } from "../src/decisions/review";
import { choices, decide, receipt, pendingKey } from "../src/decisions/actions";
import type { EngineClient } from "../src/engine";
import { createStorage } from "../src/cache";
import { EngineError } from "../../desktop/src/shared/engine-answers";
import { partition, changed, draftPreview } from "../src/decisions/queue";
import type {
  ApprovalCard,
  CardBody,
} from "../../desktop/src/contract/generated";

const reply: CardBody = {
  kind: "email.send",
  email: {
    to: ["sam@example.com"],
    cc: [],
    bcc: ["notes@example.com"],
    subject: "Re: update",
    thread_id: "thread",
    body: "First draft",
    attached: [
      { name: "memo", size: 2345, source: "file" },
      { name: "plan", size: null, source: "email" },
    ],
  },
};

test("the queue fits a spaced draft into a preview and review keeps each paragraph", () => {
  const text = "Hi Priya,\r\n\r\nThursday at 2 works.\n\nBest,\nDana";
  const draft: CardBody = {
    ...reply,
    email: { ...reply.email, body: text },
  };
  assert.equal(draftPreview(text), "Hi Priya, Thursday at 2 works. Best, Dana");
  assert.equal(review(draft).lines.find((l) => l.key === "body")?.value, text);
});

test("a reply keeps its thread subject, Bcc, and untouched attachments", () => {
  const view = review(reply);
  assert.ok(view.lines.some((line) => line.value === "notes@example.com"));
  assert.equal(
    view.lines.find((line) => line.label === "Subject")?.key,
    undefined,
  );
  assert.deepEqual(editsFor(reply, { body: "First draft" }), undefined);
  assert.deepEqual(
    editsFor(
      reply,
      { body: "Second draft", to: "a@b.org, c@d.org", subject: "oops" },
      [0],
    ),
    { body: "Second draft", to: ["a@b.org", "c@d.org"], files: [1] },
  );
});

test("a cancellation cannot edit invitees and a partial calendar note stays read only", () => {
  const calendar = {
    title: "Sync",
    start: "2027-01-02T10:00:00Z",
    end: "2027-01-02T10:30:00Z",
    location: "Office",
    attendees: ["sam@example.org"],
    description: "Partial",
    notes_cut: true,
    response: null,
  };
  assert.equal(
    editsFor(
      { kind: "calendar.change", calendar: { ...calendar, action: "cancel" } },
      { title: "Update" },
    ),
    undefined,
  );
  assert.deepEqual(
    editsFor(
      { kind: "calendar.change", calendar: { ...calendar, action: "update" } },
      { title: "Update", description: "erase" },
    ),
    { title: "Update" },
  );
});

test("browser edits preserve labels, and requests expose the full method, URL, and body", () => {
  const browser: CardBody = {
    kind: "browser.send",
    browser: {
      site: "example.org",
      url: "https://example.org",
      title: "Example",
      button: "Submit",
      fields: [{ label: "Full name", value: "Jo" }],
    },
  };
  assert.deepEqual(editsFor(browser, { "Full name": "Jo Li" }), {
    fields: { "Full name": "Jo Li" },
  });
  for (const kind of [
    "google.request",
    "microsoft.request",
    "tool.request",
  ] as const) {
    const request = {
      app: "Drive",
      method_id: "files.delete",
      http_method: "DELETE",
      url: "https://example.org/1",
      body: '{"ok":true}',
    };
    const words = review({ kind, request })
      .lines.map((line) => line.value)
      .join(" ");
    for (const field of Object.values(request))
      assert.ok(words.includes(field));
  }
});

const card: ApprovalCard = {
  id: "mail",
  session_id: "abc",
  kind: "email.send",
  body: reply,
  account: "me@example.com",
  place: "approvals",
  summary: "Email Sam",
  status: "pending",
  lifecycle: { status: "pending" },
  click_only: false,
  edited: false,
  category: "grow",
  proposed_at: 123,
  yes_word: "Send",
  content_revision: 3,
};
function context(
  request: (method: string, params: unknown) => Promise<unknown>,
) {
  return {
    cache: createStorage(),
    engine: { request } as Pick<EngineClient, "request">,
  };
}

test("only awaiting cards can be acted upon and paid approvals need a passkey", () => {
  const allowed = (changes: Partial<ApprovalCard>) =>
    choices({ ...card, ...changes });
  assert.deepEqual(
    allowed({ status: "unknown", lifecycle: { status: "unknown" } }),
    [],
  );
  assert.deepEqual(
    allowed({ lifecycle: { status: "pending", set_aside_until: 123 } }),
    ["back_now"],
  );
  assert.equal(allowed({ place: "chat" }).includes("not_now"), false);
  assert.equal(
    allowed({ review_problem: "Outdated" }).includes("approve"),
    false,
  );
  assert.deepEqual(
    allowed({
      charge: { shop: "Store", method: "Card", amount: "USD 10.00" },
      always_allow: true,
    }),
    ["dismiss", "not_now"],
  );
  assert.ok(
    allowed({
      status: "failed",
      lifecycle: { status: "failed", stuck: true },
    }).includes("try_again"),
  );
});

test("a dropped answer keeps the decision ID across a second press and recovery is read only", async () => {
  const calls: unknown[] = [];
  const client = context(async (method, p) => {
    calls.push([method, p]);
    if (method === "approval.decide")
      throw new EngineError(null, "Disconnected");
    return { card: { ...card, status: "sending" } };
  });
  await assert.rejects(
    decide(client, [card], "approve", "uuid", { body: "Edited" }),
  );
  await assert.rejects(decide(client, [card], "approve", "duplicate"));
  assert.equal(client.cache.get(pendingKey(card.id)), "uuid");
  assert.equal((await receipt(client, card.id))?.card?.status, "sending");
  assert.equal(client.cache.get(pendingKey(card.id)), null);
  assert.deepEqual(calls, [
    [
      "approval.decide",
      {
        decision_id: "uuid",
        approval_id: "mail",
        decision: "approve",
        by: "pressed",
        expected_revision: 3,
        edits: { body: "Edited" },
      },
    ],
    ["approval.decision_status", { decision_id: "uuid" }],
  ]);
});

test("a refusal clears only that identity and a group addresses exactly the reviewed revisions", async () => {
  const client = context(async (method, params) => {
    if (method === "approval.decide")
      throw new EngineError(-32602, "Review again");
    assert.equal(method, "approval.decide_all");
    assert.deepEqual(params, {
      decision_id: "uuid",
      decision: "approve",
      cards: [
        { approval_id: "mail", expected_revision: 3 },
        { approval_id: "next", expected_revision: 1 },
      ],
    });
    return {
      cards: [card],
      left: [{ approval_id: "next", problem: "Changed" }],
    };
  });
  await assert.rejects(
    decide(client, [card], "approve", "one"),
    /Review again/,
  );
  assert.equal(client.cache.get(pendingKey(card.id)), null);
  const group = [
    { ...card, group: "g" },
    { ...card, id: "next", group: "g", content_revision: 1 },
  ];
  const result = await decide(client, group, "approve", "uuid");
  assert.deepEqual(result.left, [{ approval_id: "next", problem: "Changed" }]);
  await assert.rejects(
    decide(
      client,
      [group[0], { ...group[1], group: "other" }],
      "approve",
      "two",
    ),
  );
});

test("the queue keeps active chat approvals, set-aside cards and receipts separate", () => {
  const chat: ApprovalCard = { ...card, place: "chat" };
  const saved: ApprovalCard = {
    ...card,
    id: "later",
    lifecycle: { status: "pending", set_aside_until: 123 },
  };
  const sent: ApprovalCard = {
    ...card,
    id: "done",
    status: "sent",
    lifecycle: { status: "sent" },
  };
  const pending: ApprovalCard = { ...card, id: "done", state_revision: 1 };
  const newer = { ...sent, state_revision: 2 };
  assert.deepEqual(partition([chat, newer, pending], [saved]), {
    waiting: [chat],
    aside: [saved],
    recent: [newer],
  });
  assert.equal(changed([chat], [{ ...chat, content_revision: 4 }]), true);
  assert.equal(changed([chat], [{ ...chat, id: "different" }]), true);
  assert.equal(changed([chat], [{ ...chat }]), false);
});

test("the queue uses the meeting’s zone, and an all-day event keeps its date", () => {
  const at = "2027-01-02T03:30:00Z";
  const local = meetingTime(at, { zone: "America/Los_Angeles" });
  assert.match(local, /Jan 1/);
  assert.match(local, /7:30/);
  assert.match(
    meetingTime(at, { zone: "America/Los_Angeles", all_day: true }),
    /Jan 2/,
  );
  assert.equal(meetingTime("time pending", {}), "time pending");
});
