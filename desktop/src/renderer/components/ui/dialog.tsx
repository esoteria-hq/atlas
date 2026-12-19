// shadcn/ui's Dialog and AlertDialog (new-york-v4, on Radix) on old Atlas's layers.
import { AlertDialog as Alert, Dialog as Primitive } from "radix-ui";
import type * as React from "react";
import { cn } from "@renderer/lib/utils";

const SCRIM =
  'fixed inset-0 z-60 bg-[rgba(18,17,23,0.22)] [:root[data-theme="dark"]_&]:bg-[rgba(0,0,0,0.62)] backdrop-blur-[2px] animate-scrim-in motion-reduce:animate-none reduce-transparency:bg-[rgba(18,17,23,0.5)] [:root[data-theme="dark"]_&]:reduce-transparency:bg-[rgba(0,0,0,0.82)] reduce-transparency:backdrop-blur-none';
const SCRIM_BLUR = "backdrop-blur-[8px]";

const Dialog = Primitive.Root;
const DialogTitle = Primitive.Title;

/** A dialog's panel; its place and size are the caller's. */
function DialogContent({
  className,
  scrim = "default",
  ...props
}: React.ComponentProps<typeof Primitive.Content> & { scrim?: "default" | "blur" }) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className={cn(SCRIM, scrim === "blur" && SCRIM_BLUR)} />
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

function AlertDialogCancel(props: React.ComponentProps<typeof Alert.Cancel>) {
  return <Alert.Cancel data-alert-cancel="" {...props} />;
}

/** A question asked once before something that can't be undone. Focus starts on the safe Cancel
 * button unless the caller overrides `onOpenAutoFocus`. */
function AlertDialogContent({
  className,
  onOpenAutoFocus,
  ...props
}: React.ComponentProps<typeof Alert.Content>) {
  return (
    <Alert.Portal>
      <Alert.Overlay className={SCRIM} />
      <Alert.Content
        onOpenAutoFocus={(event) => {
          if (onOpenAutoFocus) {
            onOpenAutoFocus(event);
            return;
          }
          const content = event.currentTarget;
          if (!(content instanceof HTMLElement)) return;
          const cancel = content.querySelector<HTMLElement>("[data-alert-cancel]");
          if (!cancel) return;
          event.preventDefault();
          cancel.focus();
        }}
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
