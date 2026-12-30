// A row's own Send, without opening its card: the version the row shows, after the card's Undo.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
import { EMAIL, INVITE, NOW } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, undoRunsOut } from "./open-main-window";
import { engineDoes } from "./open-session";

/** Needs you with an invite open at the top and an email, revised once, as a row under it. */
async function emailRow() {
  const engine = new FakeEngine();
  const email: ApprovalCard = {
    ...structuredClone(EMAIL),
    content_revision: 2,
    proposed_at: NOW - 60,
  };
  engine.cards.set(INVITE.id, { ...structuredClone(INVITE), proposed_at: NOW });
  engine.cards.set(email.id, email);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  setPressUndoMs(UNDO_MS);
  const row = await waitFor(() => {
    const found = document.querySelector<HTMLElement>(`[data-need-row="card:${email.id}"]`);
    const item = found?.closest("li");
    if (!item) throw new Error("no row yet");
    return item;
  });
  return { ...page, engine, email, row };
}

const statusOf = (engine: FakeEngine, id: string) => engine.cards.get(id)?.status;

beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => {
  setPressUndoMs(0);
  vi.useRealTimers();
});

it("waits out the Undo on the row, then sends the version shown", async () => {
  const { user, engine, email, row } = await emailRow();
  await user.click(within(row).getByRole("button", { name: "Send" }));
  expect(row).toHaveTextContent(/Sending in \d s/);
  expect(statusOf(engine, email.id)).toBe("pending");
  await undoRunsOut();
  await waitFor(() => expect(statusOf(engine, email.id)).toBe("sending"));
  expect(engine.decisions).toHaveLength(1);
});

it("sends nothing after its Undo", async () => {
  const { user, engine, email, row } = await emailRow();
  await user.click(within(row).getByRole("button", { name: "Send" }));
  await user.click(within(row).getByRole("button", { name: "Undo" }));
  await undoRunsOut();
  expect(statusOf(engine, email.id)).toBe("pending");
  expect(within(row).getByRole("button", { name: "Send" })).toBeInTheDocument();
});

it("still goes, once, when the user leaves the page or opens the card meanwhile", async () => {
  const { user, engine, email, row } = await emailRow();
  await user.click(within(row).getByRole("button", { name: "Send" }));
  await user.click(row.querySelector<HTMLElement>("[data-need-row]") ?? row);
  await screen.findByRole("region", { name: email.summary });
  await railTo(user, "Home");
  await undoRunsOut();
  await waitFor(() => expect(statusOf(engine, email.id)).toBe("sending"));
  expect(engine.decisions).toHaveLength(1);
});

it("sends nothing, and says so, when the draft changed while it waited", async () => {
  const { user, engine, email, row } = await emailRow();
  await user.click(within(row).getByRole("button", { name: "Send" }));
  const revised = { ...email, content_revision: 3 };
  engine.cards.set(email.id, revised);
  await engineDoes(() =>
    engine.publish(email.session_id, "approval.update", { card: structuredClone(revised) }),
  );
  await undoRunsOut();
  expect(await screen.findByText(/It changed while this waited, so it wasn't sent/)).toBeVisible();
  expect(engine.decisions).toHaveLength(0);
  expect(statusOf(engine, email.id)).toBe("pending");
});

it("says on the row why Atlas refused it", async () => {
  const { user, engine, row } = await emailRow();
  engine.handlers["approval.decide"] = (_params, { refuse }) =>
    refuse({ code: -32000, message: "Connect Gmail first." });
  await user.click(within(row).getByRole("button", { name: "Send" }));
  await undoRunsOut();
  await waitFor(() => expect(row).toHaveTextContent("Connect Gmail first."));
});

it("keeps its Undo once another draft joins it in a group", async () => {
  const { user, engine, email, row } = await emailRow();
  await user.click(within(row).getByRole("button", { name: "Send" }));
  const mine = { ...email, group: "mail" };
  const other = {
    ...structuredClone(email),
    id: "card-late",
    group: "mail",
    proposed_at: NOW - 30,
  };
  for (const card of [mine, other]) {
    engine.cards.set(card.id, card);
    await engineDoes(() =>
      engine.publish(card.session_id, "approval.update", { card: structuredClone(card) }),
    );
  }
  const group = await screen.findByRole("button", { name: /^2 emails to send/ });
  expect(screen.queryByRole("button", { name: /^Send 2 drafts/ })).toBeNull();
  await user.click(
    within(group.closest("li") ?? document.body).getByRole("button", { name: "Undo" }),
  );
  await undoRunsOut();
  expect(statusOf(engine, email.id)).toBe("pending");
});

it.each([
  ["sent", /It was already sent/],
  ["unknown", /It may have been sent: check before/],
] as const)("never says it wasn't sent when another device left it %s", async (status, words) => {
  const { user, engine, email, row } = await emailRow();
  await user.click(within(row).getByRole("button", { name: "Send" }));
  const elsewhere: ApprovalCard = {
    ...email,
    status,
    state_revision: 9,
    lifecycle: { status, decided_at: NOW, decided_by: "pressed" } as ApprovalCard["lifecycle"],
  };
  engine.cards.set(email.id, elsewhere);
  await engineDoes(() =>
    engine.publish(email.session_id, "approval.update", { card: structuredClone(elsewhere) }),
  );
  await undoRunsOut();
  expect(await screen.findByText(words)).toBeVisible();
  expect(engine.decisions).toHaveLength(0);
});
