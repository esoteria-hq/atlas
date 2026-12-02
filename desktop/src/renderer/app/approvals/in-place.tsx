// A draft edited in place, Grok Bot's way (`.scratch/card-parity/issues/07-draft-card.md`): an
// email's, a Slack message's or a text's fields are inputs while the card waits, with no Edit key
// and no editor of their own; each reports what the card's keys would send now (the fields the
// user changed, whether it can go), and ⌘/Ctrl+Enter sends it. An email's words show as they will
// arrive until clicked into (`InPlacePreview`, Grok Bot's preview and edit). A field the newest
// revision changed keeps its mark (Grok Bot's "Changed in this revision").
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
import { FIELD } from "./card-parts";
import { after } from "../../lib/timers";

/** What an in-place draft would send now. */
export interface InPlaceDraft {
  /** The fields the user changed; empty while it is as Atlas wrote it. */
  edits: CardEdits;
  /** Whether it can go as it stands (a text with no words and no file can't). */
  ready: boolean;
}

/** What every in-place draft is given. */
export interface InPlaceProps {
  /** Said each time what it would send changes. */
  report: (draft: InPlaceDraft) => void;
  /** ⌘/Ctrl+Enter: the card's Send. */
  onSend: () => void;
  /** The labels of the fields the newest revision changed. */
  marked: readonly string[];
}

/** The card's side of an in-place draft: the latest report, kept for its keys and read fresh by a
 * Send; each report says whether the user has changed anything (`onEdited`), so the card is held
 * as theirs while they have, and let go once they take every change back. */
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

/** Says `draft` to the card whenever it changes. */
export function useReport(draft: InPlaceDraft, report: (draft: InPlaceDraft) => void) {
  // Kept as one value while it says the same, so typing that changes nothing says nothing.
  const [said, setSaid] = useState(draft);
  if (JSON.stringify(said) !== JSON.stringify(draft)) setSaid(draft);
  useEffect(() => report(said), [said, report]);
}

/** ⌘/Ctrl+Enter anywhere in the draft sends it. */
export const sendsOnModEnter = (onSend: () => void) => (event: KeyboardEvent<HTMLElement>) => {
  if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
  event.preventDefault();
  onSend();
};

/** `leave(event)` for a blur, once the focus has truly gone: at once when the keyboard took it,
 * but when a press took it (the pointer down on Send, or on a settled line below), only once that
 * press lets go and its click has landed, and only if the focus didn't come back meanwhile.
 * Nothing moves under the pointer mid-click (live 2026-11-02: an email's words shrank to their
 * preview on mousedown, Send moved up, and the click missed it). */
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

/** A labelled one-line field of an in-place draft, marked when the newest revision changed it. */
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

/** Words shown as they will arrive (`children`) until the user clicks into them, or presses Enter
 * on them, which turns them into text to edit (`onEdit`); a click on a link in them opens the
 * link instead. Named as the words are, so it reads as their field either way. */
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
      // Return opens the editor: a held Return's repeats never type into it (fresh-press-guard.ts).
      data-acts-on-return=""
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

/** The words of an in-place draft, marked when the newest revision changed them. */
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
  /** It takes the focus as it appears: the user just clicked into its preview. */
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
