// Which area a thing belongs to (FIX-SPEC-R6 S4): pure rules over what the desktop already has.
// An `area` the engine puts on a thing wins (engine ask 3); until then a campaign's work is Sales,
// a Finance card is Finance, a Save card with no app is Finance, and anything else takes the area
// whose apps hold its app's business category. Mail, calendar and Slack are `communication`,
// which no area lists, so their work has no area unless a rule above caught it. Money is never
// summed here and an area is never read from a thing's words.
import { type ApprovalCard, type ExecutionCard, KIND_FACTS } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import type { TrailRecord } from "../../api/trail";
import type { Need } from "../../api/needs";
import { appOf } from "../approvals";
import { type Category, connectorCategory } from "../connectors";
import { AREAS, type AreaId, isAreaId } from "./areas";

/** What the rules read beside the thing: the connectors the profile lists, and the chats of the
 * user's campaigns (`campaign.list`'s `session_id`), whose cards are a campaign's. */
export interface AreaInputs {
  connectors: readonly Connector[];
  campaignSessions?: ReadonlySet<string>;
}

/** The engine's own area on a thing, read defensively: absent is undefined; one the desktop does
 * not know is null, so the thing has no area and shows where it shows today (S24). */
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

/** The area of a connector, by its business category. */
export function areaOfConnector(connector: Connector): AreaId | null {
  return areaOfCategory(connectorCategory(connector));
}

const byName = (connectors: readonly Connector[], name: string | null | undefined) =>
  name ? connectors.find((c) => c.name.toLowerCase() === name.toLowerCase()) : undefined;

const byId = (connectors: readonly Connector[], id: string | null | undefined) =>
  id ? connectors.find((c) => (c.connector ?? c.id) === id || c.id === id) : undefined;

/** The business category of the app a card acts in: its account's provider for a kind that acts
 * as the user's own account, else the app it names, matched to a listed connector. Null when the
 * card names no app or the app is not listed. */
function cardCategory(card: ApprovalCard, connectors: readonly Connector[]): Category | null {
  const providers = KIND_FACTS[card.kind].accountProviders;
  if (providers.length > 0) {
    const listed = connectors.find((c) => providers.includes(c.connector ?? c.id));
    // Mail, calendar and Slack: the providers' own category, listed or not.
    return listed ? connectorCategory(listed) : "communication";
  }
  const app = byName(connectors, appOf(card));
  return app ? connectorCategory(app) : null;
}

const hasApp = (card: ApprovalCard) =>
  KIND_FACTS[card.kind].accountProviders.length > 0 || !!appOf(card);

/** The book a card's money is in, from what the engine researched, the deal it reaches, or its
 * category. */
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

/** The area of Atlas's own work that waits on the user: its engine area, else the app it is
 * stuck on. */
export function areaOfWork(work: ExecutionCard, inputs: AreaInputs): AreaId | null {
  const own = engineArea(work);
  if (own !== undefined) return own;
  if (inputs.campaignSessions?.has(work.task.session_id)) return "sales";
  const app = byId(inputs.connectors, work.stuck_connector);
  return app ? areaOfConnector(app) : null;
}

/** The area of something on Needs you. */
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

/** The area a routine suggestion belongs to, by its id. */
export function areaOfSuggestion(id: string): AreaId | null {
  return AREAS.find((area) => area.suggestions.includes(id))?.id ?? null;
}

/** The kinds of published file Make shows. */
const MADE_KINDS: ReadonlySet<string> = new Set([
  "image",
  "office",
  "canvas",
  "video",
  "pdf",
  "doc",
]);

/** A published file's area: Make for a picture, an office file, a Canvas, a video, a PDF or a
 * Doc; else its engine area, else none. */
export function areaOfFile(file: { kind: string }): AreaId | null {
  const own = engineArea(file);
  if (own !== undefined) return own;
  return MADE_KINDS.has(file.kind) ? "make" : null;
}

/** What needs the user in `area`: the one rule an area page, its card on the Work page and its
 * row in the rail all count by. A held card is part of its blocker and is not counted, as
 * everywhere (R70). */
export function needsIn(area: AreaId, needs: readonly Need[], inputs: AreaInputs): Need[] {
  return needs.filter((need) => !need.heldBy && areaOfNeed(need, inputs) === area);
}

/** How many things Atlas is stopped on in `area`: the rail's pause mark (S3). */
export function stoppedIn(area: AreaId, needs: readonly Need[], inputs: AreaInputs): number {
  return needsIn(area, needs, inputs).filter((need) => need.when === "now").length;
}
