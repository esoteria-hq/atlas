// What Atlas did, read from the engine in every build (`trail.list`, `trail.read`): the Trail's
// records as the page's view models, times as ISO, a card's worth as the app shows worth.
import type { TrailBy, TrailRecord as WireRecord } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";
import type { Link, TrailRecord } from "./trail";
import { worthFrom } from "./worth";

/** The Trail's reads and changes the engine serves. */
export type TrailFromEngine = "trail" | "markTrailRead";

/** How many records a page holds. */
const PAGE = 50;
/** The most rows one `trail.read` marks. */
const READ_AT_ONCE = 500;

function linkOf(link: WireRecord["link"]): Link | undefined {
  if (!link) return undefined;
  if (link.to === "routines") return { to: "routines" };
  if (link.to === "memory") return link.tab ? { to: "memory", tab: link.tab } : { to: "memory" };
  if (link.to === "settings")
    return link.tab ? { to: "settings", tab: link.tab } : { to: "settings" };
  return link.id ? { to: link.to, id: link.id } : undefined;
}

/** An area the engine put on a record (engine ask 3), kept as sent; none where it sent none. */
function areaOf(wire: WireRecord): { area?: string } {
  const area: unknown = Reflect.get(wire, "area");
  return typeof area === "string" ? { area } : {};
}

function byOf(by: TrailBy): NonNullable<TrailRecord["by"]> {
  return { kind: by.kind, ...(by.name ? { name: by.name } : {}) };
}

export function recordOf(wire: WireRecord): TrailRecord {
  return {
    id: wire.id,
    kind: wire.kind,
    at: wire.at === null ? null : new Date(wire.at * 1000).toISOString(),
    text: wire.text,
    ...(wire.detail ? { detail: wire.detail } : {}),
    ...(wire.live ? { live: wire.live } : {}),
    ...(wire.origin ? { from: wire.origin } : {}),
    ...(linkOf(wire.link) ? { link: linkOf(wire.link) } : {}),
    ...(wire.run ? { inboxRun: wire.run } : {}),
    ...(wire.out ? { out: true } : {}),
    ...(wire.by ? { by: byOf(wire.by) } : {}),
    // The engine marks the month's answers, researched or not: the Answers door lists the very
    // cards its count counts (`month_worth.ANSWERED`).
    ...(wire.financial ? { financial: wire.financial } : {}),
    // The engine marks the month's answers, researched or not, so the Answers door lists the very
    // cards its count counts (`month_worth.ANSWERED`).
    ...(wire.answer
      ? { worth: "answer" as const }
      : wire.value && !wire.financial
        ? { worth: worthFrom(wire.value) }
        : {}),
    ...(wire.sent
      ? {
          sent: {
            ...(wire.sent.to.length ? { to: wire.sent.to } : {}),
            ...(wire.sent.subject ? { subject: wire.sent.subject } : {}),
            body: wire.sent.body,
          },
        }
      : {}),
    ...(wire.opens ? { opens: wire.opens } : {}),
    ...(wire.seen ? {} : { unseen: true }),
    ...(wire.went_without_card ? { wentWithoutCard: true } : {}),
    ...(wire.done_for_you ? { doneForYou: true } : {}),
    ...(wire.changed?.length ? { changed: wire.changed } : {}),
    ...(wire.covers && wire.covers > 1 ? { covers: wire.covers } : {}),
    ...(wire.yes_word ? { yes: wire.yes_word } : {}),
    ...(wire.undo ? { undo: wire.undo } : {}),
    // Engine ask 3 (FIX-SPEC-R6): an area on a record, read defensively until the contract has it.
    ...areaOf(wire),
  };
}

export function trailSources(engine: EngineClient): Pick<AtlasSources, TrailFromEngine> {
  return {
    trail: async (before, words) => {
      const page = await engine.request("trail.list", {
        before,
        limit: PAGE,
        ...(words?.trim() ? { words: words.trim() } : {}),
      });
      return {
        records: page.records.map(recordOf),
        next: page.next,
        counts: page.counts,
        today: page.today,
        month: page.month.map(({ by, count }) => ({ ...(by ? { by: byOf(by) } : {}), count })),
        unreadable: page.unreadable,
      };
    },
    markTrailRead: async (ids) => {
      for (let from = 0; from < ids.length; from += READ_AT_ONCE)
        await engine.once("trail.read", { ids: ids.slice(from, from + READ_AT_ONCE) });
    },
  };
}
