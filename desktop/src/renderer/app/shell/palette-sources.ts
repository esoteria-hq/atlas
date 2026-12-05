// Where ⌘K's rows come from: one hook per kind of thing it finds. A page that joins ⌘K (Memory,
// Settings) adds its hook here.
import { useSources } from "../../api/sources";
import { useStore } from "@nanostores/react";
import { useMeetings } from "../../api/meetings";
import { useRolodexFind } from "../../api/rolodex-pages";
import { dayWindow, meetingName } from "../calendar/calendar-words";
import { SECTIONS } from "../memory/memory-words";
import { TABS } from "../settings/settings-parts";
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
  DRAWN,
  isAreaId,
  needsApp,
  startersFor,
  useEveryAreaStarts,
  useStartStarter,
} from "../work";
import { EVERY_PAGE } from "./nav";
import type { PaletteRow } from "./palette-rows";

/** The other words a page is found by: its heading, its old name, what it holds. */
const ALSO: Partial<Record<string, string>> = {
  work: "areas business",
  memory: "Memory remembers",
  trail: "Trail history log",
};

function usePageRows(): PaletteRow[] {
  const { backs } = useSources();
  // Documents are proactivity's: none to go to until this Atlas writes them.
  const pages = EVERY_PAGE.filter(
    (page) => backs.proactivity || backs.briefs || page.section !== "documents",
  );
  return pages.map((page) => ({
    key: `page:${page.section}`,
    group: "Go to",
    label: page.label,
    icon: page.icon,
    to: { section: page.section },
    // An area is found by its other names too (S18): Sales by outreach, Make by visuals.
    also: isAreaId(page.section)
      ? DRAWN.find((area) => area.id === page.section)?.also.join(" ")
      : ALSO[page.section],
  }));
}

/** What a test proves Atlas does in each drawn area, by its title (S18): Return starts it as the
 * area page does; one that needs an app says so and opens its connect steps. */
function useStarterRows(): PaletteRow[] {
  const skills = useSkills().data ?? [];
  const connectors = useConnectors().data?.connectors ?? [];
  const start = useStartStarter();
  const startsOf = useEveryAreaStarts(DRAWN);
  return DRAWN.flatMap((area) =>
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
            opts: starter.app ? { id: starter.app } : { tab: starter.needs },
          },
      also: starter.say,
      run: starter.canRun ? () => void start(starter, area.id) : undefined,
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
    // A chat still unnamed ("New chat") is found by its first message.
    also: session.title ? undefined : session.preview,
  }));
}

/** The people whose Rolodex pages hold the words typed, as the engine finds them, whoever they
 * are: by name, their company beside it, found by their address too; and the deals' and topics'
 * pages. Each opens its page. */
function usePeopleRows(typed: string): PaletteRow[] {
  const found = useRolodexFind(typed, PEOPLE_FOUND).data?.pages ?? [];
  const others = found.flatMap((page): PaletteRow[] =>
    page.kind === "deal" || page.kind === "topic"
      ? [
          {
            key: `${page.kind}:${page.path}`,
            group: page.kind === "deal" ? "Deals" : "Topics",
            label: page.name,
            sub: page.company_name ?? undefined,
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
      sub: page.company_name ?? undefined,
      also: page.emails[0],
      icon: "people",
      // Their Rolodex page is the one holding their address (rolodex.page by handle).
      to: { section: "person", opts: { id: page.emails[0] || page.path } },
    }));
  return [...people, ...others];
}

/** The most people ⌘K asks the engine for. */
const PEOPLE_FOUND = 20;

/** Today's meetings, each opening its page. */
function useMeetingRows(): PaletteRow[] {
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const [from, to] = dayWindow(new Date());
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

/** Memory's short lists and each memory file's section. */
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

/** Settings' tabs, each with its own icon, then Connectors, as Settings lists them. */
const SETTINGS_ROWS: readonly PaletteRow[] = [
  ...TABS.map(([tab, label, icon]) => ({
    key: `settings:${tab}`,
    group: "Settings" as const,
    label,
    icon,
    to: { section: "settings" as const, opts: { tab } },
  })),
  {
    key: "settings:connectors",
    group: "Settings",
    label: "Connectors",
    icon: "plug",
    to: { section: "connectors" },
  },
];

/** Make's pieces the typed words find, under `Made`, five at most, newest first (S18): found by
 * name or what was asked, from what the window already holds; Return opens the piece on Make. */
export function useMadeRows(typed: string): PaletteRow[] {
  const queries = useQueryClient();
  const navigator = useNavigator();
  // Read as ⌘K opens when the window holds no gallery yet (Make not opened, the read ahead not in);
  // the rows come in when it answers. Its files are an input, so the rows are found again when
  // they arrive (the compiler keeps a call's answer while its inputs stay the same).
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

/** Every row ⌘K can find for what was typed, before ranking. */
export function usePaletteRows(typed: string): PaletteRow[] {
  return [
    ...usePageRows(),
    ...useStarterRows(),
    ...useSessionRows(),
    ...MEMORY_ROWS,
    ...SETTINGS_ROWS,
    ...usePeopleRows(typed),
    ...useMeetingRows(),
  ];
}
