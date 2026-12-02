// A drawer (old Atlas apps/desktop/src/renderer/paper/layer.tsx `Drawer`): a paper panel from the
// right edge over a faint scrim, its title and Close at the top, its answer (the last row of keys)
// pinned to its foot while the body scrolls. Radix keeps focus inside, and Escape or a click on
// the scrim closes it, focus going back to the key that opened it. Also the labelled fields drawers
// ask with.
import { type ComponentProps, type ReactNode, useId, useRef, useState } from "react";
import { cn } from "../lib/utils";
import { Icon } from "./icon";
import { useToastFloor } from "./toast";
import { Button } from "./ui/button";
import { Textarea } from "./ui/textarea";
import { Dialog, DialogContent, DialogTitle } from "./ui/dialog";

export function Drawer({
  title,
  mark,
  sub,
  onClose,
  foot,
  children,
}: {
  title: string;
  /** What the drawer is about, before its title: a connector's logo. */
  mark?: ReactNode;
  /** A line under the title: a connector's status and account. */
  sub?: ReactNode;
  onClose: () => void;
  /** The drawer's answer: its last row of keys. */
  foot?: ReactNode;
  children: ReactNode;
}) {
  // Radix gives focus back only to a Dialog.Trigger; a drawer opened by any key gives it back to
  // what had it, unless closing moved it somewhere on purpose.
  const [opener] = useState(() => document.activeElement);
  const giveFocusBack = (event: Event) => {
    event.preventDefault();
    const lost = !document.activeElement || document.activeElement === document.body;
    if (lost && opener instanceof HTMLElement && opener.isConnected) opener.focus();
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        onCloseAutoFocus={giveFocusBack}
        className="inset-y-0 right-0 flex w-[min(440px,100vw)] animate-drawer-in flex-col bg-paper-2 shadow-pop motion-reduce:animate-none"
      >
        <div
          className={cn(
            "flex flex-none items-center gap-2.5 border-b border-hair-2 pr-3 pl-5",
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
        <div className="flex flex-1 flex-col gap-4 overflow-auto px-5 pt-[18px] [scroll-padding-bottom:120px]">
          {children}
          {foot && <DrawerFoot>{foot}</DrawerFoot>}
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** The drawer's last row of keys, pinned to its foot, where a toast rises above it. */
function DrawerFoot({ children }: { children: ReactNode }) {
  const foot = useRef<HTMLDivElement>(null);
  useToastFloor(foot);
  return (
    <div
      ref={foot}
      className="sticky bottom-0 mt-auto -mx-5 flex flex-wrap items-center gap-2 bg-paper-2 px-5 pt-2.5 pb-[18px]"
    >
      {children}
    </div>
  );
}

const BOX =
  "w-full rounded-inset border-0 bg-paper-2 px-3 py-2 text-[0.875rem] leading-normal text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]";

/** A field a drawer asks with: its label over its box. Among other fields its label is quiet;
 * standing alone (`alone`) it is a section's label. */
export function DrawerField({
  label,
  wide = false,
  alone = false,
  className,
  ...input
}: { label: string; wide?: boolean; alone?: boolean } & ComponentProps<"input">) {
  const id = useId();
  return (
    <div
      className={cn(
        "flex flex-none flex-col",
        alone ? "gap-1.5" : "gap-0.5 text-faint",
        wide && "col-span-full",
        className,
      )}
    >
      <label htmlFor={id} className={alone ? "label" : "text-ink-3"}>
        {label}
      </label>
      <input id={id} className={BOX} {...input} />
    </div>
  );
}

/** A drawer field's box alone, where the row it sits in names it (`aria-label`); `className` says
 * only where it sits. */
export function DrawerInput({ className, ...input }: ComponentProps<"input">) {
  return <input className={cn(BOX, className)} {...input} />;
}

/** Words for the record, under a section's label, with a hint under the box. */
export function DrawerText({
  label,
  hint,
  className,
  ...text
}: { label: string; hint?: ReactNode } & ComponentProps<"textarea">) {
  const id = useId();
  const hintId = useId();
  return (
    <div className={cn("flex flex-none flex-col gap-1.5", className)}>
      <label htmlFor={id} className="label">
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

/** Fields two to a row where they fit. */
export function DrawerFields({ children }: { children: ReactNode }) {
  return (
    <div className="grid flex-none grid-cols-[repeat(auto-fit,minmax(10rem,1fr))] gap-x-3 gap-y-2">
      {children}
    </div>
  );
}
