// ⌘K: one centered box over the page to filter, find anything, act on it, or ask Atlas.
import { useStore } from "@nanostores/react";
import { Fragment, type KeyboardEvent, useEffect, useState } from "react";
import { useCodeSessionList } from "../../api/code-sessions";
import { useNeedingCount } from "../../api/needs";
import { useTeammates } from "../../api/teammates";
import { Icon } from "../../components/icon";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Keycap } from "../../components/ui/keycap";
import { composeKeyOf, composeKeyWords } from "../../lib/compose-key";
import { onPcKeyboard } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { sessionName, startSession, useChatStores } from "../session";
import { PaletteOption } from "./PaletteOption";
import {
  MAX_HITS,
  MAX_SCOPE_HITS,
  PALETTE_FILTERS,
  PALETTE_SCOPES,
  type PaletteFilter,
  type PaletteGroup,
  type PaletteRow,
  type PaletteScope,
  rankRows,
  rowMatchesFilter,
  rowMatchesScope,
} from "./palette-rows";
import { useMadeRows, usePaletteRows } from "./palette-sources";

const ASK = "ask";

const COMPOSE_PROMPTS: readonly string[] = [
  "Summarize what needs my attention today",
  "Prep talking points for my next meeting",
  "What did Atlas finish today?",
];

function groupHeading(group: PaletteGroup, typing: boolean): string {
  if (group === "Sessions") return typing ? "Chats" : "Recent chats";
  return group;
}

export function Palette({
  open,
  onClose,
  onNewTeammate,
  onOpenCode,
}: {
  open: boolean;
  onClose: () => void;
  onNewTeammate: () => void;
  onOpenCode: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      {open && (
        <PaletteBox onClose={onClose} onNewTeammate={onNewTeammate} onOpenCode={onOpenCode} />
      )}
    </Dialog>
  );
}

function PaletteBox({
  onClose,
  onNewTeammate,
  onOpenCode,
}: {
  onClose: () => void;
  onNewTeammate: () => void;
  onOpenCode: () => void;
}) {
  const { chat, sessions } = useChatStores();
  const navigator = useNavigator();
  const waiting = useNeedingCount();
  const [typed, setTyped] = useState("");
  const [mode, setMode] = useState<"search" | "compose">("search");
  const [scope, setScope] = useState<PaletteScope>("all");
  const [filter, setFilter] = useState<PaletteFilter | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [actionsKey, setActionsKey] = useState<string | null>(null);

  const actionRows: PaletteRow[] = [
    {
      key: "action:new-chat",
      group: "Actions",
      label: "New chat",
      sub: "Start a fresh conversation with Atlas",
      icon: "pen",
      to: { section: "session" },
      run: () => {
        chat.startNew();
        navigator.go("session");
      },
    },
    {
      key: "action:new-teammate",
      group: "Actions",
      label: "New teammate",
      sub: "Create a persistent teammate",
      also: "team add agent",
      icon: "spark",
      to: { section: "home" },
      run: onNewTeammate,
    },
    {
      key: "action:open-code",
      group: "Actions",
      label: "Switch to Code",
      sub: "Show code threads and repositories in the sidebar",
      also: "code repo workspace coding",
      icon: "eng",
      to: { section: "home" },
      run: onOpenCode,
    },
  ];

  const hits = useHits(typed, scope, filter, actionRows);
  useEffect(() => () => sessions.search(""), [sessions]);

  const asking = typed.trim();
  const compose = mode === "compose";
  const keys = compose ? [] : [...hits.map((row) => row.key), ...(asking ? [ASK] : [])];
  const at = Math.max(0, selected === null ? 0 : keys.indexOf(selected));
  const activeKey = keys[at];
  const actionsRow =
    actionsKey && !compose ? (hits.find((hit) => hit.key === actionsKey) ?? null) : null;
  const altKey = onPcKeyboard() ? "Alt" : "⌥";

  const choose = (key: string | undefined) => {
    setActionsKey(null);
    onClose();
    const row = hits.find((hit) => hit.key === key);
    if (row?.run) row.run();
    else if (row) navigator.go(row.to.section, row.to.opts);
    else if (key === ASK && asking) startSession(chat, navigator, asking);
  };

  const askAboutRow = (row: PaletteRow) => {
    const prompt = `About “${row.label}”: `;
    setActionsKey(null);
    setMode("compose");
    setTyped(prompt);
    sessions.search("");
  };

  const copyRowTitle = (row: PaletteRow) => {
    void globalThis.navigator?.clipboard?.writeText?.(row.label);
    setActionsKey(null);
  };

  const cycleScope = (step: 1 | -1) => {
    const index = PALETTE_SCOPES.findIndex((entry) => entry.id === scope);
    const next = PALETTE_SCOPES[(index + step + PALETTE_SCOPES.length) % PALETTE_SCOPES.length];
    if (!next) return;
    setScope(next.id);
    setSelected(null);
    setActionsKey(null);
  };

  const keyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Tab") {
      event.preventDefault();
      setActionsKey(null);
      setMode((was) => (was === "search" ? "compose" : "search"));
      return;
    }
    if (event.key === "Escape") {
      if (actionsRow) {
        event.preventDefault();
        event.stopPropagation();
        setActionsKey(null);
        return;
      }
      if (compose) {
        event.preventDefault();
        event.stopPropagation();
        setMode("search");
        return;
      }
      return;
    }
    if (event.key === "Backspace" && !typed && filter && !compose) {
      event.preventDefault();
      setFilter(null);
      setSelected(null);
      return;
    }
    if (compose) {
      if (event.key === "Enter" && !event.repeat && asking) {
        event.preventDefault();
        onClose();
        startSession(chat, navigator, asking);
      }
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setActionsKey(null);
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = keys[(at + step + keys.length) % Math.max(1, keys.length)] ?? null;
      setSelected(next);
      document.getElementById(optionId(next))?.scrollIntoView({ block: "nearest" });
    } else if ((event.key === "ArrowRight" || event.key === "ArrowLeft") && !typed) {
      event.preventDefault();
      cycleScope(event.key === "ArrowRight" ? 1 : -1);
    } else if (event.key === "Enter" && event.altKey && !event.repeat) {
      event.preventDefault();
      if (activeKey && activeKey !== ASK) {
        setActionsKey((was) => (was === activeKey ? null : activeKey));
      }
    } else if (event.key === "Enter" && !event.repeat) {
      event.preventDefault();
      if (actionsRow) choose(actionsRow.key);
      else choose(activeKey);
    }
  };

  const activeFilterLabel = PALETTE_FILTERS.find((entry) => entry.id === filter)?.label ?? null;

  return (
    <DialogContent
      aria-label="Search"
      className="inset-0 m-auto flex h-[min(520px,calc(100dvh-48px))] w-[min(648px,calc(100vw-32px))] animate-cap-in flex-col overflow-hidden rounded-[16px] border border-hair-2 bg-paper-2 shadow-pop motion-reduce:animate-none"
    >
      <DialogTitle className="sr-only">Search</DialogTitle>
      <div className="flex flex-none flex-col gap-2.5 border-b border-hair-2 px-4 pt-3 pb-2.5">
        <div className="flex min-h-8 items-center gap-2.5">
          {compose ? (
            <span className="inline-flex flex-none items-center gap-1.5 rounded-full bg-ink px-2.5 py-1 text-faint font-medium text-paper-2">
              <Icon name="spark" size="xs" />
              Ask Atlas
            </span>
          ) : (
            <Icon name="search" size="s" className="flex-none text-ink-3" />
          )}
          {!compose && activeFilterLabel && (
            <span className="inline-flex h-6 flex-none items-center gap-1 rounded-[6px] bg-paper-3 px-2 text-faint font-medium text-ink">
              <span>{activeFilterLabel}</span>
              <button
                type="button"
                data-raw="chip"
                aria-label="Remove filter"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  setFilter(null);
                  setSelected(null);
                }}
                className="grid size-4 place-items-center rounded-full text-ink-3 hover:text-ink"
              >
                <Icon name="x" size="xs" />
              </button>
            </span>
          )}
          <input
            autoFocus
            value={typed}
            onChange={(event) => {
              const next = event.target.value;
              if (!compose && !typed && next === "/") {
                setFiltersOpen((was) => !was);
                return;
              }
              setTyped(next);
              setActionsKey(null);
              if (!compose) sessions.search(next);
            }}
            onKeyDown={keyDown}
            placeholder={compose ? "Ask Atlas anything…" : "Search or ask"}
            aria-label={compose ? "Ask Atlas" : "Search"}
            role="combobox"
            aria-expanded={!compose}
            aria-controls={compose ? undefined : "palette-results"}
            aria-autocomplete="list"
            aria-activedescendant={
              !compose && keys.length ? optionId(activeKey ?? null) : undefined
            }
            className="min-w-0 flex-1 border-0 bg-transparent text-row text-ink outline-none placeholder:text-ink-3"
          />
          {typed && (
            <button
              type="button"
              data-raw="chip"
              aria-label="Clear search"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                setTyped("");
                setSelected(null);
                setActionsKey(null);
                sessions.search("");
              }}
              className="grid size-6 flex-none place-items-center rounded-full bg-paper text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink"
            >
              <Icon name="x" size="xs" />
            </button>
          )}
          <button
            type="button"
            data-raw="chip"
            aria-label="Close search"
            onClick={onClose}
            className="grid size-7 flex-none place-items-center rounded-[6px] text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink"
          >
            <Icon name="x" size="s" />
          </button>
        </div>
        {!compose && (
          <div
            role="tablist"
            aria-label="Search scope"
            className="-mx-0.5 flex items-center gap-1 overflow-x-auto px-0.5 [scrollbar-width:none]"
          >
            {PALETTE_SCOPES.map((entry) => {
              const active = scope === entry.id;
              return (
                <button
                  key={entry.id}
                  type="button"
                  role="tab"
                  data-raw="tab"
                  aria-selected={active}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => {
                    setScope(entry.id);
                    setSelected(null);
                    setActionsKey(null);
                  }}
                  className={cn(
                    "inline-flex flex-none items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-meta font-medium whitespace-nowrap transition-colors",
                    active ? "bg-paper-3 text-ink" : "text-ink-3 hover:bg-paper hover:text-ink",
                  )}
                >
                  {entry.dot && waiting > 0 && (
                    <span aria-hidden="true" className="size-1.5 flex-none rounded-full bg-save" />
                  )}
                  <span>{entry.label}</span>
                  {entry.id === "needs" && waiting > 0 && (
                    <span className="text-faint text-ink-3 figure">{waiting}</span>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {!compose && filtersOpen && (
        <div className="flex flex-none items-center gap-2 border-b border-hair-2 bg-paper px-4 py-2 text-faint text-ink-3">
          <span className="font-medium">Filter</span>
          {PALETTE_FILTERS.map((entry) => {
            const on = filter === entry.id;
            return (
              <button
                key={entry.id}
                type="button"
                data-raw="chip"
                aria-pressed={on}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  setFilter(on ? null : entry.id);
                  setSelected(null);
                }}
                className={cn(
                  "rounded-full px-2.5 py-0.5 text-faint font-medium transition-colors",
                  on
                    ? "bg-ink text-paper-2"
                    : "border border-hair bg-paper-2 text-ink-2 hover:text-ink",
                )}
              >
                {entry.label}
              </button>
            );
          })}
        </div>
      )}

      {compose ? (
        <div className="flex min-h-0 flex-1 flex-col justify-between gap-3 overflow-y-auto p-4">
          <div className="flex flex-col gap-3 rounded-sheet border border-hair-2 bg-paper p-4">
            <div className="flex items-center gap-1.5 text-faint font-medium text-ink-3">
              <Icon name="spark" size="xs" />
              <span>Press ↵ to start a new chat with Atlas</span>
            </div>
            <p className="m-0 text-meta text-ink-2">
              {asking
                ? `Ready to ask: “${asking}”`
                : "Type anything above to ask Atlas directly from anywhere in the app."}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {COMPOSE_PROMPTS.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  data-raw="chip"
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => setTyped(suggestion)}
                  className="rounded-full border border-hair bg-paper-2 px-3 py-1 text-faint text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
          <div className="px-1 text-faint text-ink-3">
            Press Tab anytime to return to search results.
          </div>
        </div>
      ) : (
        <div
          id="palette-results"
          role="listbox"
          aria-label="Results"
          className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto overscroll-contain p-2 [scrollbar-width:thin]"
        >
          {hits.map((row, index) => {
            const prev = hits[index - 1];
            const showGroup = !prev || prev.group !== row.group;
            return (
              <Fragment key={row.key}>
                {showGroup && (
                  <div
                    aria-hidden="true"
                    className="px-2.5 pt-2.5 pb-1 text-faint font-medium text-ink-3 first:pt-1"
                  >
                    {groupHeading(row.group, !!asking)}
                  </div>
                )}
                <PaletteOption
                  id={optionId(row.key)}
                  selected={activeKey === row.key}
                  icon={row.icon}
                  tone={row.group === "Needs you" ? "needs" : undefined}
                  group={row.group}
                  sub={row.sub}
                  meta={row.meta?.label}
                  snippet={row.snippet}
                  onHover={() => {
                    if (!actionsRow && activeKey !== row.key) setSelected(row.key);
                  }}
                  onActions={() => {
                    setSelected(row.key);
                    setActionsKey((was) => (was === row.key ? null : row.key));
                  }}
                  onPick={() => choose(row.key)}
                >
                  {row.label}
                </PaletteOption>
              </Fragment>
            );
          })}
          {asking && (
            <div className="mt-1 border-t border-hair-2 pt-1.5">
              <PaletteOption
                id={optionId(ASK)}
                selected={activeKey === ASK}
                icon="spark"
                end="New chat"
                onHover={() => {
                  if (!actionsRow && activeKey !== ASK) setSelected(ASK);
                }}
                onPick={() => choose(ASK)}
              >
                Ask Atlas: “{asking}”
              </PaletteOption>
            </div>
          )}
          {keys.length === 0 && (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-meta text-ink-3">
              <Icon name="search" />
              <span>
                {scope !== "all" || filter
                  ? "Nothing matches this view yet."
                  : `Type to find anything or ask Atlas, or ${composeKeyWords(composeKeyOf(window.atlas.keys.now()))} and say it`}
              </span>
            </div>
          )}
        </div>
      )}

      {actionsRow && (
        <div
          role="menu"
          aria-label="Row actions"
          className="absolute right-3 bottom-12 z-20 flex w-[224px] flex-col gap-0.5 rounded-sheet border border-hair-2 bg-paper-2 p-1.5 shadow-pop"
        >
          <div className="truncate border-b border-hair-2 px-2 py-1 text-faint font-medium text-ink-3">
            {actionsRow.label}
          </div>
          <button
            type="button"
            role="menuitem"
            data-raw="row"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => choose(actionsRow.key)}
            className="flex items-center justify-between rounded-[6px] px-2 py-1.5 text-left text-meta text-ink hover:bg-paper"
          >
            <span className="flex items-center gap-2">
              <Icon name="right" size="xs" />
              Open
            </span>
            <Keycap aria-hidden="true">↵</Keycap>
          </button>
          <button
            type="button"
            role="menuitem"
            data-raw="row"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => askAboutRow(actionsRow)}
            className="flex items-center justify-between rounded-[6px] px-2 py-1.5 text-left text-meta text-ink hover:bg-paper"
          >
            <span className="flex items-center gap-2">
              <Icon name="spark" size="xs" />
              Ask Atlas about this
            </span>
            <Keycap aria-hidden="true">Tab</Keycap>
          </button>
          <button
            type="button"
            role="menuitem"
            data-raw="row"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => copyRowTitle(actionsRow)}
            className="flex items-center justify-between rounded-[6px] px-2 py-1.5 text-left text-meta text-ink hover:bg-paper"
          >
            <span className="flex items-center gap-2">
              <Icon name="copy" size="xs" />
              Copy title
            </span>
          </button>
        </div>
      )}

      <div className="flex flex-none items-center justify-between gap-2 border-t border-hair-2 bg-paper px-3.5 py-2 text-faint text-ink-3">
        <span className="flex items-center gap-3">
          <button
            type="button"
            data-raw="chip"
            tabIndex={-1}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              if (compose) setMode("search");
              cycleScope(1);
            }}
            className="inline-flex items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink"
          >
            <span>Scope</span>
            <Keycap aria-hidden="true">←</Keycap>
            <Keycap aria-hidden="true">→</Keycap>
          </button>
          <button
            type="button"
            data-raw="chip"
            tabIndex={-1}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              if (compose) setMode("search");
              setFiltersOpen((was) => !was);
            }}
            className="inline-flex items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink"
          >
            <span>Filters</span>
            <Keycap aria-hidden="true">/</Keycap>
          </button>
          <button
            type="button"
            data-raw="chip"
            tabIndex={-1}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              if (!compose && activeKey && activeKey !== ASK) {
                setActionsKey((was) => (was === activeKey ? null : activeKey));
              }
            }}
            className="hidden items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink sm:inline-flex"
          >
            <span>Actions</span>
            <Keycap aria-hidden="true">{altKey}</Keycap>
            <Keycap aria-hidden="true">↵</Keycap>
          </button>
        </span>
        <span className="flex items-center gap-3">
          <button
            type="button"
            data-raw="chip"
            tabIndex={-1}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              setActionsKey(null);
              setMode((was) => (was === "search" ? "compose" : "search"));
            }}
            className="inline-flex items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink"
          >
            <span>{compose ? "Search" : "Ask Atlas"}</span>
            <Keycap aria-hidden="true">Tab</Keycap>
          </button>
          <button
            type="button"
            data-raw="chip"
            tabIndex={-1}
            onClick={onClose}
            className="hidden items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink sm:inline-flex"
          >
            <span>Close</span>
            <Keycap aria-hidden="true">esc</Keycap>
          </button>
        </span>
      </div>
    </DialogContent>
  );
}

function useHits(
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
          icon: "spark",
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
  return [...pickedNonSessions, ...pickedSessions];
}

const optionId = (key: string | null) => `palette-option-${key ?? "none"}`;
