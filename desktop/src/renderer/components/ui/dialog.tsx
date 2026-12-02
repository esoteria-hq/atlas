// shadcn/ui's Dialog and AlertDialog (new-york-v4, on Radix) on old Atlas's layers: a faint ink
// scrim that fades in, and a paper panel with a pop shadow. Radix keeps focus inside and closes on
// Escape or a click outside.
import { AlertDialog as Alert, Dialog as Primitive } from "radix-ui";
import type * as React from "react";
import { cn } from "@renderer/lib/utils";

/** Under Reduce Transparency the scrim drops its blur for a solid, deeper dim. */
const SCRIM =
  "fixed inset-0 z-60 bg-[rgba(18,17,23,0.22)] backdrop-blur-[2px] animate-scrim-in motion-reduce:animate-none reduce-transparency:bg-[rgba(18,17,23,0.5)] reduce-transparency:backdrop-blur-none";

const Dialog = Primitive.Root;
const DialogTitle = Primitive.Title;

/** A dialog's panel; its place and size are the caller's. */
function DialogContent({ className, ...props }: React.ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className={SCRIM} />
      <Primitive.Content
        aria-describedby={undefined}
        className={cn("fixed z-70 outline-none", className)}
        {...props}
      />
    </Primitive.Portal>
  );
}

const AlertDialog = Alert.Root;
const AlertDialogTitle = Alert.Title;
const AlertDialogDescription = Alert.Description;
const AlertDialogCancel = Alert.Cancel;

/** A question asked once before something that can't be undone (old Atlas `.sconfirm`). */
function AlertDialogContent({ className, ...props }: React.ComponentProps<typeof Alert.Content>) {
  return (
    <Alert.Portal>
      <Alert.Overlay className={SCRIM} />
      <Alert.Content
        className={cn(
          "fixed inset-x-0 top-[30vh] z-61 mx-auto flex w-[min(380px,calc(100vw-32px))] flex-col gap-2.5 rounded-sheet bg-paper p-5 shadow-pop outline-none",
          className,
        )}
        {...props}
      />
    </Alert.Portal>
  );
}

export {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  Dialog,
  DialogContent,
  DialogTitle,
};
