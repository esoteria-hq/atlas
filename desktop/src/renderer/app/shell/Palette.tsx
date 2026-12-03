// ⌘K (old Atlas apps/desktop/src/renderer/paper/shell/Palette.tsx): one box over the page to go to
// any page, find a session by its title or by words said in it, or ask Atlas what was typed, in a
// new session. Up and Down move the highlight, which follows its row as results arrive; Enter in
// the field picks; Escape closes. However it closes, the session search is cleared.
import { useStore } from "@nanostores/react";
import { type KeyboardEvent, useEffect, useState } from "react";
import { Icon } from "../../components/icon";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Keycap } from "../../components/ui/keycap";
import { composeKeyWords, composeKeyOf } from "../../lib/compose-key";
import { useNeedingCount } from "../../api/needs";
import { useNavigator } from "../../store/nav";
import { sessionName, startSession, useChatStores } from "../session";
import { PaletteOption } from "./PaletteOption";
import { MAX_HITS, type PaletteRow, rankRows } from "./palette-rows";
import { useMadeRows, usePaletteRows } from "./palette-sources";

const ASK = "ask";

export function Palette({
  open,
  onClose,
  railWidth,
}: {
  open: boolean;
  onClose: () => void;
  /** The rail beside the page: the box centres over the page, never across the rail. */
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
      className="top-[72px] right-0 mx-auto flex max-h-[calc(100dvh-84px)] animate-cap-in flex-col motion-reduce:animate-none"
    >
      <DialogTitle className="sr-only">Search</DialogTitle>
      <div className="flex h-[58px] flex-none items-center gap-3 rounded-[16px] bg-paper-2 pr-4 pl-4 shadow-pop">
        <Icon name="search" size="l" />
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
          className="min-w-0 flex-1 border-0 bg-transparent text-body outline-none placeholder:text-ink-3"
        />
        <Keycap>esc</Keycap>
      </div>
      <div
        id="palette-results"
        role="listbox"
        aria-label="Results"
        className="mt-2 flex min-h-0 flex-col gap-0.5 overflow-y-auto overscroll-contain rounded-[16px] bg-paper-2 p-1.5 shadow-pop"
      >
        {hits.map((row) => (
          <PaletteOption
            key={row.key}
            id={optionId(row.key)}
            selected={keys[at] === row.key}
            icon={row.icon}
            group={row.group}
            sub={row.sub}
            snippet={row.snippet}
            onPick={() => choose(row.key)}
          >
            {row.label}
          </PaletteOption>
        ))}
        {asking && (
          <PaletteOption
            id={optionId(ASK)}
            selected={keys[at] === ASK}
            icon="spark"
            group="Ask"
            onPick={() => choose(ASK)}
          >
            Ask Atlas: “{asking}”
          </PaletteOption>
        )}
        {keys.length === 0 && (
          <div className="flex flex-col items-center gap-1.5 p-[18px] text-meta text-ink-3">
            <Icon name="search" />
            Type to find anything or ask Atlas, or{" "}
            {composeKeyWords(composeKeyOf(window.atlas.keys.now()))} and say it
          </div>
        )}
      </div>
    </DialogContent>
  );
}

/** The ranked rows for what was typed, then the sessions holding the words as the engine's search
 * found them. */
function useHits(typed: string): PaletteRow[] {
  const rows = usePaletteRows(typed);
  // Make's pieces are searched by name and what was asked already (app/make/palette.ts).
  const made = useMadeRows(typed);
  const found = useStore(useChatStores().sessions.$sessions).found;
  // What waits for the rep's yes leads the empty box (round 8 sweep: four waited and ⌘K never said).
  // It stands in for the page's own row rather than beside it: one row per key, so one id, and the
  // highlight's row is the only one a listbox says is selected.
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
  return [...counted, ...ranked, ...made, ...byWords].slice(0, MAX_HITS);
}

const optionId = (key: string | null) => `palette-option-${key ?? "none"}`;
