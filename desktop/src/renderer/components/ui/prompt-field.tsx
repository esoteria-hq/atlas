// The box the user writes to Atlas in, growing to eight lines, sending on Enter (ported from old
// Atlas
// apps/desktop/src/renderer/paper/prompt.tsx).
import type * as React from "react";
import { cn } from "@renderer/lib/utils";
import { actsOnReturn } from "../fresh-press-guard";

export function PromptField({ className, onKeyDown, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      rows={1}
      {...actsOnReturn}
      {...props}
      onKeyDown={(event) => {
        onKeyDown?.(event);
        if (event.defaultPrevented) return;
        if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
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
