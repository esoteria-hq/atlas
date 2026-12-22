// shadcn/ui's Dialog and AlertDialog (new-york-v4, on Radix) on old Atlas's layers.
import { AlertDialog as Alert, Dialog as Primitive } from "radix-ui";
import type * as React from "react";
import { cn } from "@renderer/lib/utils";

const SCRIM =
  'fixed inset-0 z-60 bg-[rgba(18,17,23,0.22)] [:root[data-theme="dark"]_&]:bg-[rgba(0,0,0,0.62)] backdrop-blur-[2px] animate-scrim-in motion-reduce:animate-none reduce-transparency:bg-[rgba(18,17,23,0.5)] [:root[data-theme="dark"]_&]:reduce-transparency:bg-[rgba(0,0,0,0.82)] reduce-transparency:backdrop-blur-none';
const SCRIM_BLUR = "backdrop-blur-[8px]";

const Dialog = Primitive.Root;
const DialogTitle = Primitive.Title;

/** The one window that floats in front of a page: under the top of the screen, so it grows down and
 * its head never moves, white, with the app's own corner and shadow. */
const WINDOW =
  "inset-x-0 top-[12vh] mx-auto flex max-h-[min(760px,80vh)] flex-col rounded-paper-2 bg-paper-2 shadow-pop animate-window-in motion-reduce:animate-none max-[560px]:top-4 max-[560px]:max-h-[calc(100dvh-32px)]";
const WINDOW_SIZES = {
  /** A question, or a form of a few fields. */
  sm: "w-[min(440px,calc(100vw-32px))]",
  /** What most of them are: a form, an app's settings, a routine. */
  md: "w-[min(560px,calc(100vw-32px))]",
  /** Something read as much as it is filled in. */
  lg: "w-[min(720px,calc(100vw-32px))]",
} as const;

/** A dialog's panel: a floating window of `size`, or, with none, the caller's own place and size
 * (the palette, a full-screen video). */
function DialogContent({
  className,
  scrim = "default",
  size,
  ...props
}: React.ComponentProps<typeof Primitive.Content> & {
  scrim?: "default" | "blur";
  size?: keyof typeof WINDOW_SIZES;
}) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className={cn(SCRIM, scrim === "blur" && SCRIM_BLUR)} />
      <Primitive.Content
        aria-describedby={undefined}
        className={cn(
          "fixed z-70 outline-none",
          size && WINDOW,
          size && WINDOW_SIZES[size],
          className,
        )}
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
      {/* Over the window or menu it was asked from (z-70, z-75), and under a toast. */}
      <Alert.Overlay className={cn(SCRIM, "z-76")} />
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
          "fixed inset-x-0 top-[30vh] z-77 mx-auto flex w-[min(380px,calc(100vw-32px))] flex-col gap-2.5 rounded-paper-2 bg-paper-2 p-5 shadow-pop outline-none animate-window-in motion-reduce:animate-none",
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
