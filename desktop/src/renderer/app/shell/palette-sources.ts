// Where ⌘K's rows come from: one hook per kind of thing it finds.
import { useBacks } from "../../api/backs";
import { useStore } from "@nanostores/react";
import { useMeetings } from "../../api/meetings";
import { useRolodexFind } from "../../api/rolodex-pages";
import { dayWindow, meetingName } from "../calendar/calendar-words";
import { SECTIONS } from "../memory/memory-words";
import { useSelfHosted } from "../../api/self-hosted";
import { shownTabs } from "../settings/settings-parts";
import { nameOf } from "../rolodex/people-words";
import { sessionName, useChatStores } from "../session";
import { useConnectors } from "../../api/connectors";
import { useSkills } from "../../api/skills";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEngine } from "../../api/engine-context";
import { allPublishedQuery } from "../../api/published-files";
import { useNavigator } from "../../store/nav";
import { MADE_GROUP, openPiece, piecesForPalette } from "../make";
import {
  BUSINESS,
  DRAWN,
  isAreaId,
  needsApp,
  startersFor,
  useEveryAreaStarts,
  useStartStarter,
} from "../work";
import { useMinute } from "../../lib/use-now";
import { EVERY_PAGE } from "./nav";
import type { PaletteRow } from "./palette-rows";

/** The other words a page is found by: its heading, its old name, what it holds. */
const ALSO: Partial<Record<string, string>> = {
  work: "areas business",
  memory: "Memory remembers",
  trail: "What Atlas did Trail history log",
};

function usePageRows(): PaletteRow[] {
  const backs = useBacks();
  const pages = EVERY_PAGE.filter(
    (page) => backs.proactivity || backs.briefs || page.section !== "documents",
  );
  return [
    ...pages.map((page) => {
      const also = isAreaId(page.section)
        ? DRAWN.find((area) => area.id === page.section)?.also.join(" ")
        : ALSO[page.section];
      return {
        key: `page:${page.section}`,
        group: "Go to" as const,
        label: page.label,
        icon: page.icon,
        to: { section: page.section },
        ...(also !== undefined ? { also } : {}),
      };
    }),
    {
      key: "page:library",
      group: "Go to" as const,
      label: "Library",
      icon: "doc" as const,
      to: { section: "make" as const, opts: { tab: "library" } },
      also: "files links media downloads pinned archive",
    },
  ];
}

function useStarterRows(): PaletteRow[] {
  const skills = useSkills().data ?? [];
  const connectors = useConnectors().data?.connectors ?? [];
  const start = useStartStarter();
  const startsOf = useEveryAreaStarts(BUSINESS);
  return BUSINESS.flatMap((area) =>
    startersFor(startsOf(area).starters, skills, connectors).map((starter) => ({
      key: `starter:${starter.id}`,
      group: "Atlas does" as const,
      label: starter.title,
      sub: starter.canRun ? area.label : needsApp(starter.needsName ?? ""),
      icon: area.icon,
      to: starter.canRun
        ? { section: area.id }
        : {
            section: "connectors" as const,
            ...(starter.app
              ? { opts: { id: starter.app } }
              : starter.needs
                ? { opts: { tab: starter.needs } }
                : {}),
          },
      also: starter.say,
      ...(starter.canRun ? { run: () => void start(starter, area.id) } : {}),
    })),
  );
}

function useSessionRows(): PaletteRow[] {
  const list = useStore(useChatStores().sessions.$sessions);
  return list.sessions.map((session) => ({
    key: `session:${session.id}`,
    group: "Sessions",
    label: sessionName(session),
    icon: "chat",
    to: { section: "session", opts: { id: session.id } },
    ...(!session.title && session.preview !== undefined ? { also: session.preview } : {}),
  }));
}

function usePeopleRows(typed: string): PaletteRow[] {
  const found = useRolodexFind(typed, PEOPLE_FOUND).data?.pages ?? [];
  const others = found.flatMap((page): PaletteRow[] =>
    page.kind === "deal" || page.kind === "topic"
      ? [
          {
            key: `${page.kind}:${page.path}`,
            group: page.kind === "deal" ? "Deals" : "Topics",
            label: page.name,
            ...(page.company_name ? { sub: page.company_name } : {}),
            icon: page.kind === "deal" ? "sales" : "hash",
            to: { section: page.kind, opts: { id: page.path } },
          },
        ]
      : [],
  );
  const people = found
    .filter((page) => page.kind === "person")
    .map((page): PaletteRow => ({
      key: `person:${page.path}`,
      group: "People",
      label: nameOf({ name: page.name, email: page.emails[0] ?? "" }),
      ...(page.company_name ? { sub: page.company_name } : {}),
      ...(page.emails[0] !== undefined ? { also: page.emails[0] } : {}),
      icon: "people",
      to: { section: "person", opts: { id: page.emails[0] || page.path } },
    }));
  return [...people, ...others];
}

const PEOPLE_FOUND = 20;

function useMeetingRows(): PaletteRow[] {
  const [from, to] = dayWindow(useMinute());
  const meetings = useMeetings(from, to).data?.meetings ?? [];
  return meetings.map((m) => ({
    key: `meeting:${m.id}`,
    group: "Meetings",
    label: meetingName(m),
    sub: "Today",
    icon: "cal",
    to: { section: "meeting", opts: { id: m.id } },
  }));
}

const MEMORY_ROWS: readonly PaletteRow[] = [
  { label: "What Atlas remembers", tab: null },
  ...SECTIONS.map((s) => ({
    label: s.name,
    tab: s.key,
  })),
].map(({ label, tab }) => ({
  key: `memory:${label}`,
  group: "Memory" as const,
  label,
  icon: "book" as const,
  to: { section: "memory" as const, ...(tab ? { opts: { tab } } : {}) },
}));

function useSettingsRows(): PaletteRow[] {
  const selfHosted = useSelfHosted();
  return [
    ...shownTabs(selfHosted).map(([tab, label, icon]) => ({
      key: `settings:${tab}`,
      group: "Settings" as const,
      label,
      icon,
      ...(tab === "model" ? { also: "language speech image" } : {}),
      to: { section: "settings" as const, opts: { tab } },
    })),
    {
      key: "settings:connectors",
      group: "Settings" as const,
      label: "Connectors",
      icon: "plug" as const,
      to: { section: "connectors" as const },
    },
  ];
}

export function useMadeRows(typed: string): PaletteRow[] {
  const queries = useQueryClient();
  const navigator = useNavigator();
  // Passed `files` though `queries` holds it: the React compiler keeps an answer while its inputs
  // stay.
  const files = useQuery({ ...allPublishedQuery(useEngine()), select: (read) => read.files }).data;
  return piecesForPalette(queries, typed, files).map((piece) => ({
    key: `made:${piece.id}`,
    group: MADE_GROUP,
    label: piece.name,
    icon: "pen",
    to: { section: "make" },
    run: () => openPiece(navigator, piece.id),
  }));
}

export function usePaletteRows(typed: string): PaletteRow[] {
  return [
    ...usePageRows(),
    ...useStarterRows(),
    ...useSessionRows(),
    ...MEMORY_ROWS,
    ...useSettingsRows(),
    ...usePeopleRows(typed),
    ...useMeetingRows(),
  ];
}
