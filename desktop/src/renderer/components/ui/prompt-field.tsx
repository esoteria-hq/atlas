// The box the user writes to Atlas in, growing to eight lines, sending on Enter or ⌘↵.
import type * as React from "react";
import { cn } from "@renderer/lib/utils";
import { actsOnReturn } from "../fresh-press-guard";

export function PromptField({
  className,
  onKeyDown,
  sendWithModEnter = false,
  ...props
}: React.ComponentProps<"textarea"> & { sendWithModEnter?: boolean | undefined }) {
  return (
    <textarea
      rows={1}
      {...actsOnReturn}
      {...props}
      onKeyDown={(event) => {
        onKeyDown?.(event);
        if (event.defaultPrevented) return;
        if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
        const mod = event.metaKey || event.ctrlKey;
        const shouldSubmit = sendWithModEnter ? mod && !event.altKey : !event.shiftKey && !mod;
        if (!shouldSubmit) return;
        event.preventDefault();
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
