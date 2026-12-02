// Card actions send exactly the reviewed content, at once, and wait for the engine's acknowledgement.
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, onTestFinished, vi } from "vitest";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { CardDraftContext, useDraftFields } from "../../src/renderer/store/card-drafts";
import { isRecord, readJson } from "../../src/shared/narrow";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo } from "./open-main-window";

afterEach(() => vi.useRealTimers());

it("sends the exact edited draft at once, with no Undo window", async () => {
  // A card Atlas proposed would wait out this Undo; an approval card's yes never does.
  setPressUndoMs(5_000);
  onTestFinished(() => setPressUndoMs(0));
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  const body = shown.getByRole("textbox", { name: "Body" });
  await page.user.clear(body);
  await page.user.type(body, "The exact reviewed words.");
  await page.user.click(shown.getByRole("button", { name: /^Send/ }));

  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  expect(engine.decisions[0]).toMatchObject({
    decision: "approve",
    edits: { body: "The exact reviewed words." },
  });
  expect(shown.queryByRole("button", { name: "Undo" })).toBeNull();
});

it("sends an edited email with the one click on Send: its words stay put while it is pressed", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  await page.user.clear(shown.getByRole("textbox", { name: "Body" }));
  await page.user.type(shown.getByRole("textbox", { name: "Body" }), "Edited, then sent.");
  const send = shown.getByRole("button", { name: /^Send/ });

  // The press takes the focus off the words; nothing moves under the pointer until it lets go,
  // so the click lands on Send (live 2026-11-02: the words shrank and the click missed).
  await page.user.pointer({ keys: "[MouseLeft>]", target: send });
  expect(shown.getByRole("textbox", { name: "Body" })).not.toHaveAttribute("aria-readonly");
  await page.user.pointer({ keys: "[/MouseLeft]", target: send });

  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  expect(engine.decisions[0]).toMatchObject({
    decision: "approve",
    edits: { body: "Edited, then sent." },
  });
});

it("shows an edited email's words as they will arrive again once the user tabs away", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  await page.user.type(shown.getByRole("textbox", { name: "Body" }), " More.");

  await page.user.tab();

  expect(shown.getByRole("textbox", { name: "Body" })).toHaveAttribute("aria-readonly", "true");
});

it("sends the version the user saw, and a newer one is refused instead of sent", async () => {
  const engine = new FakeEngine();
  const original = { ...structuredClone(PRICING_DRAFT), content_revision: 7, state_revision: 7 };
  engine.cards.set(original.id, original);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const region = await screen.findByRole("region", { name: original.summary });
  // The engine's card changed, and the window hasn't heard yet.
  const next = structuredClone(original);
  next.content_revision = 8;
  if (!next.email) throw new Error("This fixture must contain an email.");
  next.email.body = "An unreviewed new commitment.";
  engine.cards.set(next.id, next);

  await page.user.click(within(region).getByRole("button", { name: /^Send/ }));

  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  expect(engine.decisions[0]).toMatchObject({ expected_revision: 7 });
  await waitFor(() => expect(region).toHaveTextContent("Review the updated version"));
  expect(engine.cards.get(next.id)?.status).toBe("pending");
});

it("recovers an accepted click whose response was lost without sending it again", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const decide = engine.handlers["approval.decide"];
  engine.handlers["approval.decide"] = (params, exchange) =>
    decide(params, { ...exchange, answer: () => exchange.socket.lose() });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const region = await screen.findByRole("region", { name: PRICING_DRAFT.summary });
  await page.user.click(within(region).getByRole("button", { name: /^Send/ }));
  await waitFor(() =>
    expect(engine.requests.some((request) => request.method === "approval.decision_status")).toBe(
      true,
    ),
  );
  expect(engine.decisions).toHaveLength(1);
  expect(engine.cards.get(PRICING_DRAFT.id)?.status).toBe("sending");
});

it("never restores a Send button from a list response older than the sent event", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, { ...structuredClone(PRICING_DRAFT), state_revision: 1 });
  const list = engine.handlers["approval.list"];
  let release: () => void = () => {
    throw new Error("The list was not requested.");
  };
  engine.handlers["approval.list"] = (params, exchange) => {
    if (params.set_aside) return list(params, exchange);
    list(params, {
      ...exchange,
      answer: (snapshot) => {
        expect(snapshot.cards).toHaveLength(1);
        release = () => exchange.answer(snapshot);
      },
    });
  };
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  await act(async () => engine.settleCard(PRICING_DRAFT.id, "sent"));
  await act(async () => release());
  await waitFor(() => expect(screen.queryByText("Loading…")).not.toBeInTheDocument());
  expect(screen.queryByRole("button", { name: /^Send/ })).not.toBeInTheDocument();
});

it("preserves unfinished edits across navigation and reopening the window without sending", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  let shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  await page.user.clear(shown.getByRole("textbox", { name: "Body" }));
  await page.user.type(shown.getByRole("textbox", { name: "Body" }), "Keep my unfinished edits.");
  await railTo(page.user, /^Home/);
  await railTo(page.user, /^Needs you/);
  shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  expect(shown.getByRole("textbox", { name: "Body" })).toHaveTextContent(
    "Keep my unfinished edits.",
  );
  cleanup();
  const reopened = await openMainWindow({ engine });
  await railTo(reopened.user, /^Needs you/);
  shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  expect(shown.getByRole("textbox", { name: "Body" })).toHaveTextContent(
    "Keep my unfinished edits.",
  );
  expect(engine.decisions).toHaveLength(0);
});

it("a draft carried over from an earlier launch goes once its edits are sent", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const first = await openMainWindow({ engine });
  await railTo(first.user, /^Needs you/);
  let shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await first.user.click(shown.getByRole("textbox", { name: "Body" }));
  await first.user.clear(shown.getByRole("textbox", { name: "Body" }));
  await first.user.type(shown.getByRole("textbox", { name: "Body" }), "Words from before.");
  cleanup();
  // Atlas restarted: each launch edits as an editor of its own, so the saved draft is another's.
  const kept = draftKeys(PRICING_DRAFT.id);
  expect(kept).toHaveLength(1);
  const [before = ""] = kept;
  const saved = readJson(localStorage.getItem(before) ?? "");
  if (!isRecord(saved)) throw new Error("The draft wasn't saved.");
  localStorage.removeItem(before);
  localStorage.setItem(
    `atlas.card-draft.${PRICING_DRAFT.id}.earlier-launch`,
    JSON.stringify({ ...saved, editor: "earlier-launch" }),
  );

  const reopened = await openMainWindow({ engine });
  await railTo(reopened.user, /^Needs you/);
  shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  expect(shown.getByRole("textbox", { name: "Body" })).toHaveTextContent("Words from before.");
  await reopened.user.click(shown.getByRole("textbox", { name: "Body" }));
  await reopened.user.type(shown.getByRole("textbox", { name: "Body" }), " And after.");
  await reopened.user.click(shown.getByRole("button", { name: /^Send/ }));

  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  expect(engine.decisions[0]).toMatchObject({ edits: { body: "Words from before. And after." } });
  await waitFor(() =>
    expect(shown.queryByRole("button", { name: /^Send/ })).not.toBeInTheDocument(),
  );
  expect(shown.queryByText("Your unsent edits")).toBeNull();
  expect(draftKeys(PRICING_DRAFT.id)).toEqual([]);
});

/** The card drafts this computer keeps for card `id`, one per editor. */
function draftKeys(id: string): string[] {
  return Object.keys(localStorage).filter((key) => key.startsWith(`atlas.card-draft.${id}`));
}

it("keeps Sending and the confirmed receipt visible on Approvals after the action", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, { ...structuredClone(PRICING_DRAFT), link_app: "Gmail" });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("button", { name: /^Send/ }));
  await waitFor(() => expect(engine.cards.get(PRICING_DRAFT.id)?.status).toBe("sending"));
  expect(await screen.findByText("Sending…")).toBeInTheDocument();
  await act(async () => engine.settleCard(PRICING_DRAFT.id, "sent"));
  const updates = within(await screen.findByRole("region", { name: "Action updates" }));
  expect(await updates.findByText(/^Sent/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Send/ })).not.toBeInTheDocument();
});

it("keeps an older sending action visible even with fifty newer receipts", async () => {
  const engine = new FakeEngine();
  const old = {
    ...structuredClone(PRICING_DRAFT),
    id: "old-progress",
    summary: "Older send still running",
    heading: "Older send still running",
    proposed_at: 1,
    status: "sending" as const,
  };
  engine.cards.set(old.id, old);
  for (let index = 0; index < 50; index++) {
    const receipt = {
      ...structuredClone(PRICING_DRAFT),
      id: `receipt-${index}`,
      proposed_at: index + 2,
      status: "sent" as const,
    };
    engine.cards.set(receipt.id, receipt);
  }
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const updates = within(await screen.findByRole("region", { name: "Action updates" }));
  expect(updates.getByText("Older send still running")).toBeInTheDocument();
  expect(updates.getByText("Sending…")).toBeInTheDocument();
});

it("R95: 200 decided cards draw as three rows and one fold, a sending one above them", async () => {
  const engine = new FakeEngine();
  engine.cards.set("moving", {
    ...structuredClone(PRICING_DRAFT),
    id: "moving",
    summary: "Send still running",
    heading: "Send still running",
    proposed_at: 1,
    status: "sending" as const,
  });
  for (let index = 0; index < 200; index++)
    engine.cards.set(`receipt-${index}`, {
      ...structuredClone(PRICING_DRAFT),
      id: `receipt-${index}`,
      heading: `Receipt ${index}`,
      proposed_at: index + 2,
      // Decided in the last minutes, newest last: Needs you keeps the recent ones.
      decided_at: Date.now() / 1000 - (200 - index),
      status: "dismissed" as const,
    });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const region = await screen.findByRole("region", { name: "Action updates" });
  // The label carries the count, in the one label style.
  expect(region.querySelector("h2")).toHaveTextContent(/Action updates\s*·?\s*201/);
  const rows = () => [...region.querySelectorAll<HTMLElement>("li[data-receipt]")];
  // The sending one first, then the three newest settled.
  expect(rows().map((row) => row.getAttribute("aria-label"))).toEqual([
    "Send still running",
    "Receipt 199",
    "Receipt 198",
    "Receipt 197",
  ]);
  // Rows: no box, no shadow, no radius; a settled state is a word, not a pill.
  for (const row of rows()) {
    expect(row.className).not.toMatch(/shadow|rounded|bg-paper/);
    expect(row.firstElementChild).toHaveClass("min-h-11");
  }
  const word = (rows()[1] as HTMLElement).querySelector("[data-card-state]");
  expect(word).toHaveClass("text-ink-3");
  expect(word?.querySelector("[data-icon]")).toBeNull();
  const fold = within(region).getByRole("button", { name: /197 more/ });
  expect(fold.closest("li")).toHaveAttribute("data-fold-row");
  await page.user.click(fold);
  // Opened in place, capped at fifty settled, then the way to the rest.
  expect(rows()).toHaveLength(51);
  expect(
    within(region).getByRole("button", { name: /See all in What Atlas did/ }),
  ).toBeInTheDocument();
});

it("keeps edited content but immediately blocks Send when current task authority changes", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  const body = shown.getByRole("textbox", { name: "Body" });
  await page.user.clear(body);
  await page.user.type(body, "Keep these unsent edits.");
  const next = {
    ...structuredClone(PRICING_DRAFT),
    state_revision: 2,
    review_problem: "This card's task changed. Ask for a fresh card. Your draft is kept here.",
  };
  await act(async () => engine.waiting(next));
  expect(shown.getByRole("button", { name: /^Send/ })).toBeDisabled();
  expect(shown.getByText(/Ask for a fresh card/)).toBeInTheDocument();
  expect(body).toHaveValue("Keep these unsent edits.");
  expect(shown.getByRole("button", { name: "Discard" })).toBeEnabled();
});

function OtherEditor() {
  const [body, setBody] = useDraftFields<string>("Original words");
  return (
    <textarea
      aria-label="Other window body"
      value={body}
      onChange={(event) => setBody(event.target.value)}
    />
  );
}

it("preserves another editor's later draft when the first send acknowledgement arrives", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const decide = engine.handlers["approval.decide"];
  let acknowledge: () => void = () => {
    throw new Error("No Send to acknowledge");
  };
  engine.handlers["approval.decide"] = (params, exchange) =>
    decide(params, {
      ...exchange,
      answer: (result) => {
        acknowledge = () => exchange.answer(result);
      },
    });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  await page.user.clear(shown.getByRole("textbox", { name: "Body" }));
  await page.user.type(shown.getByRole("textbox", { name: "Body" }), "The approved words.");
  await page.user.click(shown.getByRole("button", { name: /^Send/ }));
  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  render(
    <CardDraftContext value={{ id: PRICING_DRAFT.id, revision: 1, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  await page.user.clear(screen.getByRole("textbox", { name: "Other window body" }));
  await page.user.type(
    screen.getByRole("textbox", { name: "Other window body" }),
    "Keep the other window's unsent words.",
  );
  await act(async () => acknowledge());
  cleanup();
  render(
    <CardDraftContext value={{ id: PRICING_DRAFT.id, revision: 1, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  expect(screen.getByRole("textbox", { name: "Other window body" })).toHaveValue(
    "Keep the other window's unsent words.",
  );
});

it("does not discard another editor's draft when an untouched card is sent", async () => {
  const engine = new FakeEngine();
  engine.cards.set(PRICING_DRAFT.id, structuredClone(PRICING_DRAFT));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: PRICING_DRAFT.summary }));
  render(
    <CardDraftContext value={{ id: PRICING_DRAFT.id, revision: 1, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  await page.user.clear(screen.getByRole("textbox", { name: "Other window body" }));
  await page.user.type(
    screen.getByRole("textbox", { name: "Other window body" }),
    "These edits were not approved.",
  );
  await page.user.click(shown.getByRole("button", { name: /^Send/ }));
  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: /^Send/ })).not.toBeInTheDocument(),
  );
  cleanup();
  render(
    <CardDraftContext value={{ id: PRICING_DRAFT.id, revision: 1, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  expect(screen.getByRole("textbox", { name: "Other window body" })).toHaveValue(
    "These edits were not approved.",
  );
});

it("keeps a frozen editor's version when another editor saves a newer recipient", async () => {
  const engine = new FakeEngine();
  const original = { ...structuredClone(PRICING_DRAFT), content_revision: 1, state_revision: 1 };
  engine.cards.set(original.id, original);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: original.summary }));
  await page.user.click(shown.getByRole("textbox", { name: "Body" }));
  await page.user.type(shown.getByRole("textbox", { name: "Body" }), " My reviewed addition.");
  const next = structuredClone(original);
  next.content_revision = 2;
  next.state_revision = 2;
  if (!next.email) throw new Error("This fixture must contain an email.");
  next.email.to = ["unreviewed@example.com"];
  await act(async () => engine.waiting(next));
  render(
    <CardDraftContext value={{ id: original.id, revision: 2, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  await page.user.type(
    screen.getByRole("textbox", { name: "Other window body" }),
    " A newer draft.",
  );
  expect(shown.getByRole("combobox", { name: "To" })).not.toHaveValue("unreviewed@example.com");
  await page.user.click(shown.getByRole("button", { name: /^Send/ }));
  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  expect(engine.decisions[0]).toMatchObject({ expected_revision: 1 });
  expect(engine.cards.get(original.id)?.status).toBe("pending");
  await waitFor(() =>
    expect(shown.getAllByText(/Review the updated version/).length).toBeGreaterThan(0),
  );
});

it("does not absorb another editor's words into an attachment-only Send", async () => {
  const engine = new FakeEngine();
  const original = structuredClone(PRICING_DRAFT);
  if (!original.email) throw new Error("This fixture must contain an email.");
  original.email.attached = [{ name: "prices.csv", size: 12, source: "file" }];
  engine.cards.set(original.id, original);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = within(await screen.findByRole("region", { name: original.summary }));
  render(
    <CardDraftContext value={{ id: original.id, revision: 1, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  await page.user.clear(screen.getByRole("textbox", { name: "Other window body" }));
  await page.user.type(
    screen.getByRole("textbox", { name: "Other window body" }),
    "These words were never submitted.",
  );
  await page.user.click(shown.getByRole("button", { name: "Take prices.csv off this send" }));
  await page.user.click(shown.getByRole("button", { name: /^Send/ }));
  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  expect(engine.decisions[0]).toMatchObject({ edits: { files: [] } });
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: /^Send/ })).not.toBeInTheDocument(),
  );
  cleanup();
  render(
    <CardDraftContext value={{ id: original.id, revision: 1, editor: "other-window" }}>
      <OtherEditor />
    </CardDraftContext>,
  );
  expect(screen.getByRole("textbox", { name: "Other window body" })).toHaveValue(
    "These words were never submitted.",
  );
});

it.each([
  ["Twilio", "SM33333333333333333333333333333333"],
  ["WhatsApp Business", "wamid.out1"],
])(
  "shows %s acceptance without claiming verified delivery or its raw receipt id",
  async (provider, receipt) => {
    const engine = new FakeEngine();
    const card = {
      ...structuredClone(PRICING_DRAFT),
      kind: "tool.action" as const,
      email: null,
      status: "sent" as const,
      provider_accepted: provider,
      result_id: receipt,
      tool_action: { app: provider, lines: [{ label: "To", value: "+14155550123" }] },
    };
    engine.cards.set(card.id, card);
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    const updates = within(await screen.findByRole("region", { name: "Action updates" }));
    // The engine's words: who accepted it, delivery not yet verified.
    expect(updates.getByText(engine.outcome(card.id).why ?? "")).toBeInTheDocument();
    expect(updates.queryByText(new RegExp(receipt))).not.toBeInTheDocument();
    expect(updates.queryByText("Completed")).not.toBeInTheDocument();
  },
);
