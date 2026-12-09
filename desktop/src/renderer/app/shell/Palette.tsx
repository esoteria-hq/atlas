// ⌘K: one box over the page to go to any page, find a session, or ask Atlas in a new one.
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/Palette.tsx.
import { useStore } from "@nanostores/react";
import { Fragment, type KeyboardEvent, useEffect, useState } from "react";
import { Icon } from "../../components/icon";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Keycap } from "../../components/ui/keycap";
import { composeKeyWords, composeKeyOf } from "../../lib/compose-key";
import { useNeedingCount } from "../../api/needs";
import { useNavigator } from "../../store/nav";
import { sessionName, startSession, useChatStores } from "../session";
import { PaletteOption } from "./PaletteOption";
import { MAX_HITS, type PaletteGroup, type PaletteRow, rankRows } from "./palette-rows";
import { useMadeRows, usePaletteRows } from "./palette-sources";

const ASK = "ask";

function groupHeading(group: PaletteGroup, typing: boolean): string {
  if (group === "Sessions") return typing ? "Chats" : "Recent chats";
  return group;
}

export function Palette({
  open,
  onClose,
  railWidth,
}: {
  open: boolean;
  onClose: () => void;
  railWidth: number;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      {open && <PaletteBox onClose={onClose} railWidth={railWidth} />}
    </Dialog>
  );
}

function PaletteBox({ onClose, railWidth }: { onClose: () => void; railWidth: number }) {
  const { chat, sessions } = useChatStores();
  const navigator = useNavigator();
  const [typed, setTyped] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const hits = useHits(typed);
  useEffect(() => () => sessions.search(""), [sessions]);

  const asking = typed.trim();
  const keys = [...hits.map((row) => row.key), ...(asking ? [ASK] : [])];
  const at = Math.max(0, selected === null ? 0 : keys.indexOf(selected));
  const choose = (key: string | undefined) => {
    onClose();
    const row = hits.find((hit) => hit.key === key);
    if (row?.run) row.run();
    else if (row) navigator.go(row.to.section, row.to.opts);
    else if (key === ASK && asking) startSession(chat, navigator, asking);
  };
  const keyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = keys[(at + step + keys.length) % Math.max(1, keys.length)] ?? null;
      setSelected(next);
      document.getElementById(optionId(next))?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && !event.repeat) {
      event.preventDefault();
      choose(keys[at]);
    }
  };

  return (
    <DialogContent
      aria-label="Search"
      style={{ left: railWidth, width: `min(560px, calc(100vw - ${railWidth}px - 32px))` }}
      className="top-[72px] right-0 mx-auto flex max-h-[calc(100dvh-84px)] animate-cap-in flex-col overflow-hidden rounded-[16px] border border-hair-2 bg-paper-2 shadow-pop motion-reduce:animate-none"
    >
      <DialogTitle className="sr-only">Search</DialogTitle>
      <div className="flex h-[52px] flex-none items-center gap-3 border-b border-hair-2 px-4">
        <Icon name="search" size="s" className="flex-none text-ink-3" />
        <input
          autoFocus
          value={typed}
          onChange={(event) => {
            setTyped(event.target.value);
            sessions.search(event.target.value);
          }}
          onKeyDown={keyDown}
          placeholder="Search or ask"
          aria-label="Search"
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-results"
          aria-autocomplete="list"
          aria-activedescendant={keys.length ? optionId(keys[at] ?? null) : undefined}
          className="min-w-0 flex-1 border-0 bg-transparent text-body text-ink outline-none placeholder:text-ink-3"
        />
        {typed && (
          <button
            type="button"
            data-raw="chip"
            aria-label="Clear search"
            onClick={() => {
              setTyped("");
              setSelected(null);
              sessions.search("");
            }}
            className="grid size-5 flex-none place-items-center rounded-full bg-paper text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink"
          >
            <Icon name="x" size="xs" />
          </button>
        )}
      </div>
      <div
        id="palette-results"
        role="listbox"
        aria-label="Results"
        className="flex min-h-0 flex-col gap-0.5 overflow-y-auto overscroll-contain p-2"
      >
        {hits.map((row, index) => {
          const prev = hits[index - 1];
          const showGroup = !prev || prev.group !== row.group;
          return (
            <Fragment key={row.key}>
              {showGroup && (
                <div
                  aria-hidden="true"
                  className="px-3 pt-2 pb-1 text-[11px] font-medium tracking-[0.04em] text-ink-3 uppercase first:pt-1"
                >
                  {groupHeading(row.group, !!asking)}
                </div>
              )}
              <PaletteOption
                id={optionId(row.key)}
                selected={keys[at] === row.key}
                group={row.group}
                sub={row.sub}
                snippet={row.snippet}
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
              selected={keys[at] === ASK}
              end="New chat"
              onPick={() => choose(ASK)}
            >
              Ask Atlas: “{asking}”
            </PaletteOption>
          </div>
        )}
        {keys.length === 0 && (
          <div className="flex flex-col items-center gap-1.5 p-[18px] text-meta text-ink-3">
            <Icon name="search" />
            Type to find anything or ask Atlas, or{" "}
            {composeKeyWords(composeKeyOf(window.atlas.keys.now()))} and say it
          </div>
        )}
      </div>
      <div
        aria-hidden="true"
        className="flex flex-none items-center justify-between border-t border-hair-2 bg-paper px-4 py-2 text-faint text-ink-3"
      >
        <span className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1">
            <Keycap>↑</Keycap>
            <Keycap>↓</Keycap>
            <span>Navigate</span>
          </span>
          <span className="inline-flex items-center gap-1">
            <Keycap>↵</Keycap>
            <span>Open</span>
          </span>
        </span>
        <span className="inline-flex items-center gap-1">
          <Keycap>esc</Keycap>
          <span>Close</span>
        </span>
      </div>
    </DialogContent>
  );
}

function useHits(typed: string): PaletteRow[] {
  const rows = usePaletteRows(typed);
  const made = useMadeRows(typed);
  const found = useStore(useChatStores().sessions.$sessions).found;
  const waiting = useNeedingCount();
  const counted: PaletteRow[] =
    !typed.trim() && waiting > 0
      ? [
          {
            key: "page:approvals",
            group: "Go to",
            label: `Needs you · ${waiting}`,
            icon: "yes",
            to: { section: "approvals" },
          },
        ]
      : [];
  const ranked = rankRows(rows, typed).filter(
    (row) => !counted.some((lead) => lead.key === row.key),
  );
  const byWords = (typed.trim() ? (found ?? []) : [])
    .filter((hit) => !ranked.some((row) => row.key === `session:${hit.id}`))
    .map((hit): PaletteRow => ({
      key: `session:${hit.id}`,
      group: "Sessions",
      label: sessionName(hit),
      icon: "chat",
      to: { section: "session", opts: { id: hit.id } },
      snippet: hit.snippet,
    }));
  if (!typed.trim()) {
    return [...counted, ...ranked, ...made].slice(0, MAX_HITS);
  }
  // Reserve up to 3 slots for matching chats so pages, starters, and contacts never crowd out
  // full-text chat search results.
  const rankedSessions = ranked.filter((row) => row.group === "Sessions");
  const allSessions = [...rankedSessions, ...byWords];
  const nonSessions = [...counted, ...ranked.filter((row) => row.group !== "Sessions"), ...made];
  const reserved = Math.min(3, allSessions.length);
  const pickedNonSessions = nonSessions.slice(0, Math.max(0, MAX_HITS - reserved));
  const pickedSessions = allSessions.slice(0, Math.max(0, MAX_HITS - pickedNonSessions.length));
  return [...pickedNonSessions, ...pickedSessions];
}

const optionId = (key: string | null) => `palette-option-${key ?? "none"}`;
