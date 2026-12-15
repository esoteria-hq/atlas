// What Atlas did, read from the engine: the Trail's records as the page's view models.
import type { TrailBy, TrailRecord as WireRecord } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";
import type {
  Link,
  TrailApi,
  TrailAttribution,
  TrailDisplay,
  TrailEntry,
  TrailFlags,
  TrailReceipt,
  TrailValue,
} from "./trail";
import { worthFrom } from "./worth";

const PAGE = 50;
const READ_AT_ONCE = 500;

function linkOf(link: WireRecord["link"]): Link | undefined {
  if (!link) return undefined;
  if (link.to === "routines") return { to: "routines" };
  if (link.to === "memory") return link.tab ? { to: "memory", tab: link.tab } : { to: "memory" };
  if (link.to === "settings")
    return link.tab ? { to: "settings", tab: link.tab } : { to: "settings" };
  return link.id ? { to: link.to, id: link.id } : undefined;
}

function byOf(by: TrailBy): NonNullable<TrailAttribution["by"]> {
  return { kind: by.kind, ...(by.name ? { name: by.name } : {}) };
}

export function recordOf(wire: WireRecord): TrailEntry {
  const link = linkOf(wire.link);
  const display: TrailDisplay = {
    ...(wire.detail ? { detail: wire.detail } : {}),
    ...(wire.live ? { live: wire.live } : {}),
    ...(wire.origin ? { from: wire.origin } : {}),
    ...(link ? { link } : {}),
    ...(wire.covers && wire.covers > 1 ? { covers: wire.covers } : {}),
  };
  const flags: TrailFlags = {
    ...(wire.out ? { out: true } : {}),
    ...(wire.seen ? {} : { unseen: true }),
    ...(wire.went_without_card ? { wentWithoutCard: true } : {}),
    ...(wire.done_for_you ? { doneForYou: true } : {}),
  };
  const attribution: TrailAttribution = {
    ...(wire.by ? { by: byOf(wire.by) } : {}),
    ...(wire.run ? { inboxRun: wire.run } : {}),
    ...(wire.yes_word ? { yes: wire.yes_word } : {}),
    ...(wire.undo ? { undo: wire.undo } : {}),
    ...(wire.area ? { area: wire.area } : {}),
  };
  const receipt: TrailReceipt = {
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
    ...(wire.changed?.length ? { changed: wire.changed } : {}),
  };
  const value: TrailValue = {
    ...(wire.financial ? { financial: wire.financial } : {}),
    ...(wire.answer
      ? { worth: "answer" as const }
      : wire.value && !wire.financial
        ? { worth: worthFrom(wire.value) }
        : {}),
  };
  return {
    id: wire.id,
    kind: wire.kind,
    at: wire.at === null ? null : new Date(wire.at * 1000).toISOString(),
    text: wire.text,
    ...(Object.keys(display).length ? { display } : {}),
    ...(Object.keys(flags).length ? { flags } : {}),
    ...(Object.keys(attribution).length ? { attribution } : {}),
    ...(Object.keys(receipt).length ? { receipt } : {}),
    ...(Object.keys(value).length ? { value } : {}),
  };
}

export function trailSources(engine: EngineClient): TrailApi {
  return {
    trail: async (before, words, area) => {
      const page = await engine.request("trail.list", {
        before,
        limit: PAGE,
        ...(words?.trim() ? { words: words.trim() } : {}),
        ...(area ? { area } : {}),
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

export const trailApi = defineEngineApi<TrailApi>("trail", trailSources);

export function useTrailApi(): TrailApi {
  return useEngineApi(trailApi);
}
