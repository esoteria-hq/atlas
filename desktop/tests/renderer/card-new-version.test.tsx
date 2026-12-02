// A waiting card takes a new version of its draft live: an untouched card shows it at once (a stale
// Send is refused and the engine then tells the window the card as it stands); a card holding the
// user's unsent edits keeps them and asks which to keep; and "make it shorter" on edited words
// rewrites those words, the new version then shown with Undo.
import { screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { $heard, $target } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo } from "./open-main-window";

const ATLAS_VERSION = "Atlas's new words.";
const MINE = "My own words, not sent yet.";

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

/** The card as the engine changed it, in another window or by Atlas: its next revision. */
function newVersion(engine: FakeEngine, body = ATLAS_VERSION): ApprovalCard {
  const now = engine.cards.get(PRICING_DRAFT.id);
  if (!now?.email) throw new Error("This fixture must contain an email.");
  const next = structuredClone(now);
  next.content_revision = (now.content_revision ?? 1) + 1;
  next.state_revision = (now.state_revision ?? 1) + 1;
  next.email = { ...now.email, body };
  engine.cards.set(next.id, next);
  return next;
}

async function typeMine(page: Awaited<ReturnType<typeof openWith>>) {
  await page.user.click(page.card.getByRole("textbox", { name: "Body" }));
  await page.user.clear(page.card.getByRole("textbox", { name: "Body" }));
  await page.user.type(page.card.getByRole("textbox", { name: "Body" }), MINE);
}

it("a stale Send is refused and the card then shows the new version, with no reload", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  newVersion(engine, "Updated in another window.");

  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));

  expect(await page.card.findByText(/Updated in another window\./)).toBeInTheDocument();
  expect(engine.decisions).toMatchObject([{ expected_revision: 1 }]);
  expect(engine.cards.get(PRICING_DRAFT.id)?.status).toBe("pending");
});

it("a new version over unsent edits keeps them and asks which to keep", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMine(page);

  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: newVersion(engine) });

  const choice = await page.card.findByRole("group", { name: "Atlas rewrote this draft" });
  expect(page.card.getByRole("textbox", { name: "Body" })).toHaveValue(MINE);
  await page.user.click(within(choice).getByRole("button", { name: "Use Atlas's version" }));

  expect(await page.card.findByText(ATLAS_VERSION)).toBeInTheDocument();
  expect(page.card.queryByRole("group", { name: "Atlas rewrote this draft" })).toBeNull();
  expect(page.card.queryByText(MINE)).toBeNull();
});

it("keeping the edits sends them over the new version", async () => {
  const engine = new FakeEngine();
  const page = await openWith(engine);
  await typeMine(page);
  const next = newVersion(engine);
  engine.publish(PRICING_DRAFT.session_id, "approval.update", { card: next });

  const choice = await page.card.findByRole("group", { name: "Atlas rewrote this draft" });
  await page.user.click(within(choice).getByRole("button", { name: "Keep your edits" }));
  expect(page.card.queryByRole("group", { name: "Atlas rewrote this draft" })).toBeNull();
  await page.user.click(page.card.getByRole("button", { name: /^Send/ }));

  expect(engine.decisions).toMatchObject([
    { decision: "approve", expected_revision: next.content_revision, edits: { body: MINE } },
  ]);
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
  expect(page.card.queryByRole("group", { name: "Atlas rewrote this draft" })).toBeNull();
  expect(engine.decisions).toEqual([]);
});
