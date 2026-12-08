import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { OFFLINE_AFTER_MS } from "../../src/shared/reach";
import { FakeEngine } from "./fake-engine";
import { fakeLayout, scrollPageTo } from "./fake-layout";
import { wireRecord } from "./fake-trail-engine";
import { openMainWindow, searchTo, signIn } from "./open-main-window";

async function history({
  size = 3,
  total = size * 2,
  closed = false,
  secondDay = false,
}: { size?: number; total?: number; closed?: boolean; secondDay?: boolean } = {}) {
  const engine = new FakeEngine();
  const now = Date.now() / 1000;
  const noon = Math.floor(now / 86400) * 86400 + 43200;
  engine.trail.pageSize = size;
  engine.trail.records = Array.from({ length: total }, (_, n) => {
    const secondFold = secondDay && n === size - 1;
    const out = !closed && n !== 3 && !secondFold;
    return wireRecord({
      id: `activity:${n}`,
      kind: closed ? "made" : "did",
      at: (secondDay ? noon - (n >= size / 2 ? 86400 : 0) : now) - n * 60,
      text: `Activity ${n}`,
      origin: secondFold ? "atlas:check" : null,
      out,
      sent: out ? { to: [], subject: null, body: "A test receipt" } : null,
    });
  });
  const read = engine.handlers["trail.list"];
  const older: Array<(empty?: boolean) => void> = [];
  engine.handlers["trail.list"] = (params, exchange) => {
    if (!params.before || params.limit !== 50) return read(params, exchange);
    older.push((empty = false) =>
      read(params, {
        ...exchange,
        answer: (page) => exchange.answer(empty ? { ...page, records: [], next: null } : page),
      }),
    );
  };
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "What Atlas did");
  const button = await screen.findByRole("button", { name: "Show earlier" });
  const find = screen.getByRole("textbox", { name: "Find in What Atlas did" });
  find.focus();
  await user.keyboard("{ArrowDown}".repeat(size + 1));
  expect(button).toHaveFocus();
  return { button, engine, find, older, user };
}

it("holds focus through one read, then walks the new page from its first row", async () => {
  const { button, find, older, user } = await history();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("button", { name: "Reading further back." })).toBe(button);
  expect(button).toBeEnabled();
  expect(button).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(older).toHaveLength(1);
  older[0]?.();
  const first = await screen.findByRole("button", { name: "Activity 4" });
  await waitFor(() => expect(first).toHaveFocus());
  await user.keyboard("{ArrowUp}");
  expect(screen.getByRole("button", { name: "Activity 2" })).toHaveFocus();
  await user.keyboard("{ArrowDown}");
  expect(first).toHaveFocus();
  await user.keyboard("{ArrowDown}");
  const next = screen.getByRole("button", { name: "Activity 5" });
  expect(next).toHaveFocus();
  await user.tab({ shift: true });
  expect(find).toHaveFocus();
  await user.tab();
  expect(next).toHaveFocus();
});

it("leaves focus in Find when the user tabs away during the read", async () => {
  const { find, older, user } = await history();
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  await user.tab({ shift: true });
  expect(find).toHaveFocus();
  older[0]?.();
  await screen.findByRole("button", { name: "Activity 4" });
  expect(find).toHaveFocus();
});

it("focuses the last available activity row when an empty page removes the control", async () => {
  const { older, user } = await history();
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  older[0]?.(true);
  await waitFor(() => expect(screen.getByRole("button", { name: "Activity 2" })).toHaveFocus());
  expect(screen.queryByRole("button", { name: "Show earlier" })).not.toBeInTheDocument();
});

it("restores the exact activity row the user moved to if the flat list is replaced", async () => {
  fakeLayout();
  const { older, user } = await history({ size: 40 });
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  await user.keyboard("{ArrowUp}{ArrowUp}");
  const before = screen.getByRole("button", { name: "Activity 39" });
  expect(before).toHaveFocus();
  older[0]?.();
  await waitFor(() => expect(before).not.toBeInTheDocument());
  await scrollPageTo(39 * 60);
  const after = await screen.findByRole("button", { name: "Activity 39" });
  await waitFor(() => expect(after).toHaveFocus());
});

it("restores the same day's Behind the scenes fold without toggling it or focusing its namesake", async () => {
  fakeLayout({ screen: 5400 });
  const { older, user } = await history({ size: 40, secondDay: true });
  const name = "Behind the scenes · 1";
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  await user.keyboard("{ArrowUp}");
  const before = screen.getByRole("button", { name, description: "Checked 1 open item" });
  expect(before).toHaveFocus();
  await user.click(before);
  expect(before).toHaveFocus();
  expect(before).toHaveAttribute("aria-expanded", "true");
  older[0]?.();
  await waitFor(() => expect(before).not.toBeInTheDocument());
  const after = await screen.findByRole("button", { name, description: "Checked 1 open item" });
  expect(screen.getAllByRole("button", { name })).toHaveLength(2);
  await waitFor(() => expect(after).toHaveFocus());
  expect(after).toHaveAttribute("aria-expanded", "true");
});

it("does not re-arm a held read when the user changes Find and reverts it before it settles", async () => {
  const { button, find, older, user } = await history({ total: 9 });
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  await user.tab({ shift: true });
  expect(find).toHaveFocus();
  act(() => {
    fireEvent.change(find, { target: { value: "Activity" } });
    fireEvent.change(find, { target: { value: "" } });
  });
  await user.tab();
  expect(button).toHaveFocus();
  older[0]?.();
  await screen.findByRole("button", { name: "Activity 4" });
  expect(button).toHaveFocus();
});

it("keeps focus on the replacement pager after a Find round trip, without reviving its handoff", async () => {
  fakeLayout({ screen: 6200 });
  const { button, find, older, user } = await history({ size: 40, total: 100 });
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  await user.tab({ shift: true });
  expect(find).toHaveFocus();
  act(() => {
    fireEvent.change(find, { target: { value: "Activity" } });
    fireEvent.change(find, { target: { value: "" } });
  });
  await user.tab();
  expect(button).toHaveFocus();
  older[0]?.();
  await waitFor(() => expect(button).not.toBeInTheDocument());
  const replacement = await screen.findByRole("button", { name: "Show earlier" });
  await waitFor(() => expect(replacement).toHaveFocus());
});

it.each(["fold", "pager"])("starts the long list at the focused replacement %s", async (stop) => {
  fakeLayout({ fitted: true });
  const { button, find, older, user } = await history({ size: 40, total: 100, secondDay: true });
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  let old: HTMLElement = button;
  let name = "Show earlier";
  if (stop === "fold") {
    await user.keyboard("{ArrowUp}");
    name = "Behind the scenes · 1";
    old = screen.getByRole("button", { name, description: "Checked 1 open item" });
  } else {
    await user.tab({ shift: true });
    act(() => {
      fireEvent.change(find, { target: { value: "Activity" } });
      fireEvent.change(find, { target: { value: "" } });
    });
    await user.tab();
  }
  expect(old).toHaveFocus();
  older[0]?.();
  await waitFor(() => expect(old).not.toBeInTheDocument());
  const replacement = await screen.findByRole("button", {
    name,
    ...(stop === "fold" ? { description: "Checked 1 open item" } : {}),
  });
  await waitFor(() => {
    expect(replacement).toHaveFocus();
    const box = replacement.getBoundingClientRect();
    expect(box.top).toBeGreaterThanOrEqual(0);
    expect(box.bottom).toBeLessThanOrEqual(600);
  });
});

it("leaves focus in Find on ArrowDown if the offline pager is the only stop below it", async () => {
  const { button, engine, find } = await history({ closed: true });
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await act(() => vi.advanceTimersByTimeAsync(OFFLINE_AFTER_MS));
    expect(screen.getByRole("status", { name: "Offline" })).toBeInTheDocument();
    find.focus();
    fireEvent.keyDown(find, { key: "ArrowDown" });
    expect(find).toHaveFocus();
    expect(button).toBeDisabled();
  } finally {
    signIn.verdict = "signed-in";
    vi.useRealTimers();
  }
});

it("uses Find when an empty final page removes the pager with no openable activity row", async () => {
  const { find, older, user } = await history({ closed: true });
  await user.keyboard("{Enter}");
  await screen.findByRole("button", { name: "Reading further back." });
  older[0]?.(true);
  await waitFor(() => expect(find).toHaveFocus());
  expect(screen.queryByRole("button", { name: "Show earlier" })).not.toBeInTheDocument();
});
