// Which area a thing belongs to: pure rules over what the desktop already has.
import { type ApprovalCard, type ExecutionCard, KIND_FACTS } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import type { TrailRecord } from "../../api/trail";
import type { Need } from "../../api/needs";
import { appOf } from "../approvals";
import { type Category, connectorCategory } from "../connectors";
import { AREAS, type AreaId, isAreaId } from "./areas";

export interface AreaInputs {
  connectors: readonly Connector[];
  campaignSessions?: ReadonlySet<string>;
}

function engineArea(thing: object): AreaId | null | undefined {
  const area = (thing as { area?: unknown }).area;
  if (area === undefined || area === null) return undefined;
  if (isAreaId(area)) return area;
  if (import.meta.env.DEV) console.info(`Atlas sent an area the desktop does not know: ${area}`);
  return null;
}

/** The area whose apps hold `category`, in table order; null when none does. */
export function areaOfCategory(category: Category | null): AreaId | null {
  if (!category) return null;
  return AREAS.find((area) => area.apps.includes(category))?.id ?? null;
}

export function areaOfConnector(connector: Connector): AreaId | null {
  return areaOfCategory(connectorCategory(connector));
}

const byName = (connectors: readonly Connector[], name: string | null | undefined) =>
  name ? connectors.find((c) => c.name.toLowerCase() === name.toLowerCase()) : undefined;

const byId = (connectors: readonly Connector[], id: string | null | undefined) =>
  id ? connectors.find((c) => (c.connector ?? c.id) === id || c.id === id) : undefined;

function cardCategory(card: ApprovalCard, connectors: readonly Connector[]): Category | null {
  const providers = KIND_FACTS[card.kind].accountProviders;
  if (providers.length > 0) {
    const listed = connectors.find((c) => providers.includes(c.connector ?? c.id));
    return listed ? connectorCategory(listed) : "communication";
  }
  const app = byName(connectors, appOf(card));
  return app ? connectorCategory(app) : null;
}

const hasApp = (card: ApprovalCard) =>
  KIND_FACTS[card.kind].accountProviders.length > 0 || !!appOf(card);

const bookOfCard = (card: ApprovalCard) =>
  card.financial?.category ?? card.value?.book ?? card.category ?? null;

export function areaOfCard(card: ApprovalCard, inputs: AreaInputs): AreaId | null {
  const own = engineArea(card);
  if (own !== undefined) return own;
  if (card.kind === "instantly.send" || card.campaign) return "sales";
  if (inputs.campaignSessions?.has(card.session_id)) return "sales";
  if (card.kind === "finance.write" || card.kind === "finance.buy") return "finance";
  if (bookOfCard(card) === "save" && !hasApp(card)) return "finance";
  return areaOfCategory(cardCategory(card, inputs.connectors));
}

/** Its engine area, else the area of the app it is stuck on. */
export function areaOfWork(work: ExecutionCard, inputs: AreaInputs): AreaId | null {
  const own = engineArea(work);
  if (own !== undefined) return own;
  if (inputs.campaignSessions?.has(work.task.session_id)) return "sales";
  const app = byId(inputs.connectors, work.stuck_connector);
  return app ? areaOfConnector(app) : null;
}

export function areaOfNeed(need: Need, inputs: AreaInputs): AreaId | null {
  return need.from === "approval"
    ? areaOfCard(need.part.card, inputs)
    : areaOfWork(need.work, inputs);
}

/** The area of a Trail record: its engine area, else its app's category. */
export function areaOfAct(record: TrailRecord, inputs: AreaInputs): AreaId | null {
  const own = engineArea(record);
  if (own !== undefined) return own;
  const app = byName(inputs.connectors, record.opens?.app);
  return app ? areaOfConnector(app) : null;
}

export function areaOfSuggestion(id: string): AreaId | null {
  return AREAS.find((area) => area.suggestions.includes(id))?.id ?? null;
}

const MADE_KINDS: ReadonlySet<string> = new Set([
  "image",
  "office",
  "canvas",
  "video",
  "pdf",
  "doc",
]);

/** Make for a picture, an office file, a Canvas, a video, a PDF or a Doc; else its engine area. */
export function areaOfFile(file: { kind: string }): AreaId | null {
  const own = engineArea(file);
  if (own !== undefined) return own;
  return MADE_KINDS.has(file.kind) ? "make" : null;
}

/** Things Atlas is stopped on in `area`, from the needs; a held card is part of its blocker. */
export function stoppedIn(area: AreaId, needs: readonly Need[], inputs: AreaInputs): number {
  return needs.filter(
    (need) => !need.heldBy && need.when === "now" && areaOfNeed(need, inputs) === area,
  ).length;
}
