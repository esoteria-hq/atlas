// Fixtures for the work areas' tests.
import type { ApprovalCard, ExecutionCard } from "../../src/contract/generated";
import type { Connector } from "../../src/renderer/api/connectors";
import type { Need } from "../../src/renderer/api/needs";
import type { TrailEntry } from "../../src/renderer/api/trail";
import { screen } from "@testing-library/react";
import { type AreaId, AREAS } from "../../src/renderer/app/work/areas";
import { waitingPart } from "../../src/renderer/store/approvals";
import { FakeEngine } from "./fake-engine";
import { engineSkill } from "./fake-skills";
import { openMainWindow, railTo, reachAtlas } from "./open-main-window";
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
  stops: when === "now",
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
    stuck: { fix: "connect" as const, reason: "", connector: stuckConnector },
    disposition: { kind: "active" as const },
    routine_id: null,
    scheduled_at: 0,
    task: { id: `task-${id}`, session_id: `work-${id}` },
    ...extra,
  } as unknown as ExecutionCard;
  return {
    key: `work:${id}`,
    kind: "unblock",
    when: "now",
    stops: true,
    at: 0,
    from: "work",
    work,
  };
}

export const act = (id: string, extra: Partial<TrailEntry> = {}): TrailEntry => ({
  id,
  kind: "did",
  at: "2026-11-10T12:00:00.000Z",
  text: `Act ${id}`,
  ...extra,
});

export function engineWith({ mail = true }: { mail?: boolean } = {}) {
  const engine = new FakeEngine();
  engine.skills.entries = AREAS.flatMap((area) => area.starters.map((s) => engineSkill(s.skill)));
  // The fake engine's own identifier for the user. allow-word: rep
  if (mail) engine.rep.mailbox = { provider: "google", address: "jordan@acme.com" } as never; // allow-word: rep
  return engine;
}

export async function open(
  engine: FakeEngine,
  label: string,
  options: Omit<Parameters<typeof openMainWindow>[0], "engine"> = {},
) {
  const opened = await openMainWindow({ engine, ...options });
  await railTo(opened.user, label);
  await screen.findByRole("heading", { level: 1, name: label });
  return opened;
}

/** An area's box, once it has been reached for. */
export const areaBox = () =>
  document.querySelector<HTMLTextAreaElement>("[data-ask-float][data-open] [data-area-box]");

/** Reaches for the page's box unless it is open already. */
export function unfoldBox(): void {
  if (!document.querySelector("[data-ask-float][data-open]")) reachAtlas();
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
