// The pieces every part of Memory draws with (old Atlas apps/desktop/src/renderer/views/atlas/
// MemoryScreen.tsx and MemoryOverview.tsx, and their paper CSS `.kl`, `.kh`, `.kdeg`, `.kempty`,
// `.lnk`, `.steer`): a memory file's rows and where their moves sit, the card a section sits in, a
// section's heading, a key that reads as a link, the find box, a line forgotten on this visit with
// its Undo, where a line came from, a section Atlas couldn't read, and the words typed in a box,
// kept while the rep goes elsewhere.
import { type ReactNode, useState } from "react";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { useChatStores } from "../session";

/** Why a Memory change waits, while Atlas hasn't answered. */
export const OFF = "Atlas hasn't answered yet. Changes to Memory wait until it's back.";

/** A memory file's rows (old Atlas `.kl`): the words, the cite under them, the moves at the end. */
export const LINES = "m-0 flex list-none flex-col p-0";
export const LINE =
  "-mx-2 grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-1 gap-y-[3px] rounded-[6px] border-b border-hair-2 px-2 py-2.5 text-body last:border-b-0";
/** Where a row's moves sit: beside its words and cite, edit first and the destructive move last. */
export const SECOND = "col-start-2 row-span-2 row-start-1";
export const THIRD = "col-start-3 row-span-2 row-start-1";
/** The paper card a section sits in. */
export const CARD =
  "flex min-w-0 flex-col gap-4 rounded-paper-2 bg-paper-2 px-6 py-[22px] shadow-[inset_0_0_0_1px_var(--color-hair-2)]";
/** What an empty section says. */
export const EMPTY = "m-0 max-w-[62ch] text-body text-ink-3";

/** A section's title, and what it says about itself under it. */
export function SectionHead({ title, children }: { title: string; children?: ReactNode }) {
  const offline = useOffline();
  return (
    <div className="flex flex-col gap-1.5">
      <h2 className="m-0 text-title font-medium">{title}</h2>
      {children && <span className="text-faint text-ink-3">{children}</span>}
      {offline && <span className="text-faint text-ink-3">{OFF}</span>}
    </div>
  );
}

/** A key that reads as a link. */
export function TextKey({
  onClick,
  disabled,
  label,
  children,
}: {
  onClick: () => void;
  disabled?: boolean;
  /** What it does, when its words alone don't say ("Open Priya's email"). */
  label?: string;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      aria-label={label}
      onClick={onClick}
      className="text-ink underline decoration-hair underline-offset-[3px] disabled:text-ink-3"
    >
      {children}
    </button>
  );
}

/** A box that finds as the rep types. */
export function FindBox({
  label,
  value,
  disabled,
  onValue,
}: {
  /** What it finds, which is also what it says while empty: "Find a memory". */
  label: string;
  value: string;
  disabled?: boolean;
  onValue: (value: string) => void;
}) {
  return (
    <form
      autoComplete="off"
      onSubmit={(event) => event.preventDefault()}
      className="flex items-center gap-2 rounded-paper bg-paper-2 px-3.5 py-2 shadow-[inset_0_0_0_1px_var(--color-hair)] field-raise"
    >
      <input
        disabled={disabled}
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(event) => onValue(event.target.value)}
        className="min-w-0 flex-1 bg-transparent text-body outline-none placeholder:text-ink-3"
      />
      <Icon name="search" size="s" className="text-ink-3" />
    </form>
  );
}

/** A line removed on this visit, in its place: "Removed:" and its words struck, and Undo. */
export function StruckLine({
  text,
  busy,
  onUndo,
}: {
  text: string;
  busy: boolean;
  onUndo: () => void;
}) {
  const offline = useOffline();
  return (
    <li className={cn(LINE, "grid-cols-[minmax(0,1fr)_auto] text-ink-3")}>
      <span>
        Removed: <s>{text}</s>
      </span>
      <Button
        variant="ghost"
        size="sm"
        aria-label={`Undo: Removed ${text}`}
        title={offline ? OFF : undefined}
        disabled={offline || busy}
        onClick={onUndo}
        className="col-start-2"
      >
        <Icon name="undo" size="xs" />
        Undo
      </Button>
    </li>
  );
}

/** Where a line came from, quiet under it. */
export function Cite({ children }: { children: ReactNode }) {
  return (
    <cite className="col-start-1 flex items-center gap-1.5 text-faint text-ink-3 not-italic">
      <Icon name="eye" size="xs" />
      {children}
    </cite>
  );
}

/** A section's read: grey lines while it is read, and the reason with Try again when it can't be. */
export function Unread({
  pending,
  failed,
  what,
  onRetry,
  children,
}: {
  pending: boolean;
  failed: boolean;
  /** What couldn't be read, in the user's words ("your facts"). */
  what: string;
  onRetry: () => void;
  children: ReactNode;
}) {
  if (pending) return <Skeleton />;
  if (failed) {
    return (
      <div className="flex flex-wrap items-center gap-2.5 rounded-paper-2 px-3.5 py-3 text-body text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
        <span className="min-w-0 flex-1">
          Atlas can't read {what} right now. It comes back when Atlas does.
        </span>
        <Button size="sm" onClick={onRetry}>
          Try again
        </Button>
      </div>
    );
  }
  return <>{children}</>;
}

/** The words typed in one of Memory's boxes, kept while the rep goes elsewhere: nothing typed is
 * lost. */
export function useKeptWords(box: string): [string, (text: string) => void] {
  const { unsent } = useChatStores();
  const key = `memory:${box}`;
  const [text, setText] = useState(() => unsent.get(key));
  return [
    text,
    (next) => {
      unsent.set(key, next);
      setText(next);
    },
  ];
}

/** Words ending in "?" are a question for Atlas, never a line it keeps. */
export const isQuestion = (words: string) => words.trim().endsWith("?");
