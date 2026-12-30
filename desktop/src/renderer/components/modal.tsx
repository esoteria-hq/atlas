// A floating window in front of the page, its answer pinned to its foot: what every form, app's
// settings and confirm opens in. Nothing slides in from an edge; the right side of the screen is
// only for what the user works beside, a chat's side pane
// (docs/adr/2026-12-22-what-opens-floats-in-front.md).
import {
  type ComponentProps,
  type ReactNode,
  type RefObject,
  useId,
  useRef,
  useState,
} from "react";
import { cn } from "../lib/utils";
import { Icon } from "./icon";
import { useToastFloor } from "./toast";
import { Button } from "./ui/button";
import { Textarea } from "./ui/textarea";
import { Dialog, DialogContent, DialogTitle } from "./ui/dialog";
import { FIELD_LABEL, FIELD_LOOK } from "./ui/field";

/** A field with words in it that closing the window would lose; a search has none to lose. */
function holdsWords(at: EventTarget | null): boolean {
  if (at instanceof HTMLTextAreaElement) return at.value !== "";
  if (!(at instanceof HTMLInputElement)) return false;
  return !["search", "checkbox", "radio", "range"].includes(at.type) && at.value !== "";
}

/** Whether the user is in one of a form's fields: Escape there leaves the field first. */
const inAField = (at: Element | null): at is HTMLElement =>
  at instanceof HTMLElement && at.matches("input, textarea, select, [data-raw='field']");

const FIELDS =
  'input:not([type="checkbox"],[type="radio"],[type="range"],[type="file"],[type="hidden"]),textarea';

/** Where the user would start typing. */
function firstEmptyField(within: HTMLElement | null): HTMLElement | null {
  const fields = within?.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(FIELDS) ?? [];
  for (const field of fields) {
    if (!field.value && !field.disabled && !field.readOnly && !field.closest("[hidden], [inert]"))
      return field;
  }
  return null;
}

/** What had the focus before each open window, nearest first. */
const openersOf = new WeakMap<Element, readonly HTMLElement[]>();

function openersNow(): readonly HTMLElement[] {
  const at = document.activeElement;
  if (!(at instanceof HTMLElement)) return [];
  const under = at.closest('[role="dialog"]');
  return [at, ...((under && openersOf.get(under)) || [])];
}

export function Modal({
  title,
  mark,
  sub,
  size = "md",
  dirty = false,
  onClose,
  initialFocusRef,
  foot,
  children,
}: {
  title: string;
  /** What the window is about, before its title: a connector's logo. */
  mark?: ReactNode;
  /** A line under the title: a connector's status and account. */
  sub?: ReactNode;
  size?: "sm" | "md" | "lg";
  /** The user has made choices here that closing would lose, though none is typed words. */
  dirty?: boolean;
  onClose: () => void;
  /** Element to focus when the window opens (used by destructive confirms for Cancel-first
   * focus). */
  initialFocusRef?: RefObject<HTMLElement | null>;
  /** The window's answer: its last row of keys. */
  foot?: ReactNode;
  children: ReactNode;
}) {
  // Radix gives focus back only to a Dialog.Trigger, so the window gives it back to what had it.
  // One window that takes another's place (Find a time, then New meeting) gives it to what had it
  // before both.
  const [openers] = useState(openersNow);
  // What the user put in here is not lost to a stray press: with anything, a press outside does
  // nothing, and Escape in a field leaves the field before it closes the window.
  const typed = useRef(false);
  const focusInitial = (event: Event) => {
    const content = event.target instanceof HTMLElement ? event.target : null;
    // Never the Close key, which the first space typed would press.
    const target = initialFocusRef?.current ?? firstEmptyField(content) ?? content;
    if (!target) return;
    event.preventDefault();
    target.focus();
  };
  const giveFocusBack = (event: Event) => {
    event.preventDefault();
    const lost = !document.activeElement || document.activeElement === document.body;
    if (lost) openers.find((at) => at.isConnected)?.focus();
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        ref={(content) => {
          if (content) openersOf.set(content, openers);
        }}
        onInput={(event) => {
          if (holdsWords(event.target)) typed.current = true;
        }}
        onInteractOutside={(event) => {
          if (typed.current || dirty) event.preventDefault();
        }}
        onEscapeKeyDown={(event) => {
          const at = document.activeElement;
          if (!(typed.current || dirty) || !inAField(at)) return;
          event.preventDefault();
          // Out of the field and still in the window: the next Escape closes it.
          const content = at.closest<HTMLElement>('[role="dialog"]');
          if (content) content.focus();
          else at.blur();
        }}
        onOpenAutoFocus={focusInitial}
        onCloseAutoFocus={giveFocusBack}
        size={size}
        className="overflow-hidden"
      >
        <div
          className={cn(
            "flex flex-none items-center gap-2.5 pr-3 pl-5",
            mark || sub ? "min-h-14 gap-3.5 py-4" : "h-14",
          )}
        >
          {mark}
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <DialogTitle className="m-0 text-title font-medium">{title}</DialogTitle>
            {sub}
          </div>
          <Button variant="ghost" size="icon" aria-label="Close" onClick={onClose}>
            <Icon name="x" />
          </Button>
        </div>
        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto px-5 pt-1 pb-5">
          {children}
        </div>
        {foot && <ModalFoot>{foot}</ModalFoot>}
      </DialogContent>
    </Dialog>
  );
}

function ModalFoot({ children }: { children: ReactNode }) {
  const foot = useRef<HTMLDivElement>(null);
  useToastFloor(foot);
  return (
    <div
      ref={foot}
      className="flex flex-none flex-wrap items-center justify-end gap-2 px-5 pt-2 pb-5"
    >
      {children}
    </div>
  );
}

const BOX = `${FIELD_LOOK} w-full px-3 py-[7px] text-body`;

/** A field a window asks with: its label over its box. */
export function ModalField({
  label,
  wide = false,
  className,
  ...input
}: { label: string; wide?: boolean } & ComponentProps<"input">) {
  const id = useId();
  return (
    <div className={cn("flex flex-none flex-col gap-1.5", wide && "col-span-full", className)}>
      <label htmlFor={id} className={FIELD_LABEL}>
        {label}
      </label>
      <input id={id} className={BOX} {...input} />
    </div>
  );
}

/** A window field's box alone, where the row it sits in names it (`aria-label`); `className` says
 * only where it sits. */
export function ModalInput({ className, ...input }: ComponentProps<"input">) {
  return <input className={cn(BOX, className)} {...input} />;
}

/** Words for the record, under a section's label, with a hint under the box. */
export function ModalText({
  label,
  hint,
  className,
  ...text
}: { label: string; hint?: ReactNode } & ComponentProps<"textarea">) {
  const id = useId();
  const hintId = useId();
  return (
    <div className={cn("flex flex-none flex-col gap-1.5", className)}>
      <label htmlFor={id} className={FIELD_LABEL}>
        {label}
      </label>
      <Textarea
        id={id}
        rows={3}
        aria-describedby={hint ? hintId : undefined}
        size="lines"
        {...text}
      />
      {hint && (
        <span id={hintId} className="text-faint leading-[1.45] text-ink-3">
          {hint}
        </span>
      )}
    </div>
  );
}

export function ModalFields({ children }: { children: ReactNode }) {
  return (
    <div className="grid flex-none grid-cols-2 max-[560px]:grid-cols-1 gap-x-3 gap-y-2">
      {children}
    </div>
  );
}
