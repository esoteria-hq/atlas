// What the palette lists for what is typed: rows by name, then chats by the words in them.
import { useStore } from "@nanostores/react";
import { useCodeSessionList } from "../../api/code-sessions";
import { useTeammates } from "../../api/teammates";
import { sessionName, useChatStores } from "../session";
import {
  byGroup,
  MAX_HITS,
  MAX_SCOPE_HITS,
  type PaletteFilter,
  type PaletteRow,
  type PaletteScope,
  rankRows,
  rowMatchesFilter,
  rowMatchesScope,
} from "./palette-rows";
import { useMadeRows, usePaletteRows } from "./palette-sources";

export function useHits(
  typed: string,
  scope: PaletteScope,
  filter: PaletteFilter | null,
  actionRows: readonly PaletteRow[],
): PaletteRow[] {
  const rows = usePaletteRows(typed);
  const made = useMadeRows(typed);
  const list = useStore(useChatStores().sessions.$sessions);
  const found = list.found;
  const teammates = useTeammates({ includeHidden: true }).data ?? [];
  const boundCode = useCodeSessionList().data ?? [];
  const teammateBySession = new Map(teammates.map((member) => [member.session_id, member]));
  const codeIds = new Set([
    ...list.sessions.filter((session) => Boolean(session.code)).map((session) => session.id),
    ...boundCode.map((session) => session.session_id),
  ]);
  const allRows = [...rows, ...made, ...actionRows];
  const ranked = rankRows(allRows, typed, { scope, filter });
  const limit = scope === "all" ? MAX_HITS : MAX_SCOPE_HITS;
  const seenKeys = new Set(ranked.map((row) => row.key));

  const byWords = (typed.trim() ? (found ?? []) : [])
    .map((hit): PaletteRow => {
      const member = teammateBySession.get(hit.id);
      if (member) {
        return {
          key: `teammate:${member.id}`,
          group: "Team",
          label: member.name,
          icon: "team",
          to: { section: "session", opts: { id: hit.id } },
          snippet: hit.snippet,
        };
      }
      if (codeIds.has(hit.id)) {
        return {
          key: `code:${hit.id}`,
          group: "Code",
          label: sessionName(hit),
          icon: "eng",
          to: { section: "session", opts: { id: hit.id } },
          snippet: hit.snippet,
        };
      }
      return {
        key: `session:${hit.id}`,
        group: "Sessions",
        label: sessionName(hit),
        icon: "chat",
        to: { section: "session", opts: { id: hit.id } },
        snippet: hit.snippet,
      };
    })
    .filter(
      (row) =>
        !seenKeys.has(row.key) && rowMatchesScope(row, scope) && rowMatchesFilter(row, filter),
    );

  if (!typed.trim()) {
    return ranked.slice(0, limit);
  }

  // Reserve up to 3 slots for matching chats so pages, starters, and contacts never crowd out
  // full-text chat search results.
  const rankedSessions = ranked.filter((row) => row.group === "Sessions");
  const allSessions = [...rankedSessions, ...byWords];
  const nonSessions = ranked.filter((row) => row.group !== "Sessions");
  const reserved = Math.min(3, allSessions.length);
  const pickedNonSessions = nonSessions.slice(0, Math.max(0, limit - reserved));
  const pickedSessions = allSessions.slice(0, limit - pickedNonSessions.length);
  return byGroup([...pickedNonSessions, ...pickedSessions]);
}
