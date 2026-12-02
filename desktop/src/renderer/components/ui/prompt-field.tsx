// The box the rep writes to Atlas in (old Atlas apps/desktop/src/renderer/paper/prompt.tsx): it
// grows with what's typed up to eight lines, then scrolls. Enter sends the form it sits in,
// Shift+Enter starts a new line, and an Enter that ends an input method's composition never sends.
import type * as React from "react";
import { cn } from "@renderer/lib/utils";

export function PromptField({ className, onKeyDown, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      rows={1}
      // Return sends: a held Return's repeats never send again (fresh-press-guard.ts).
      data-acts-on-return=""
      {...props}
      onKeyDown={(event) => {
        onKeyDown?.(event);
        if (event.defaultPrevented) return;
        if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
        event.preventDefault();
        // S1: a held Return's repeats never send. A Return held down on a chat's row in the rail
        // (or anything that opens a page whose box takes focus) repeats into the box as it
        // arrives; only a fresh press sends.
        if (event.repeat) return;
        event.currentTarget.form?.requestSubmit();
      }}
      className={cn(
        "max-h-[calc(8lh+16px)] min-w-0 resize-none overflow-y-auto border-0 bg-transparent outline-none [field-sizing:content] [overflow-wrap:anywhere] placeholder:text-ink-3",
        className,
      )}
    />
  );
}
