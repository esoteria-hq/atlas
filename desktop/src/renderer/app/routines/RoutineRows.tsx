// The pieces routine lists share (a paper list, a named row, a tag, the on/off switch) and a
// routine's ⋯ and Delete.
import type React from "react";
import { useState } from "react";
import type { Routine, RoutineStopReason, StopReasonInput } from "../../api/routines";
import { type AreaId, areaById } from "../work";
import { DELETE_REASONS } from "./routine-words";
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
import { cn } from "../../lib/utils";
import { FIELD_LOOK } from "../../components/ui/field";

const FRAME =
  "m-0 flex-none list-none overflow-hidden rounded-paper-2 bg-paper-2 p-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)] [&>*+*]:border-t [&>*+*]:border-hair-2";
export const LIST = cn(FRAME, "flex flex-col");
export const ROW = "grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3.5 px-4 py-3.5";

export function Named({
  name,
  quiet = false,
  oneLine = false,
  children,
}: {
  name: string;
  quiet?: boolean;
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

export function AreaTag({ area }: { area?: AreaId | null | undefined }) {
  const named = area ? areaById(area) : null;
  return named ? <Tag>{named.label}</Tag> : null;
}

export function RoutineMenu({
  r,
  onEdit,
  onRun,
  onMute,
  onDelete,
}: {
  r: Routine;
  onEdit: () => void;
  onRun: () => void;
  onMute?: (() => void) | undefined;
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
        {r.on && onMute && (
          <DropdownMenuItem onSelect={onMute}>
            <Icon name="bell" size="s" />
            {r.muted ? "Unmute" : "Mute"}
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

export function ConfirmDelete({
  r,
  onKeep,
  onDelete,
}: {
  r: Routine;
  onKeep: () => void;
  onDelete: (stop?: StopReasonInput) => void;
}) {
  const [reason, setReason] = useState<RoutineStopReason | null>(null);
  const [note, setNote] = useState("");
  const submit = () => {
    const trimmed = note.trim();
    onDelete(reason || trimmed ? { reason, note: trimmed || null } : undefined);
  };
  return (
    <AlertDialog open onOpenChange={(open) => !open && onKeep()}>
      <AlertDialogContent>
        <AlertDialogTitle className="m-0 text-title">Delete this routine?</AlertDialogTitle>
        <AlertDialogDescription className="m-0 text-faint text-ink-3">
          “{r.name}” stops now. What it already made stays where it is.
        </AlertDialogDescription>
        <div className="mt-2 flex flex-col gap-2">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Reason for deleting">
            {DELETE_REASONS.map((option) => {
              const selected = reason === option.value;
              return (
                <button
                  key={option.value}
                  data-raw="chip"
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setReason(selected ? null : option.value)}
                  className={cn(
                    "rounded-[6px] px-2.5 py-1 text-faint font-medium transition-colors",
                    selected ? "bg-ink text-paper" : "bg-paper-3 text-ink-2 hover:text-ink",
                  )}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
          <input
            data-raw="field"
            type="text"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Optional note"
            aria-label="Optional delete note"
            maxLength={500}
            className={`${FIELD_LOOK} w-full px-2.5 py-1.5 text-faint`}
          />
        </div>
        <div className="mt-2 flex justify-end gap-2">
          <AlertDialogCancel asChild>
            <Button variant="quiet">Keep it</Button>
          </AlertDialogCancel>
          <Button variant="sever" onClick={submit}>
            Delete routine
          </Button>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}
