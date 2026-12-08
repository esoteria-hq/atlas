import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { wireRecord } from "./fake-trail-engine";
import { openMainWindow, searchTo } from "./open-main-window";

async function history() {
  const engine = new FakeEngine();
  const now = Date.now() / 1000;
  engine.trail.pageSize = 3;
  engine.trail.records = [0, 1, 2, 3, 4, 5].map((n) =>
    wireRecord({
      id: `activity:${n}`,
      kind: "did",
      at: now - n * 60,
      text: `Activity ${n}`,
      out: n !== 3,
      sent: n === 3 ? null : { to: [], subject: null, body: "A test receipt" },
    }),
  );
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
  await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
  expect(button).toHaveFocus();
  return { button, find, older, user };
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
