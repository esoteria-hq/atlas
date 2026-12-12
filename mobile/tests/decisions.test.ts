import { test } from "node:test";
import assert from "node:assert/strict";
import type {
  ApprovalCard,
  CardBody,
} from "../../desktop/src/contract/generated";
import { review, editsFor } from "../src/decisions/review";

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
