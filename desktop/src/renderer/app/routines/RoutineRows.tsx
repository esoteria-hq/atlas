// The pieces routine lists share (a paper list, a named row, a tag, the on/off switch) and a
// routine's direct controls: its ⋯ menu and Delete's question. The page draws routines as rows
// (RoutineCards.tsx).
import type React from "react";
import type { Routine } from "../../api/routines";
import { type AreaId, areaById } from "../work";
import { Icon } from "../../components/icon";
import { Button, buttonVariants } from "../../components/ui/button";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Switch } from "../../components/ui/switch";
import { cn } from "../../lib/utils";

/** A paper list: its rows ruled apart, its corners clipping them. */
const FRAME =
  "m-0 flex-none list-none overflow-hidden rounded-paper-2 bg-paper-2 p-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)] [&>*+*]:border-t [&>*+*]:border-hair-2";
export const LIST = cn(FRAME, "flex flex-col");
/** A row: its mark, its words, and what it offers at its end. */
export const ROW = "grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3.5 px-4 py-3.5";

/** A row's name over its words. */
export function Named({
  name,
  quiet = false,
  oneLine = false,
  children,
}: {
  name: string;
  /** Off: the name in a quieter ink. */
  quiet?: boolean;
  /** The words keep to one line, cut with "…". */
  oneLine?: boolean;
  children: React.ReactNode;
}) {
  return (
    <span className="flex min-w-0 flex-col gap-0.5">
      <b className={cn("text-body", quiet && "text-ink-3")}>{name}</b>
      <span className={cn("text-faint text-ink-3", oneLine && "truncate")}>{children}</span>
    </span>
  );
}

/** A small label beside a name: its area, or that it is stuck. */
export function Tag({ warn = false, children }: { warn?: boolean; children: React.ReactNode }) {
  return (
    <span
      className={cn(
        "rounded-[6px] px-[7px] py-[3px] text-label font-medium whitespace-nowrap",
        warn ? "bg-warn-soft text-warn" : "bg-paper-3 text-ink-2",
      )}
    >
      {children}
    </span>
  );
}

/** The work area a routine or suggestion serves, by its rail name; nothing for none. */
export function AreaTag({ area }: { area?: AreaId | null }) {
  const named = area ? areaById(area) : null;
  return named ? <Tag>{named.label}</Tag> : null;
}

/** On or off (brand v5): a plain switch. Every routine only ever drafts, so "Draft" meant on;
 * the words under the page's title say so once for all of them. */
export function ModeSwitch({ r, onSet }: { r: Routine; onSet: (on: boolean) => void }) {
  return <Switch on={r.on} onFlip={() => onSet(!r.on)} label={r.name} />;
}

/** A routine's ⋯: Edit, Run now (only while it is on: off, it reads nothing), then Delete. */
export function RoutineMenu({
  r,
  onEdit,
  onRun,
  onDelete,
}: {
  r: Routine;
  onEdit: () => void;
  onRun: () => void;
  onDelete: () => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={`More for ${r.name}`}
        title="More"
        className={buttonVariants({ variant: "ghost", size: "icon" })}
      >
        <Icon name="more" />
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label={`${r.name}: more`} align="end" className="w-44">
        <DropdownMenuItem onSelect={onEdit}>
          <Icon name="pen" size="s" />
          Edit
        </DropdownMenuItem>
        {r.on && (
          <DropdownMenuItem onSelect={onRun}>
            <Icon name="play" size="s" />
            Run now
          </DropdownMenuItem>
        )}
        <DropdownMenuItem variant="deny" onSelect={onDelete}>
          <Icon name="trash" size="s" />
          Delete
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Deleting is asked once, in the words of what goes; the safe answer takes focus. */
export function ConfirmDelete({
  r,
  onKeep,
  onDelete,
}: {
  r: Routine;
  onKeep: () => void;
  onDelete: () => void;
}) {
  return (
    <AlertDialog open onOpenChange={(open) => !open && onKeep()}>
      <AlertDialogContent>
        <AlertDialogTitle className="m-0 text-title">Delete this routine?</AlertDialogTitle>
        <AlertDialogDescription className="m-0 text-faint text-ink-3">
          “{r.name}” stops now. What it already made stays where it is.
        </AlertDialogDescription>
        <div className="mt-1.5 flex justify-end gap-2">
          <AlertDialogCancel asChild>
            <Button variant="quiet">Keep it</Button>
          </AlertDialogCancel>
          <Button variant="deny" onClick={onDelete}>
            Delete routine
          </Button>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
