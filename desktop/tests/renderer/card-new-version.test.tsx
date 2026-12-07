// A waiting card takes a new version of its draft live; over unsent edits it keeps the user's
// words in the fields they changed and takes Atlas's new version for the rest.
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type {
  ApprovalCard,
  CalendarChange,
  CardFile,
  EmailDraft,
} from "../../src/contract/generated";
import { INVITE, openApprovals } from "./approvals-world";
import { $heard, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openCard, openMainWindow, railTo } from "./open-main-window";

const ATLAS_VERSION = "Atlas's new words.";
const MINE = "My own words, not sent yet.";
const MY_SUBJECT = "Pricing, as I put it";

afterEach(() => {
  $target.set(null);
  $heard.set({});
});

async function openWith(engine: FakeEngine) {
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  return { ...page, card };
}

function newVersion(
  engine: FakeEngine,
  change: Partial<EmailDraft> = { body: ATLAS_VERSION },
): ApprovalCard {
  const now = engine.cards.get(PRICING_DRAFT.id);
  if (!now?.email) throw new Error("This fixture must contain an email.");
  const next = structuredClone(now);
  next.content_revision = (now.content_revision ?? 1) + 1;
  next.state_revision = (now.state_revision ?? 1) + 1;
  next.email = { ...now.email, ...change };
  engine.cards.set(next.id, next);
  return next;
}

async function typeMine(page: Awaited<ReturnType<typeof openWith>>) {
  await page.user.click(page.card.getByRole("textbox", { name: "Body" }));
  await page.user.clear(page.card.getByRole("textbox", { name: "Body" }));
  await page.user.type(page.card.getByRole("textbox", { name: "Body" }), MINE);
}

async function typeMySubject(page: Awaited<ReturnType<typeof openWith>>) {
  const subject = page.card.getByRole("textbox", { name: "Subject" });
  await page.user.clear(subject);
  await page.user.type(subject, MY_SUBJECT);
}

it("a stale Send is refused and the card then shows the new version, with no reload", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  newVersion(engine, { body: "Updated in another window." });

  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));

  expect(await page.card.findByText(/Updated in another window\./)).toBeInTheDocument();
  expect(engine.decisions).toMatchObject([{ expected_revision: 1 }]);
  expect(engine.cards.get(PRICING_DRAFT.id)?.status).toBe("pending");
});

it("a new version over an edited Subject keeps it and takes Atlas's new body", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMySubject(page);

  const next = newVersion(engine);
  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next });

  expect(await page.card.findByText(ATLAS_VERSION)).toBeInTheDocument();
  expect(page.card.getByRole("textbox", { name: "Subject" })).toHaveValue(MY_SUBJECT);
  expect(page.card.getByText(/^Atlas updated this draft/)).toHaveTextContent(
    /^Atlas updated this draft\. Your changes to the subject are kept\.$/,
  );
  expect(page.card.queryByRole("button", { name: "Keep your edits" })).toBeNull();
  expect(page.card.queryByRole("button", { name: "Use Atlas's version" })).toBeNull();

  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));

  expect(engine.decisions).toHaveLength(1);
  expect(engine.decisions[0]).toMatchObject({
    decision: "approve",
    expected_revision: next.content_revision,
  });
  expect(engine.decisions[0]?.edits).toEqual({ subject: MY_SUBJECT });
});

it("where Atlas changed a field the user changed too, the user's words win and it says so", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMine(page);

  const next = newVersion(engine, { body: ATLAS_VERSION, subject: "Pricing, revised" });
  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next });

  expect(await page.card.findByText(/^Atlas updated this draft/)).toHaveTextContent(
    "Atlas updated this draft. Your changes to the body are kept. It changed the body too; your words win.",
  );
  expect(page.card.getByRole("textbox", { name: "Subject" })).toHaveValue("Pricing, revised");
  expect(page.card.queryByText(ATLAS_VERSION)).toBeNull();

  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));

  expect(engine.decisions).toHaveLength(1);
  expect(engine.decisions[0]).toMatchObject({
    decision: "approve",
    expected_revision: next.content_revision,
  });
  expect(engine.decisions[0]?.edits).toEqual({ body: MINE });
});

it("make it shorter on unsent edits rewrites them, and shows the new version waiting", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMine(page);
  engine.revisions.rewrite = (card) =>
    card.email ? { ...card, email: { ...card.email, body: "My own words." } } : null;

  engine.reader.reads("make it shorter", { verb: "revise", words: "make it shorter" });
  await page.say("make it shorter");

  expect(await page.card.findByText("My own words.")).toBeInTheDocument();
  expect(engine.revisions.asked).toMatchObject([
    { words: "make it shorter", edits: { body: MINE } },
  ]);
  expect(page.card.getByRole("status")).toHaveTextContent("Changed. It waits for your yes.");
  expect(page.card.queryByText(/^Atlas updated this draft/)).toBeNull();
  expect(engine.decisions).toEqual([]);
});

it("a file the user took off stays off where a newer version moves it; Atlas's new one goes", async () => {
  const engine = new FakeEngine();
  const draft = structuredClone(PRICING_DRAFT);
  if (!draft.email) throw new Error("This fixture must contain an email.");
  draft.email.attached = [
    { name: "prices.csv", size: 12, source: "file" },
    { name: "terms.pdf", size: 40, source: "file" },
  ];
  engine.cards.set(draft.id, draft);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: draft.summary }));
  await page.user.click(card.getByRole("button", { name: "Take terms.pdf off this send" }));

  const next = newVersion(engine, {
    attached: [{ name: "chart.png", size: 9, source: "file" }, ...draft.email.attached],
  });
  engine.publish(draft.session_id, "approval.update", { card: next });

  expect(await card.findByText(/^Atlas updated this draft/)).toHaveTextContent(
    "Your changes to files are kept.",
  );
  expect(card.queryByRole("button", { name: "Take terms.pdf off this send" })).toBeNull();
  await page.user.click(card.getByRole("button", { name: /^Send/ }));

  expect(engine.decisions[0]).toMatchObject({ expected_revision: next.content_revision });
  expect(engine.decisions[0]?.edits).toEqual({ files: [0, 1] });
});

it("typing goes on while a newer version arrives: every word and the focus stay", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await page.user.click(page.card.getByRole("textbox", { name: "Body" }));
  await page.user.type(page.card.getByRole("textbox", { name: "Body" }), " abc");

  const next = newVersion(engine, { subject: "Atlas's subject" });
  await act(async () =>
    engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next }),
  );
  await page.card.findByText(/^Atlas updated this draft/);
  await page.user.keyboard(" def");

  const body = page.card.getByRole("textbox", { name: "Body" });
  expect(body).toHaveFocus();
  expect(body).toHaveValue(`${PRICING_DRAFT.email?.body ?? ""} abc def`);
  expect(page.card.getByRole("textbox", { name: "Subject" })).toHaveValue("Atlas's subject");
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions[0]).toMatchObject({ expected_revision: next.content_revision });
  expect(engine.decisions[0]?.edits).toEqual({
    body: `${PRICING_DRAFT.email?.body ?? ""} abc def`,
  });
});

it("after a restart, a file taken off before a newer version moved it is still the one off", async () => {
  const engine = new FakeEngine();
  const draft = structuredClone(PRICING_DRAFT);
  if (!draft.email) throw new Error("This fixture must contain an email.");
  draft.email.attached = [
    { name: "prices.csv", size: 12, source: "file" },
    { name: "terms.pdf", size: 40, source: "file" },
  ];
  engine.cards.set(draft.id, draft);
  let page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  let card = within(await screen.findByRole("region", { name: draft.summary }));
  await page.user.click(card.getByRole("button", { name: "Take terms.pdf off this send" }));
  const next = newVersion(engine, {
    attached: [{ name: "chart.png", size: 9, source: "file" }, ...draft.email.attached],
  });
  engine.publish(draft.session_id, "approval.update", { card: next });
  await card.findByText(/^Atlas updated this draft/);

  cleanup();
  page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  card = within(await screen.findByRole("region", { name: draft.summary }));

  expect(card.queryByRole("button", { name: "Take terms.pdf off this send" })).toBeNull();
  expect(card.queryByText(/^Atlas updated this draft/)).toBeNull();
  await page.user.click(card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions[0]?.edits).toEqual({ files: [0, 1] });
});

function earlierBuildsDraft(revision: number) {
  localStorage.setItem(
    `atlas.card-draft.${PRICING_DRAFT.id}`,
    JSON.stringify({
      editor: "legacy",
      saved_at: 1,
      revision,
      fields: {
        to: "priya@acme.com",
        cc: "",
        bcc: "",
        subject: MY_SUBJECT,
        body: PRICING_DRAFT.email?.body ?? "",
      },
      files: [],
    }),
  );
}

it("an earlier build's draft on the card's revision is kept as the fields it changed", async () => {
  earlierBuildsDraft(1);
  const engine = new FakeEngine();
  const page = await openWith(engine);
  expect(page.card.getByRole("textbox", { name: "Subject" })).toHaveValue(MY_SUBJECT);

  const next = newVersion(engine);
  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next });

  expect(await page.card.findByText(ATLAS_VERSION)).toBeInTheDocument();
  expect(page.card.getByText(/^Atlas updated this draft/)).toHaveTextContent(
    /^Atlas updated this draft\. Your changes to the subject are kept\.$/,
  );
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions[0]?.edits).toEqual({ subject: MY_SUBJECT });
});

it("an earlier build's draft on an older revision isn't applied; its words wait to be copied", async () => {
  earlierBuildsDraft(1);
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  newVersion(engine);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));

  expect(card.getByText(ATLAS_VERSION)).toBeInTheDocument();
  expect(card.getByRole("textbox", { name: "Subject" })).toHaveValue("Pricing");
  expect(card.queryByText(/^Atlas updated this draft/)).toBeNull();
  await page.user.click(card.getByText("Your unsent edits"));
  expect(
    card.getByText("From before Atlas updated this draft; they weren't applied."),
  ).toBeInTheDocument();
  expect(card.getByText(new RegExp(`subject: ${MY_SUBJECT}`))).toBeInTheDocument();
  expect(card.queryByText(/cc: /)).toBeNull();

  await page.user.click(card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions[0]?.edits ?? {}).toEqual({});
  await waitFor(() =>
    expect(localStorage.getItem(`atlas.card-draft.${PRICING_DRAFT.id}`)).toBeNull(),
  );
});

it("a newer version that arrived while the app was closed says the user's words won", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMySubject(page);
  cleanup();
  newVersion(engine, { subject: "Atlas's newer subject" });

  const reopened = await openMainWindow({ engine });
  await railTo(reopened.user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));

  expect(await card.findByText(/^Atlas updated this draft/)).toHaveTextContent(
    "Atlas updated this draft. Your changes to the subject are kept. It changed the subject too; your words win.",
  );
  expect(card.getByRole("textbox", { name: "Subject" })).toHaveValue(MY_SUBJECT);
});

const A1: CardFile = { name: "a.pdf", size: 1, source: "file" };
const A2: CardFile = { name: "a.pdf", size: 2, source: "file" };
const A3: CardFile = { name: "a.pdf", size: 3, source: "file" };

async function twoAlike(engine: FakeEngine) {
  const draft = structuredClone(PRICING_DRAFT);
  if (!draft.email) throw new Error("This fixture must contain an email.");
  draft.email.attached = [A1, A2];
  engine.cards.set(draft.id, draft);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: draft.summary }));
  return { ...page, card };
}

it("a file taken off stays off when a newer version drops another of the same name", async () => {
  const engine = new FakeEngine();
  const page = await twoAlike(engine);
  const [, second] = page.card.getAllByRole("button", { name: "Take a.pdf off this send" });
  if (!second) throw new Error("Two a.pdf files must show.");
  await page.user.click(second);

  const next = newVersion(engine, { attached: [A2] });
  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next });
  await page.card.findByText(/^Atlas updated this draft/);

  expect(page.card.queryByRole("button", { name: "Take a.pdf off this send" })).toBeNull();
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions[0]?.edits).toEqual({ files: [] });
});

it("a file taken off stays off when a newer version adds another of the same name in front", async () => {
  const engine = new FakeEngine();
  const page = await twoAlike(engine);
  const [first] = page.card.getAllByRole("button", { name: "Take a.pdf off this send" });
  if (!first) throw new Error("Two a.pdf files must show.");
  await page.user.click(first);

  const next = newVersion(engine, { attached: [A3, A1, A2] });
  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next });
  await page.card.findByText(/^Atlas updated this draft/);

  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions[0]?.edits).toEqual({ files: [0, 2] });
});

function moved(engine: FakeEngine, change: Partial<CalendarChange>): ApprovalCard {
  const now = engine.cards.get(INVITE.id);
  if (!now?.calendar) throw new Error("This fixture must contain a meeting.");
  const next = structuredClone(now);
  next.content_revision = (now.content_revision ?? 1) + 1;
  next.state_revision = (now.state_revision ?? 1) + 1;
  next.calendar = { ...now.calendar, ...change };
  engine.cards.set(next.id, next);
  return next;
}

async function openInvite() {
  const page = await openApprovals([INVITE]);
  const card = within(await openCard(page.user, INVITE.summary));
  await page.user.click(card.getByText("priya@acme.com"));
  return { ...page, card };
}

it("a meeting's editor names what it kept, and the user's words win where Atlas changed them", async () => {
  const page = await openInvite();
  await page.user.clear(page.card.getByRole("textbox", { name: "Title" }));
  await page.user.type(page.card.getByRole("textbox", { name: "Title" }), "Pricing review");

  const next = moved(page.engine, { title: "Acme pricing call", location: "Room 4" });
  page.engine.publish(INVITE.session_id, "approval.update", { card: next });

  expect(await page.card.findByText(/^Atlas updated this draft/)).toHaveTextContent(
    "Atlas updated this draft. Your changes to the title are kept. It changed the title too; your words win.",
  );
  expect(page.card.getByRole("textbox", { name: "Title" })).toHaveValue("Pricing review");
  expect(page.card.getByRole("textbox", { name: "Where" })).toHaveValue("Room 4");
  await page.user.click(page.card.getByRole("button", { name: "Book" }));
  expect(page.engine.decisions[0]).toMatchObject({ expected_revision: next.content_revision });
  expect(page.engine.decisions[0]?.edits).toEqual({ title: "Pricing review" });
});

it("an editor opened and left as it was shows no line when a newer version arrives", async () => {
  const page = await openInvite();
  const next = moved(page.engine, { title: "Acme pricing call" });
  page.engine.publish(INVITE.session_id, "approval.update", { card: next });

  expect(await page.card.findByDisplayValue("Acme pricing call")).toBeInTheDocument();
  expect(page.card.queryByText(/^Atlas updated this draft/)).toBeNull();
});

it("a meeting moved by Atlas keeps the user's start and end together", async () => {
  const page = await openInvite();
  const mine = "2026-10-15T14:00";
  fireEvent.change(page.card.getByLabelText(/^Starts/), { target: { value: mine } });
  const theirEnd = page.card.getByLabelText<HTMLInputElement>(/^Ends/).value;

  const next = moved(page.engine, {
    start: "2026-10-15T17:00:00+00:00",
    end: "2026-10-15T17:30:00+00:00",
  });
  page.engine.publish(INVITE.session_id, "approval.update", { card: next });

  expect(await page.card.findByText(/^Atlas updated this draft/)).toHaveTextContent(
    "Atlas updated this draft. Your changes to the time are kept. It changed the time too; your words win.",
  );
  expect(page.card.getByLabelText(/^Starts/)).toHaveValue(mine);
  expect(page.card.getByLabelText(/^Ends/)).toHaveValue(theirEnd);
  await page.user.click(page.card.getByRole("button", { name: "Book" }));
  expect(page.engine.decisions[0]?.edits).toEqual({
    start: new Date(mine).toISOString(),
    end: new Date(theirEnd).toISOString(),
  });
});

const DEAL: ApprovalCard = {
  ...structuredClone(PRICING_DRAFT),
  id: "deal-1",
  kind: "crm.change",
  summary: "Change Acme pilot in HubSpot: stage to Contract sent, close date to 2026-11-30",
  email: null,
  crm: {
    crm: "HubSpot",
    kind: "deal",
    record: "deal 18273645",
    name: "Acme pilot",
    changes: [
      { field: "stage", label: "Stage", old: "Qualified", new: "Contract sent" },
      { field: "close_date", label: "Close date", old: "", new: "2026-11-30" },
    ],
    note: null,
    stages: ["Qualified", "Contract sent", "Closed won"],
  },
  yes_word: "Update",
};

it("a CRM field the newer version no longer has is named as gone", async () => {
  const page = await openApprovals([DEAL]);
  const card = within(await openCard(page.user, DEAL.summary));
  await page.user.click(card.getByText("Stage"));
  fireEvent.change(card.getByLabelText("Close date"), { target: { value: "2026-12-15" } });

  const now = page.engine.cards.get(DEAL.id);
  if (!now?.crm) throw new Error("This fixture must contain a CRM change.");
  const next = structuredClone(now);
  next.content_revision = 2;
  next.state_revision = 2;
  next.crm = { ...now.crm, changes: now.crm.changes.filter(({ field }) => field === "stage") };
  page.engine.cards.set(next.id, next);
  page.engine.publish(DEAL.session_id, "approval.update", { card: next });

  expect(await card.findByText(/^Atlas updated this draft/)).toHaveTextContent(
    "Atlas updated this draft. It no longer has the close date, so your changes there are gone.",
  );
  await page.user.click(card.getByRole("button", { name: "Update" }));
  expect(page.engine.decisions[0]?.edits ?? {}).toEqual({});
});

it("after a restart, edits kept over a newer version stay kept, with no line again", async () => {
  const engine = new FakeEngine();
  let page = await openWith(engine);
  await typeMySubject(page);
  const next = newVersion(engine);
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  await page.card.findByText(/^Atlas updated this draft/);

  cleanup();
  const reopened = await openMainWindow({ engine });
  await railTo(reopened.user, /^Needs you/);
  page = {
    ...reopened,
    card: within(await screen.findByRole("region", { name: PRICING_DRAFT.summary })),
  };

  expect(page.card.getByRole("textbox", { name: "Subject" })).toHaveValue(MY_SUBJECT);
  expect(page.card.getByText(ATLAS_VERSION)).toBeInTheDocument();
  expect(page.card.queryByText(/^Atlas updated this draft/)).toBeNull();
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  expect(engine.decisions.at(-1)).toMatchObject({ expected_revision: next.content_revision });
  expect(engine.decisions.at(-1)?.edits).toEqual({ subject: MY_SUBJECT });
});

it("after a restart that first shows the older version, the newer one brings no line again", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMySubject(page);
  const next = newVersion(engine);
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));
  await page.card.findByText(/^Atlas updated this draft/);

  cleanup();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const reopened = await openMainWindow({ engine });
  await railTo(reopened.user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  engine.cards.set(next.id, next);
  await act(async () =>
    engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next }),
  );

  expect(await card.findByText(ATLAS_VERSION)).toBeInTheDocument();
  expect(card.getByRole("textbox", { name: "Subject" })).toHaveValue(MY_SUBJECT);
  expect(card.queryByText(/^Atlas updated this draft/)).toBeNull();
});
