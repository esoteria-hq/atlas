// Focus after a wait: a sheet or row that takes focus once drawn takes it only when focus is free
// (`focusFree`).
import { act, fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ApprovalCard, NotificationTarget } from "../../src/contract/generated";
import { OPENED_LOOK_MS } from "../../src/renderer/app/approvals/ApprovalsPage";
import { CLOSE_MS, FOCUS_WAIT_MS } from "../../src/renderer/app/needs/NeedsList";
import {
  CLOSE_MS as SUGGESTION_CLOSE_MS,
  FOCUS_FRAMES,
} from "../../src/renderer/app/routines/RoutineSheets";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { FakeRoutines } from "./fake-routines";
import { FakeSettings } from "./fake-settings";
import { cardOf, openCard, openMainWindow, openOffer, railTo } from "./open-main-window";
import { BUILT_INS, MARKET, openRoutines, PIPELINE } from "./routines-world";

const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

const railKey = (name: string | RegExp) =>
  within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", { name });

const NOW = Date.now() / 1000;

const EMAIL: ApprovalCard = {
  id: "card-email",
  session_id: "session-7",
  kind: "email.send",
  account: "rowan@example.com",
  summary: "Email to sam@globex.com: Pricing for Q4",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.\n\nRowan",
    thread_id: "t-pricing",
  },
  calendar: null,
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
  yes_word: "Send",
};

it("a card a notice opened leaves focus on the rail key the user moved to while it was looked for", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  let open: ((target: NotificationTarget) => void) | undefined;
  atlasWork(
    engine,
    "second-job",
    {
      title: "Atlas can't keep up: second-job",
      needs_you: true,
      stuck_reason: "Atlas has failed at this for a day.",
      stuck_fix: "try_again",
    },
    { status: "failed" },
  );
  await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "test-device",
        show: async () => true,
        onOpen: (listener) => {
          open = listener;
          return () => undefined;
        },
      },
    },
  });
  act(() =>
    open?.({ session_id: "job-second-job", execution_id: "second-job", card_id: "second-job" }),
  );
  const calendar = railKey("Calendar");
  act(() => calendar.focus());
  await screen.findByRole("region", { name: "Atlas can't keep up: second-job" });
  await later(OPENED_LOOK_MS);
  expect(document.activeElement).toBe(calendar);
});

it("a card on Needs you closed by Escape leaves focus on the rail key moved to before its row draws", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = await openCard(user, EMAIL.summary);
  act(() => within(card).getAllByRole("button")[0]?.focus());
  await user.keyboard("{Escape}");
  const calendar = railKey("Calendar");
  act(() => calendar.focus());
  await screen.findByRole("button", { name: new RegExp(EMAIL.summary) });
  await later(CLOSE_MS + FOCUS_WAIT_MS);
  expect(document.activeElement).toBe(calendar);
});

it("Escape pressed from the rail closes a card on Needs you and puts focus on its row", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.cards.set(EMAIL.id, structuredClone(EMAIL));
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  await openCard(user, EMAIL.summary);
  const calendar = railKey("Calendar");
  act(() => calendar.focus());
  fireEvent.keyDown(calendar, { key: "Escape", code: "Escape" });
  const row = await screen.findByRole("button", { name: new RegExp(EMAIL.summary) });
  await later(CLOSE_MS + FOCUS_WAIT_MS);
  expect(document.activeElement).toBe(row);
});

it("a suggestion on Routines closed by Escape leaves focus on the rail key moved to before its row draws", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE]);
  const { user } = await openRoutines(routines);
  const offer = await openOffer(user, "Friday pipeline recap");
  const dismiss = within(offer).getByRole("button", { name: "Dismiss" });
  act(() => dismiss.focus());
  fireEvent.keyDown(dismiss, { key: "Escape", code: "Escape" });
  const calendar = railKey("Calendar");
  act(() => calendar.focus());
  await screen.findByRole("button", { name: "Friday pipeline recap" });
  await later(SUGGESTION_CLOSE_MS + (FOCUS_FRAMES + 1) * (1000 / 60));
  expect(document.activeElement).toBe(calendar);
});

const ASK = "Always ask me before emailing anyone at Acme.";

it("Edit rule's rule, drawn when the settings' read lands late, leaves focus on a rail key moved to meanwhile", async () => {
  const engine = new FakeEngine();
  engine.autoReview.seed(ASK, "ask_first");
  engine.cards.set("card-held", {
    ...structuredClone(EMAIL),
    id: "card-held",
    kind: "tool.action",
    account: "Northwind Linear",
    summary: "Comment on ACME-12: Pricing sent",
    heading: "Allow Atlas to comment in Linear?",
    yes_word: "Allow",
    no_word: "Deny",
    always_allow: false,
    email: null,
    tool_action: { app: "Linear", lines: [{ label: "Comment", value: "Pricing sent" }] },
    paused_by_rule: ASK,
    place: "approvals",
  });
  const answers: (() => void)[] = [];
  const read = engine.handlers["auto_review.read"];
  engine.handlers["auto_review.read"] = (params, exchange) =>
    void answers.push(() => read(params, exchange));
  const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
  await railTo(user, /^Needs you/);
  const card = await screen.findByRole("region", {
    name: cardOf("Comment on ACME-12: Pricing sent"),
  });
  const box = within(card).getByRole("region", { name: cardOf("Paused by your Ask first rule") });
  await user.click(within(box).getByRole("button", { name: "Edit rule" }));
  await screen.findByRole("region", { name: cardOf("Auto-review") });
  const calendar = railKey("Calendar");
  act(() => calendar.focus());
  act(() => {
    for (const answer of answers.splice(0)) answer();
  });
  const rule = await screen.findByRole("textbox", { name: "Rule" });
  await frame();
  expect(rule).toHaveValue(ASK);
  expect(document.activeElement).toBe(calendar);
});
