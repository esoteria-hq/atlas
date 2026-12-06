// Fixtures for the work areas' tests (FIX-SPEC-R6 S1 to S4, S23): connectors, cards waiting on
// the user, Atlas's own stuck work and Trail records, each as small as the rules read.
import type { ApprovalCard, ExecutionCard } from "../../src/contract/generated";
import type { Connector } from "../../src/renderer/api/connectors";
import type { Need } from "../../src/renderer/api/needs";
import type { TrailRecord } from "../../src/renderer/api/trail";
import { screen } from "@testing-library/react";
import { type AreaId, AREAS } from "../../src/renderer/app/work/areas";
import { waitingPart } from "../../src/renderer/store/approvals";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo } from "./open-main-window";
import { PRICING_DRAFT } from "./fake-execution-reviews";

export function connector(
  id: string,
  name: string,
  shelf: string,
  status: Connector["status"] = "on",
): Connector {
  return {
    id,
    name,
    shelf,
    status,
    monogram: name.slice(0, 2),
    what: "",
    reads: "",
    connect: null,
  };
}

export const HUBSPOT = connector("hubspot", "HubSpot", "crm");
export const STRIPE = connector("stripe", "Stripe", "finance");
export const SLACK = connector("slack", "Slack", "chat");
export const GMAIL = connector("google", "Gmail", "mail_and_calendar");
export const CONNECTORS = [HUBSPOT, STRIPE, SLACK, GMAIL];

export const card = (id: string, extra: Partial<ApprovalCard> = {}): ApprovalCard => ({
  ...structuredClone(PRICING_DRAFT),
  id,
  ...extra,
});

export const cardNeed = (
  c: ApprovalCard,
  when: Need["when"] = "today",
  extra: { group?: ApprovalCard[]; heldBy?: string } = {},
): Need => ({
  key: `card:${c.id}`,
  kind: "yes",
  when,
  at: c.proposed_at,
  from: "approval",
  part: waitingPart(c),
  ...(extra.group ? { group: extra.group.map(waitingPart) } : {}),
  ...(extra.heldBy ? { heldBy: extra.heldBy } : {}),
});

export function workNeed(
  id: string,
  stuckConnector: string | null,
  extra: Record<string, unknown> = {},
): Need {
  const work = {
    id,
    title: `Work ${id}`,
    origin: { kind: "connection", id: stuckConnector ?? "none" },
    stuck_connector: stuckConnector,
    stuck_fix: "connect",
    routine_id: null,
    scheduled_at: 0,
    task: { id: `task-${id}`, session_id: `work-${id}` },
    ...extra,
  } as unknown as ExecutionCard;
  return { key: `work:${id}`, kind: "unblock", when: "now", at: 0, from: "work", work };
}

export const act = (id: string, extra: Partial<TrailRecord> = {}): TrailRecord => ({
  id,
  kind: "did",
  at: "2026-11-10T12:00:00.000Z",
  text: `Act ${id}`,
  ...extra,
});

/** An engine whose skills back every starter, with a mailbox unless `mail` is false. */
export function engineWith({ mail = true }: { mail?: boolean } = {}) {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  // The fake engine's own identifier for the user. allow-word: rep
  if (mail) engine.rep.mailbox = { provider: "google", address: "jordan@acme.com" } as never; // allow-word: rep
  return engine;
}

/** Opens the main window on the area the rail names `label`. */
export async function open(
  engine: FakeEngine,
  label: string,
  options: Omit<Parameters<typeof openMainWindow>[0], "engine"> = {},
) {
  const opened = await openMainWindow({ engine, ...options });
  // Waits for the rail: a window given a page copy draws once that copy is read, which can land
  // after openMainWindow settles (as searchTo waits for its key).
  await screen.findByRole("navigation", { name: "Atlas" });
  await railTo(opened.user, label);
  await screen.findByRole("heading", { level: 1, name: label });
  return opened;
}

/** A routine suggestion as the engine sends one, with `evidence`, in `area`. */
export const quiet = (id: string, evidence: string, area: AreaId = "sales") => ({
  id,
  area,
  name: id,
  what: "Finds the open deals with no word from the buyer in two weeks.",
  cadence: "every Monday",
  evidence,
});
