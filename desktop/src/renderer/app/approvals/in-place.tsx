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
import { Textarea } from "../../components/ui/textarea";
import { cn } from "../../lib/utils";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { FIELD } from "./card-parts";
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

export const CHANGED = "Changed in this revision";

export function InPlaceField({
  label,
  value,
  changed = false,
  placeholder,
  onChange,
}: {
  label: string;
  value: string;
  changed?: boolean;
  placeholder?: string;
  onChange: (value: string) => void;
}) {
  const note = useId();
  return (
    <label className="grid grid-cols-[4rem_1fr] items-center gap-2">
      <span className="text-meta text-ink-3">{label}</span>
      <input
        aria-label={label}
        aria-describedby={changed ? note : undefined}
        className={cn(FIELD, changed && "bg-paper-3")}
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
      />
      {changed && (
        <span id={note} className="sr-only">
          {CHANGED}
        </span>
      )}
    </label>
  );
}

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
      className={cn("cursor-text rounded-inset", changed && "bg-paper-3")}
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
