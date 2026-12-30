// ⌘K: one centered box over the page to filter, find anything, act on it, or ask Atlas.
import {
  type CSSProperties,
  Fragment,
  type KeyboardEvent,
  useEffect,
  useRef,
  useState,
} from "react";
import { useNeedingCount } from "../../api/needs";
import { Icon } from "../../components/icon";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Keycap } from "../../components/ui/keycap";
import { Lamp } from "../../components/lamp";
import { OrbSeat } from "../../components/orb/OrbSeat";
import { owesFocus } from "../../components/orb/orb-air";
import { Plate } from "../../components/plate";
import { composeKeyOf, composeKeyWords } from "../../lib/compose-key";
import { onPcKeyboard } from "../../lib/platform";
import { useAsSized } from "../../lib/use-as-sized";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import { moves, PaletteOption } from "./PaletteOption";
import {
  PALETTE_FILTERS,
  PALETTE_SCOPES,
  type PaletteFilter,
  type PaletteGroup,
  type PaletteRow,
  type PaletteScope,
} from "./palette-rows";
import { useHits } from "./use-palette-hits";
import { RowLead } from "./PaletteRowLead";

const ASK = "ask";

const aboutWords = (thing: string) => `About “${thing}”: `;

/** What is asked most of a person, a deal, a meeting or a card, after its name. */
const ABOUT_PROMPTS: readonly string[] = [
  "what should I do next?",
  "what's the latest?",
  "draft a message",
];

const COMPOSE_PROMPTS: readonly string[] = [
  "Summarize what needs my attention today",
  "Prep talking points for my next meeting",
  "What did Atlas finish today?",
];

function groupHeading(group: PaletteGroup, typing: boolean): string {
  if (group === "Sessions") return typing ? "Chats" : "Recent chats";
  return group;
}

const WIDE = 600;
const EDGE = 16;

/** One place on every page, in the middle of the sheet and near its top; Atlas flies to it. */
function onTheSheet(): CSSProperties & { "--top": string } {
  const sheet = document.querySelector("[data-sheet]")?.getBoundingClientRect();
  const middle = sheet?.width ? `${sheet.left + sheet.width / 2}px` : "50vw";
  return {
    "--top": "max(16px, calc(46dvh - 270px))",
    top: "var(--top)",
    left: `clamp(${EDGE}px, calc(${middle} - ${WIDE / 2}px), max(${EDGE}px, calc(100vw - ${WIDE + EDGE}px)))`,
  };
}

export function Palette({
  open,
  about,
  onClose,
  onNewTeammate,
  onOpenCode,
}: {
  open: boolean;
  /** What the orb was set down on: the box opens ready to ask about it. */
  about: string | null;
  onClose: () => void;
  onNewTeammate: () => void;
  onOpenCode: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      {open && (
        <PaletteBox
          about={about}
          onClose={onClose}
          onNewTeammate={onNewTeammate}
          onOpenCode={onOpenCode}
        />
      )}
    </Dialog>
  );
}

function PaletteBox({
  about,
  onClose,
  onNewTeammate,
  onOpenCode,
}: {
  about: string | null;
  onClose: () => void;
  onNewTeammate: () => void;
  onOpenCode: () => void;
}) {
  const { chat, sessions } = useChatStores();
  const navigator = useNavigator();
  const waiting = useNeedingCount();
  // What had the focus gets it back, unless the user went somewhere from here.
  const [opener] = useState(() => document.activeElement);
  const went = useRef(false);
  const giveFocusBack = (event: Event) => {
    event.preventDefault();
    if (went.current || owesFocus()) return;
    const back =
      opener instanceof HTMLElement && opener !== document.body && opener.isConnected
        ? opener
        : document.querySelector<HTMLElement>("main");
    back?.focus({ preventScroll: true });
  };
  const place = useAsSized(onTheSheet);
  const [typed, setTyped] = useState(about ? aboutWords(about) : "");
  const [mode, setMode] = useState<"search" | "compose">(about ? "compose" : "search");
  const [thing, setThing] = useState(about);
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
      icon: "team",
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
  const asksAbout = thing && typed.startsWith(aboutWords(thing).trimEnd()) ? thing : null;
  const keys = compose ? [] : [...hits.map((row) => row.key), ...(asking ? [ASK] : [])];
  const at = Math.max(0, selected === null ? 0 : keys.indexOf(selected));
  const activeKey = keys[at];
  const actionsRow =
    actionsKey && !compose ? (hits.find((hit) => hit.key === actionsKey) ?? null) : null;
  const altKey = onPcKeyboard() ? "Alt" : "⌥";

  // Put away, what they narrowed is wide again: nothing filters a list out of sight.
  const showFilters = (open: boolean) => {
    setFiltersOpen(open);
    setSelected(null);
    if (open) return;
    setScope("all");
    setFilter(null);
  };

  const pointAt = (key: string) => {
    if (!actionsRow && activeKey !== key) setSelected(key);
  };

  const choose = (key: string | undefined) => {
    setActionsKey(null);
    went.current = true;
    onClose();
    const row = hits.find((hit) => hit.key === key);
    if (row?.run) row.run();
    else if (row) navigator.go(row.to.section, row.to.opts);
    else if (key === ASK && asking) startSession(chat, navigator, asking);
  };

  const askAboutRow = (row: PaletteRow) => {
    setThing(row.label);
    setActionsKey(null);
    setMode("compose");
    setTyped(aboutWords(row.label));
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
    setFiltersOpen(true);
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
        went.current = true;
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

  const starts = !asking && scope === "all" && !filter ? trailingStarts(hits) : [];

  const activeFilterLabel = PALETTE_FILTERS.find((entry) => entry.id === filter)?.label ?? null;

  return (
    <DialogContent
      aria-label="Search"
      onCloseAutoFocus={giveFocusBack}
      style={place}
      className={cn(
        "flex w-[min(600px,calc(100vw-32px))] flex-col overflow-hidden rounded-[18px] bg-paper-2 shadow-pop",
        compose ? "h-auto" : "h-[min(540px,calc(100dvh-var(--top)-24px))]",
        "origin-[27px_0] animate-cap-in motion-reduce:animate-none",
      )}
    >
      <DialogTitle className="sr-only">Search</DialogTitle>
      <div className="flex flex-none flex-col gap-3 px-5 pt-4 pb-2">
        <div data-orb-box="" className="flex min-h-11 items-center gap-3">
          <OrbSeat kind="find" className="-mr-1 -ml-2" />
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
                showFilters(!filtersOpen);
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
            className="min-w-0 flex-1 border-0 bg-transparent text-[22px] tracking-[-0.02em] text-ink outline-none placeholder:text-ink-3"
          />
          {!compose && (
            <button
              type="button"
              data-raw="chip"
              aria-label="Filters"
              title="Filters (/)"
              aria-expanded={filtersOpen}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => showFilters(!filtersOpen)}
              className={cn(
                "grid size-7 flex-none place-items-center rounded-[6px] text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink",
                filtersOpen && "bg-paper-3 text-ink",
              )}
            >
              <Icon name="list" size="s" />
            </button>
          )}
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
              className="grid size-6 flex-none place-items-center rounded-[6px] bg-paper text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink"
            >
              <Icon name="x" size="xs" />
            </button>
          )}
          <button
            type="button"
            data-raw="chip"
            aria-label="Close search"
            onClick={onClose}
            className="flex-none rounded-[6px] text-ink-3 transition-colors hover:text-ink"
          >
            <Keycap aria-hidden="true">esc</Keycap>
          </button>
        </div>
        {!compose && filtersOpen && (
          <div
            role="tablist"
            aria-label="Search scope"
            className="-mx-1.5 flex items-center justify-between overflow-x-auto px-0.5 py-1 [scrollbar-width:none]"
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
                    "relative inline-flex h-8 flex-none items-center gap-1.5 rounded-inset px-2.5 text-meta font-medium whitespace-nowrap transition-colors",
                    active ? "text-ink" : "text-ink-3 hover:text-ink",
                  )}
                >
                  {active && <Lamp group="palette-scope" className="rounded-inset" />}
                  <span className="relative">{entry.label}</span>
                  {entry.id === "needs" && waiting > 0 && (
                    <span className="relative text-faint text-ink-3">{waiting}</span>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {!compose && filtersOpen && (
        <div className="flex flex-none items-center gap-2 px-5 pb-2 text-faint text-ink-3">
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
                  "rounded-[6px] px-2.5 py-0.5 text-faint font-medium transition-colors",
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
        <div className="flex flex-wrap gap-2 px-5 pt-1 pb-5">
          <span className="sr-only">Press Return to start a new chat with Atlas</span>
          {(asksAbout ? ABOUT_PROMPTS : COMPOSE_PROMPTS).map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              data-raw="chip"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                went.current = true;
                onClose();
                startSession(
                  chat,
                  navigator,
                  asksAbout ? `${aboutWords(asksAbout)}${suggestion}` : suggestion,
                );
              }}
              className="h-9 rounded-inset bg-paper-2 px-3 text-meta font-medium text-ink shadow-(--shadow-line) transition-shadow hover:shadow-(--shadow-edge)"
            >
              {asksAbout ? `${suggestion[0]?.toUpperCase()}${suggestion.slice(1)}` : suggestion}
            </button>
          ))}
        </div>
      ) : (
        <div
          id="palette-results"
          role="listbox"
          aria-label="Results"
          className={cn(
            "flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto overscroll-contain px-3 [scrollbar-width:none]",
            starts.length === 0 && "pb-5",
          )}
        >
          {(starts.length ? hits.slice(0, -starts.length) : hits).map((row, index) => {
            const prev = hits[index - 1];
            const showGroup = !prev || prev.group !== row.group;
            return (
              <Fragment key={row.key}>
                {showGroup && (
                  <div
                    aria-hidden="true"
                    className="px-2.5 pt-3.5 pb-1.5 text-faint font-medium text-ink-3 first:pt-1.5"
                  >
                    {groupHeading(row.group, !!asking)}
                  </div>
                )}
                <PaletteOption
                  id={optionId(row.key)}
                  selected={activeKey === row.key}
                  lead={<RowLead row={row} />}
                  tone={row.group === "Needs you" ? "needs" : undefined}
                  group={row.group}
                  sub={quietSub(row)}
                  meta={row.meta?.label}
                  snippet={row.snippet}
                  onHover={() => pointAt(row.key)}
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
          {starts.length > 0 && (
            <div
              className={cn(
                "pinned-foot sticky bottom-0 z-1 mt-auto grid grid-cols-3 gap-2.5 bg-paper-2 px-1 pt-3",
                filtersOpen ? "pb-1" : "pb-4",
              )}
            >
              {starts.map((row) => (
                <div
                  key={row.key}
                  role="option"
                  id={optionId(row.key)}
                  data-group={row.group}
                  aria-selected={activeKey === row.key}
                  onClick={() => choose(row.key)}
                  onPointerMove={(event) => moves(event) && pointAt(row.key)}
                  className={cn(
                    "leaf group flex cursor-pointer items-center gap-3 rounded-paper-2 p-2.5 text-meta font-medium text-ink",
                    activeKey === row.key && "shadow-(--shadow-raise)",
                  )}
                >
                  <Plate icon={typeof row.icon === "string" ? row.icon : row.icon.icon} size="m" />
                  <span data-label className="min-w-0 truncate">
                    {row.label}
                  </span>
                </div>
              ))}
            </div>
          )}
          {asking && (
            <div className="mt-1 pt-1.5">
              <PaletteOption
                id={optionId(ASK)}
                selected={activeKey === ASK}
                lead={<TeammateAvatar size="lg" bead />}
                end="New chat"
                onHover={() => pointAt(ASK)}
                onPick={() => choose(ASK)}
              >
                Ask Atlas: “{asking}”
              </PaletteOption>
            </div>
          )}
          {keys.length === 0 && (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-meta text-ink-3">
              <Plate icon="search" size="l" className="mb-1" />
              <span>
                {scope !== "all" || filter
                  ? "Nothing matches this view yet."
                  : `Type to find anything or ask Atlas, or ${composeKeyWords(composeKeyOf(window.atlas.keys.now()))} and say it`}
              </span>
            </div>
          )}
        </div>
      )}

      {/* With no tiles at its foot, a row going out fades and is never cut in half. */}
      {!compose && starts.length === 0 && <div aria-hidden="true" className="palette-runs-on" />}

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

      {(filtersOpen || compose) && (
        <div className="flex flex-none items-center justify-between gap-2 px-4 pt-1 pb-3 text-faint text-ink-3">
          {compose ? (
            <span className="inline-flex items-center gap-1.5 px-1">
              <Keycap aria-hidden="true">↵</Keycap>
              New chat
            </span>
          ) : (
            <span className="flex items-center gap-3">
              <button
                type="button"
                data-raw="chip"
                tabIndex={-1}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  cycleScope(1);
                }}
                className="inline-flex items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink"
              >
                <Keycap aria-hidden="true">←</Keycap>
                <Keycap aria-hidden="true">→</Keycap>
                <span>Kinds</span>
              </button>
              <button
                type="button"
                data-raw="chip"
                tabIndex={-1}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => showFilters(false)}
                className="inline-flex items-center gap-1 rounded-[6px] px-1 py-0.5 hover:bg-paper-3 hover:text-ink"
              >
                <Keycap aria-hidden="true">/</Keycap>
                <span>Put away</span>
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
                <Keycap aria-hidden="true">{altKey}</Keycap>
                <Keycap aria-hidden="true">↵</Keycap>
                <span>Actions</span>
              </button>
            </span>
          )}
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
              <Icon name={compose ? "search" : "spark"} size="s" />
              <span>{compose ? "Search" : "Ask Atlas"}</span>
              <Keycap aria-hidden="true">Tab</Keycap>
            </button>
          </span>
        </div>
      )}
    </DialogContent>
  );
}

/** The starts that close an unasked list, drawn as tiles; they stay the list's last options, so the
 * arrows reach them in the order they are seen. */
function trailingStarts(hits: readonly PaletteRow[]): readonly PaletteRow[] {
  const first = hits.findIndex((row) => row.group === "Actions");
  const last = first < 0 ? [] : hits.slice(first);
  return last.every((row) => row.group === "Actions") ? last : [];
}

/** A line under a result only where it tells two apart: a tile already says it waits. */
function quietSub(row: PaletteRow): string | undefined {
  if (row.group === "Needs you" && row.sub === "Needs your yes") return undefined;
  return row.sub;
}

const optionId = (key: string | null) => `palette-option-${key ?? "none"}`;
