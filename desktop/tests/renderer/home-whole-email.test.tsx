// Home's open email card, one holding Atlas's work up, shows a letter's first lines.
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow } from "./open-main-window";

const holding = (body: string): FakeEngine => {
  const engine = new FakeEngine();
  if (PRICING_DRAFT.body.kind !== "email.send") throw new Error("PRICING_DRAFT is an email");
  const card: ApprovalCard = {
    ...structuredClone(PRICING_DRAFT),
    execution_id: "pricing",
    body: { kind: "email.send", email: { ...PRICING_DRAFT.body.email, body } },
  };
  engine.waiting(card);
  atlasWork(
    engine,
    "pricing",
    { title: "Pricing follow-up", needs_you: true, reviews: [card] },
    { status: "waiting", wait_reason: "approval" },
  );
  return engine;
};

it("a short email, blank lines between its three lines, is whole already: no Show the whole email", async () => {
  const engine = holding("Hi Nina,\n\nWorth a short call about your reporting season?\n\nDana");
  await openMainWindow({ engine });

  expect(await screen.findByRole("region", { name: PRICING_DRAFT.summary })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Show the whole email" })).toBeNull();
});

it("an email longer than its first lines offers the rest", async () => {
  const engine = holding(
    "Hi Nina,\n\nThanks for the call.\n\nThe pricing is attached.\n\nThe pilot can start Monday.\n\nDana",
  );
  await openMainWindow({ engine });

  expect(await screen.findByRole("button", { name: "Show the whole email" })).toBeVisible();
});

it("one long paragraph that wraps past the first lines offers the rest", async () => {
  const engine = holding(
    `Hi Nina, ${"we would like to walk you through the pilot plan. ".repeat(8)}`,
  );
  await openMainWindow({ engine });

  expect(await screen.findByRole("button", { name: "Show the whole email" })).toBeVisible();
});

it("a greeting, a paragraph that wraps and a sign-off fill more than the first lines: it offers the rest", async () => {
  const engine = holding(
    `Hi Nina,\n\n${"We would like to walk you through the pilot plan. ".repeat(4)}\n\nDana`,
  );
  await openMainWindow({ engine });

  expect(await screen.findByRole("button", { name: "Show the whole email" })).toBeVisible();
});
