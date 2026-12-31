// A draft edited in place: an email's, Slack message's or text's fields are inputs while it waits.
import {
  type FocusEvent,
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import type { CardEdits } from "../../store/chat";
import { Icon } from "../../components/icon";
import { Textarea } from "../../components/ui/textarea";
import { cn } from "../../lib/utils";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { after } from "../../lib/timers";

export interface InPlaceDraft {
  /** The fields the user changed; empty while it is as Atlas wrote it. */
  edits: CardEdits;
  /** Whether it can go as it stands (a text with no words and no file can't). */
  ready: boolean;
}

export interface InPlaceProps {
  /** Said each time what it would send changes. */
  report: (draft: InPlaceDraft) => void;
  /** ⌘/Ctrl+Enter: the card's Send. */
  onSend: () => void;
  /** The labels of the fields the newest revision changed. */
  marked: readonly string[];
}

/** Keeps the latest report for Send; `onEdited` hears whether the user has changed anything. */
export function useInPlace(onEdited: (edited: boolean) => void) {
  const latest = useRef<InPlaceDraft | null>(null);
  const [draft, setDraft] = useState<InPlaceDraft | null>(null);
  const edited = useRef(onEdited);
  useEffect(() => {
    edited.current = onEdited;
  });
  const report = (next: InPlaceDraft) => {
    latest.current = next;
    setDraft(next);
    edited.current(Object.keys(next.edits).length > 0);
  };
  return { draft, report, edits: () => latest.current?.edits ?? {} };
}

export function useReport(draft: InPlaceDraft, report: (draft: InPlaceDraft) => void) {
  const [said, setSaid] = useState(draft);
  if (JSON.stringify(said) !== JSON.stringify(draft)) setSaid(draft);
  useEffect(() => report(said), [said, report]);
}

export const sendsOnModEnter = (onSend: () => void) => (event: KeyboardEvent<HTMLElement>) => {
  if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
  event.preventDefault();
  onSend();
};

/** `leave(event)` for a blur: at once when the keyboard took the focus; after a press only once its
 * click has landed, and only if the focus didn't come back, so nothing moves mid-click. */
export function useLeaveAfterPress(leave: () => void) {
  const pressing = useRef(false);
  const latest = useRef(leave);
  useEffect(() => {
    latest.current = leave;
  });
  useEffect(() => {
    const down = () => {
      pressing.current = true;
    };
    const up = () => {
      pressing.current = false;
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("pointerup", up, true);
    window.addEventListener("pointercancel", up, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("pointerup", up, true);
      window.removeEventListener("pointercancel", up, true);
    };
  }, []);
  return (event: FocusEvent<HTMLElement>) => {
    const left = event.currentTarget;
    if (!pressing.current) return latest.current();
    const released = () => {
      window.removeEventListener("pointerup", released);
      window.removeEventListener("pointercancel", released);
      // The click follows the pointer's release in the same turn: leave after it.
      after(0, () => {
        if (document.activeElement !== left) latest.current();
      });
    };
    window.addEventListener("pointerup", released);
    window.addEventListener("pointercancel", released);
  };
}

/** The words that would go, as they will arrive: larger than the card's own lines, and with nothing
 * round them. */
export const WORDS =
  "m-0 text-body leading-[1.65] whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]";
/** The same words as a message in a chat, for a card that sends a text. */
export const BUBBLE = "w-fit max-w-full rounded-[16px_16px_16px_6px] bg-paper-3 px-3.5 py-2.5";

/** The pen a pointer finds over words that can be changed. */
export function EditCue() {
  return (
    <span
      aria-hidden="true"
      title="Click to edit"
      className="pointer-events-none absolute top-1 right-1 grid size-7 place-items-center rounded-full bg-paper-2 text-ink-2 opacity-0 shadow-(--shadow-card) transition-opacity duration-150 ease-paper [@media(hover:hover)]:group-hover:opacity-100"
    >
      <Icon name="pen" size="xs" />
    </span>
  );
}

export const CHANGED = "Changed in this revision";

/** Words as they will arrive until clicked or Entered (`onEdit`); a click on a link opens it. */
export function InPlacePreview({
  label,
  changed = false,
  onEdit,
  children,
}: {
  label: string;
  changed?: boolean;
  onEdit: () => void;
  children: ReactNode;
}) {
  const note = useId();
  return (
    <div
      role="textbox"
      aria-label={label}
      aria-multiline="true"
      aria-readonly="true"
      aria-describedby={changed ? note : undefined}
      tabIndex={0}
      {...actsOnReturn}
      className={cn(
        "-mx-2.5 cursor-text rounded-[10px] px-2.5 py-1.5 transition-colors [@media(hover:hover)]:hover:bg-paper",
        changed && "bg-paper-3",
      )}
      onClick={(event) => {
        if (event.target instanceof Element && event.target.closest("a")) return;
        onEdit();
      }}
      onKeyDown={(event) => {
        if (event.key === "Enter" && !event.metaKey && !event.ctrlKey) {
          event.preventDefault();
          onEdit();
        }
      }}
    >
      {children}
      {changed && (
        <span id={note} className="sr-only">
          {CHANGED}
        </span>
      )}
    </div>
  );
}

export function InPlaceWords({
  label,
  value,
  rows,
  changed = false,
  focused = false,
  onChange,
  onBlur,
}: {
  label: string;
  value: string;
  rows: number;
  changed?: boolean;
  focused?: boolean;
  onChange: (value: string) => void;
  onBlur?: (event: FocusEvent<HTMLElement>) => void;
}) {
  const note = useId();
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (focused) box.current?.focus();
  }, [focused]);
  return (
    <>
      <Textarea
        ref={box}
        aria-label={label}
        aria-describedby={changed ? note : undefined}
        rows={rows}
        onBlur={onBlur}
        changed={changed}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      {changed && (
        <span id={note} className="sr-only">
          {CHANGED}
        </span>
      )}
    </>
  );
}

/** Shared click-to-edit text body for draft cards (Slack, Messages, Notes): readable preview with
 * subtle hover wash and "Click to edit" cue, switching to a textarea on click or Enter. */
export function ClickToEditWords({
  label,
  value,
  rows,
  placeholder,
  changed = false,
  bubble = false,
  onChange,
}: {
  label: string;
  value: string;
  rows: number;
  placeholder?: string;
  changed?: boolean;
  /** Drawn as the message it will be. */
  bubble?: boolean;
  onChange: (value: string) => void;
}) {
  const [writing, setWriting] = useState(false);
  const leave = useLeaveAfterPress(() => setWriting(false));
  if (writing)
    return (
      <InPlaceWords
        label={label}
        rows={rows}
        value={value}
        changed={changed}
        focused
        onChange={onChange}
        onBlur={leave}
      />
    );
  return (
    <div className="group relative">
      <EditCue />
      <InPlacePreview label={label} changed={changed} onEdit={() => setWriting(true)}>
        <p className={cn(WORDS, bubble && BUBBLE)}>
          {value.trim() ? value : <span className="text-ink-3">{placeholder ?? "Add text"}</span>}
        </p>
      </InPlacePreview>
    </div>
  );
}
