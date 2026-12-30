// Where ⌘K's rows come from: one hook per kind of thing it finds.
import { useStore } from "@nanostores/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useBacks } from "../../api/backs";
import { useCodeGitRepos, useCodeSessionCreate, useCodeSessionList } from "../../api/code-sessions";
import { useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { useMeetings } from "../../api/meetings";
import { kindWords, needWords, useNeeds } from "../../api/needs";
import { allPublishedQuery } from "../../api/published-files";
import { useRolodexFind } from "../../api/rolodex-pages";
import { useRoutines } from "../../api/routines";
import { useSelfHosted } from "../../api/self-hosted";
import { useSkills } from "../../api/skills";
import { useTeammates } from "../../api/teammates";
import { toast } from "../../components/toast";
import { useRepZone } from "../../api/settings";
import { dayOf } from "../../lib/day-clock";
import { dayKeyIn, dayStartIn, shortWhenOf } from "../../lib/time";
import { useMinute, useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { dayWindow, meetingName, timeOf } from "../calendar/calendar-words";
import { MADE_GROUP, openPiece, piecesForPalette } from "../make";
import { SECTIONS } from "../memory/memory-words";
import { needIcon, needLogo } from "../needs/need-marks";
import { nameOf } from "../rolodex/people-words";
import { sessionName, useChatStores } from "../session";
import { shownTabs } from "../settings/settings-parts";
import {
  BUSINESS,
  DRAWN,
  isAreaId,
  needsApp,
  startersFor,
  useEveryAreaStarts,
  useStartStarter,
} from "../work";
import { EVERY_PAGE } from "./nav";
import type { PaletteRow } from "./palette-rows";
import { revealRow } from "./reveal-row";

/** The same for a part of Settings: what it holds, the section it is in, what people call it. */
const PART_ALSO: Partial<Record<string, string>> = {
  model: "language speech image",
  stop: "rules emergency stop pause halt off",
  bringing: "rules how much quiet eager",
  reach: "rules approve allow",
  safety: "spending spend cap budget cost money",
  keys: "shortcuts keyboard microphone",
  account: "you devices sign out",
  vault: "passwords logins cards secrets",
  where: "computer server",
};

/** The other words a page is found by: its heading, its old name, what it holds. */
const ALSO: Partial<Record<string, string>> = {
  work: "areas business",
  rolodex: "Rolodex contacts directory",
  library: "files links media downloads pinned archive briefs artifacts",
  memory: "Memory remembers",
  trail: "What Atlas did Trail history log",
};

function useNeedRows(): PaletteRow[] {
  const { items } = useNeeds();
  return items
    .filter((need) => !need.heldBy && !need.leaving)
    .map((need): PaletteRow => {
      const words = needWords(need);
      const logo = needLogo(need);
      const sub = words.line || kindWords(need);
      return {
        key: `need:${need.key}`,
        group: "Needs you",
        label: words.title,
        sub,
        meta: {
          // Its heading says the rest wait; only what stops Atlas is marked.
          label: need.when === "now" ? "Now" : "",
          ...(need.when === "now" || need.when === "today" ? { today: true as const } : {}),
        },
        icon: logo ? { logo, icon: needIcon(need) } : needIcon(need),
        to:
          need.from === "approval"
            ? { section: "approvals", opts: { tab: need.part.card.id } }
            : { section: "approvals", opts: { id: need.work.id } },
      };
    });
}

function usePageRows(): PaletteRow[] {
  const backs = useBacks();
  const pages = EVERY_PAGE.filter(
    (page) => backs.proactivity || backs.briefs || page.section !== "documents",
  );
  return pages.map((page) => {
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
  });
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

function pathBasename(path: string): string {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? path;
}

function repoLabel(repo: string | undefined, workspace: string): string {
  const clean = (repo ?? "").trim().replace(/\.git$/, "");
  if (clean) {
    const parts = clean.split("/").filter(Boolean);
    return parts.at(-1) ?? clean;
  }
  return pathBasename(workspace);
}

function useTeamRows(typed: string): PaletteRow[] {
  const teammates = useTeammates({ includeHidden: true }).data ?? [];
  const shown = typed.trim() ? teammates : teammates.filter((member) => !member.hidden);
  return shown.map((member): PaletteRow => {
    const waiting = member.waiting_count ?? 0;
    const meta =
      waiting > 0
        ? { label: `${waiting} waiting`, today: true as const }
        : member.working
          ? { label: "Working", today: true as const }
          : { label: member.is_primary ? "Primary" : "Teammate" };
    return {
      key: `teammate:${member.id}`,
      group: "Team",
      label: member.name,
      sub: member.description.trim() || (member.is_primary ? "Primary teammate" : "Teammate"),
      also: `${member.label} teammate team agent${member.is_primary ? " primary" : ""}`.trim(),
      meta,
      icon: "team",
      to: { section: "session", opts: { id: member.session_id } },
    };
  });
}

function useCodeRows(): PaletteRow[] {
  const stores = useChatStores();
  const list = useStore(stores.sessions.$sessions);
  const bound = useCodeSessionList().data ?? [];
  const repos = useCodeGitRepos().data ?? [];
  const create = useCodeSessionCreate();
  const navigator = useNavigator();
  const zone = useRepZone();
  const today = new Date(dayStartIn(useNow(60_000), zone));
  const todayKey = dayKeyIn(today, zone);

  const boundById = new Map(bound.map((session) => [session.session_id, session]));
  const rows: PaletteRow[] = [];
  const seen = new Set<string>();

  for (const session of list.sessions) {
    if (!session.code || session.teammate_id) continue;
    seen.add(session.id);
    const view = boundById.get(session.id);
    const workspace = session.code.workspace;
    const name = repoLabel(view?.repo, workspace);
    const branch = session.code.branch || view?.branch || "";
    const atMs = session.last_activity_at > 0 ? session.last_activity_at * 1000 : null;
    const isToday = atMs !== null && dayKeyIn(atMs, zone) === todayKey;
    rows.push({
      key: `code:${session.id}`,
      group: "Code",
      label: sessionName(session),
      sub: branch ? `${name} · ${branch}` : name,
      also: [view?.repo, branch, workspace, !session.title ? session.preview : "", "code", "repo"]
        .filter(Boolean)
        .join(" "),
      meta:
        atMs !== null
          ? { label: shortWhenOf(atMs, today, zone), ...(isToday ? { today: true as const } : {}) }
          : { label: "Code" },
      icon: "eng",
      to: { section: "session", opts: { id: session.id } },
    });
  }

  for (const view of bound) {
    if (seen.has(view.session_id)) continue;
    seen.add(view.session_id);
    const name = repoLabel(view.repo, view.workspace_root);
    const branch = view.branch ?? "";
    const at = view.last_activity_at ?? view.updated_at ?? 0;
    const atMs = at > 0 ? at * 1000 : null;
    const isToday = atMs !== null && dayKeyIn(atMs, zone) === todayKey;
    rows.push({
      key: `code:${view.session_id}`,
      group: "Code",
      label: view.title?.trim() || name,
      sub: branch ? `${name} · ${branch}` : name,
      also: [view.repo, branch, view.workspace_root, "code", "repo"].filter(Boolean).join(" "),
      meta:
        atMs !== null
          ? { label: shortWhenOf(atMs, today, zone), ...(isToday ? { today: true as const } : {}) }
          : { label: "Code" },
      icon: "eng",
      to: { section: "session", opts: { id: view.session_id } },
    });
  }

  for (const repo of repos) {
    const branch = repo.branch ?? "";
    rows.push({
      key: `repo:${repo.path}`,
      group: "Code",
      label: repo.name,
      sub: branch ? `New code thread · ${branch}` : "New code thread",
      also: [repo.repo, repo.path, branch, "code", "repo", "repository"].filter(Boolean).join(" "),
      meta: { label: "Repo" },
      icon: "folder",
      to: { section: "session" },
      run: () => {
        void create
          .mutateAsync({ workspace_root: repo.path })
          .then((made) => {
            stores.sessions.refresh();
            if ("session" in made) navigator.go("session", { id: made.session.session_id });
          })
          .catch((error: unknown) => {
            toast(
              error instanceof Error
                ? error.message
                : `Atlas couldn't open ${pathBasename(repo.path)}.`,
            );
          });
      },
    });
  }

  return rows;
}

function useSessionRows(): PaletteRow[] {
  const list = useStore(useChatStores().sessions.$sessions);
  const zone = useRepZone();
  const today = new Date(dayStartIn(useNow(60_000), zone));
  const todayKey = dayKeyIn(today, zone);
  return list.sessions
    .filter((session) => !session.teammate_id && !session.code)
    .map((session): PaletteRow => {
      const atMs = session.last_activity_at > 0 ? session.last_activity_at * 1000 : null;
      const isToday = atMs !== null && dayKeyIn(atMs, zone) === todayKey;
      return {
        key: `session:${session.id}`,
        group: "Sessions",
        label: sessionName(session),
        icon: "chat",
        to: { section: "session", opts: { id: session.id } },
        ...(atMs !== null
          ? {
              meta: {
                label: shortWhenOf(atMs, today, zone),
                ...(isToday ? { today: true as const } : {}),
              },
            }
          : {}),
        ...(!session.title && session.preview !== undefined ? { also: session.preview } : {}),
      };
    });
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
            meta: { label: page.kind === "deal" ? "Deal" : "Topic" },
            icon: page.kind === "deal" ? "deals" : "hash",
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
      meta: { label: "Person" },
      icon: "people",
      to: { section: "person", opts: { id: page.emails[0] || page.path } },
    }));
  return [...people, ...others];
}

const PEOPLE_FOUND = 20;

function useMeetingRows(): PaletteRow[] {
  const zone = useRepZone();
  const [from, to] = dayWindow(dayOf(useMinute().getTime(), zone), zone);
  const meetings = useMeetings(from, to).data?.meetings ?? [];
  return meetings.map((m) => ({
    key: `meeting:${m.id}`,
    group: "Meetings",
    label: meetingName(m),
    sub: `Today · ${timeOf(m, zone)}`,
    meta: { label: "", today: true },
    icon: "cal",
    to: { section: "meeting", opts: { id: m.id } },
  }));
}

function useRoutineRows(): PaletteRow[] {
  const routines = useRoutines().data?.routines ?? [];
  return routines.map((routine): PaletteRow => ({
    key: `routine:${routine.id}`,
    group: "Routines",
    label: routine.name,
    ...(routine.cadence || routine.does ? { sub: routine.cadence || routine.does } : {}),
    meta: { label: routine.on ? "Active" : "Paused" },
    icon: "repeat",
    to: { section: "routines", opts: { id: routine.id } },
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
  const navigator = useNavigator();
  const selfHosted = useSelfHosted();
  return [
    ...shownTabs(selfHosted).map(([tab, label, icon]) => ({
      key: `settings:${tab}`,
      group: "Settings" as const,
      label,
      icon,
      ...(PART_ALSO[tab] ? { also: PART_ALSO[tab] } : {}),
      to: { section: "settings" as const, opts: { tab } },
    })),
    {
      key: "settings:theme",
      group: "Settings" as const,
      label: "Theme",
      icon: "sun" as const,
      also: "appearance light dark obsidian mode look",
      to: { section: "settings" as const, opts: { tab: "account" } },
      run: () => {
        navigator.go("settings", { tab: "account" });
        revealRow("appearance");
      },
    },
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
    meta: { label: "Library" },
    icon: "pen",
    to: { section: "make" },
    run: () => openPiece(navigator, piece.id),
  }));
}

export function usePaletteRows(typed: string): PaletteRow[] {
  return [
    ...useNeedRows(),
    ...useTeamRows(typed),
    ...useCodeRows(),
    ...usePageRows(),
    ...useStarterRows(),
    ...useSessionRows(),
    ...useMeetingRows(),
    ...usePeopleRows(typed),
    ...useRoutineRows(),
    ...MEMORY_ROWS,
    ...useSettingsRows(),
  ];
}
