// A waiting card takes a new version of its draft live; over unsent edits it keeps the user's
// words in the fields they changed and takes Atlas's new version for the rest.
import { screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { ApprovalCard, EmailDraft } from "../../src/contract/generated";
import { $heard, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo } from "./open-main-window";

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
    "Your changes to the files are kept.",
  );
  expect(card.queryByRole("button", { name: "Take terms.pdf off this send" })).toBeNull();
  await page.user.click(card.getByRole("button", { name: /^Send/ }));

  expect(engine.decisions[0]).toMatchObject({ expected_revision: next.content_revision });
  expect(engine.decisions[0]?.edits).toEqual({ files: [0, 1] });
});
