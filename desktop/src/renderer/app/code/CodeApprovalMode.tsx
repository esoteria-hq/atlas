// The Code composer's shield: how freely the coding agent acts before it asks, chosen as a job
// starts (Auto-approve, Ask before edits, Plan only).
import { Popover } from "radix-ui";
import { useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { CodingMode } from "./coding-config";

const MODES: readonly { value: CodingMode; label: string; says: string; dot: string }[] = [
  {
    value: "auto",
    label: "Auto-approve",
    says: "Edits files and runs tests without pausing",
    dot: "bg-done",
  },
  {
    value: "build",
    label: "Ask before edits",
    says: "Prompts inline before edits or shell commands",
    dot: "bg-ink-3",
  },
  {
    value: "plan",
    label: "Plan only",
    says: "Read-only exploration; proposes a plan first",
    dot: "bg-paused",
  },
];

export function CodeApprovalMode({
  mode,
  onChange,
  disabled = false,
}: {
  mode: CodingMode;
  onChange: (next: CodingMode) => void;
  disabled?: boolean | undefined;
}) {
  const [open, setOpen] = useState(false);
  const current = MODES.find((each) => each.value === mode) ?? MODES[1];
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild disabled={disabled}>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Coding approval mode"
          title={current ? `Approval: ${current.label}` : "Coding approval mode"}
          data-mode={mode}
        >
          <span className="relative inline-flex">
            <Icon name="shield" size="s" />
            <span
              aria-hidden="true"
              className={cn(
                "absolute -right-0.5 -bottom-0.5 size-1.5 rounded-full ring-2 ring-paper-2",
                current?.dot,
              )}
            />
          </span>
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="start"
          sideOffset={6}
          className="z-61 flex w-[288px] flex-col gap-0.5 rounded-inset bg-paper p-1.5 shadow-pop"
        >
          <p className="m-0 px-2 pt-1 pb-0.5 text-faint font-medium text-ink-3">Approval</p>
          <div role="radiogroup" aria-label="Coding approval mode" className="flex flex-col">
            {MODES.map((each) => {
              const chosen = each.value === mode;
              return (
                <button
                  key={each.value}
                  type="button"
                  role="radio"
                  aria-checked={chosen}
                  aria-label={each.label}
                  aria-description={each.says}
                  onClick={() => {
                    setOpen(false);
                    if (!chosen) onChange(each.value);
                  }}
                  className="flex items-start gap-2 rounded-[6px] px-2 py-1.5 text-left outline-none hover:bg-paper-3 focus-visible:bg-paper-3"
                >
                  <span
                    aria-hidden="true"
                    className={cn("mt-1.5 size-1.5 flex-none rounded-full", each.dot)}
                  />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="text-meta text-ink">{each.label}</span>
                    <span className="text-faint text-ink-3">{each.says}</span>
                  </span>
                  {chosen && <Icon name="check" size="s" className="mt-0.5 flex-none" />}
                </button>
              );
            })}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
