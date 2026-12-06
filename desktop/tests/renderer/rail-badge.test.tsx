// The rail's Needs you count (FIX-SPEC-R5 R25, REDESIGN-R5 15.10): while anything stops Atlas,
// the badge shows how many on ink and says "N stopping Atlas, M in all"; with nothing stopping it,
// the total on grey.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow } from "./open-main-window";

const NOW = Date.UTC(2026, 9, 9, 15, 0) / 1000;

const INVITE: ApprovalCard = {
  id: "card-invite",
  session_id: "compose-1",
  kind: "calendar.change",
  account: "rowan@example.com",
  summary: "Invite priya@acme.com: Intro call",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: {
    action: "create",
    title: "Intro call",
    start: "2026-10-15T15:00:00+00:00",
    end: "2026-10-15T15:30:00+00:00",
    attendees: ["priya@acme.com"],
    location: "",
    description: "",
    response: null,
  },
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  proposed_at: NOW,
  click_only: false,
  yes_word: "Book",
  place: "approvals",
  category: "answer",
};

const invite = (id: string): ApprovalCard => ({ ...structuredClone(INVITE), id });

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const badge = (button: HTMLElement) => button.querySelector("[data-rail-badge]");

it("shows what stops Atlas on ink, and says the total too", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "stalled-run",
    { title: "The inbox sweep stopped making progress", needs_you: true, stuck_fix: "try_again" },
    { status: "waiting", wait_reason: "stalled" },
  );
  engine.cards.set("card-1", invite("card-1"));
  await openMainWindow({ engine });

  const needs = await within(rail()).findByRole("button", {
    name: "Needs you, 1 stopping Atlas, 2 in all",
  });
  expect(badge(needs)).toHaveTextContent(/^1$/);
  expect(badge(needs)).toHaveAttribute("data-rail-badge", "ink");
  expect(badge(needs)).toHaveClass("bg-ink");
});

it("with nothing stopping Atlas, shows the total on grey", async () => {
  const engine = new FakeEngine();
  for (const id of ["card-1", "card-2"]) engine.cards.set(id, invite(id));
  await openMainWindow({ engine });

  const needs = await within(rail()).findByRole("button", { name: "Needs you, 2" });
  expect(badge(needs)).toHaveTextContent(/^2$/);
  expect(badge(needs)).toHaveAttribute("data-rail-badge", "grey");
  expect(badge(needs)).toHaveClass("bg-paper-3", "text-ink");
});
