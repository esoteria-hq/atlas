// The one way a form asks for a day: a field that says it in words, and a month under it. The
// value is "YYYY-MM-DD", as the engine and a form keep it.
import { type KeyboardEvent, useRef, useState } from "react";
import { cn } from "@renderer/lib/utils";
import { showFocus } from "../../lib/keyboard-focus";
import { nextFrame } from "../../lib/timers";
import { dayKeyOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { Icon } from "../icon";
import { Button } from "./button";
import { FIELD_LOOK } from "./field";
import { Popover, PopoverContent, PopoverTrigger } from "./popover";

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

const dateOf = (key: string): Date => {
  const [y = 1970, m = 1, d = 1] = key.split("-").map(Number);
  return new Date(y, m - 1, d);
};

const said = (date: Date, today: Date): string =>
  date.toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...(date.getFullYear() === today.getFullYear() ? {} : { year: "numeric" }),
  });

const plusDays = (date: Date, days: number) =>
  new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);

/** The same day `months` on, or that month's last when it has no such day. */
function plusMonths(date: Date, months: number): Date {
  const last = new Date(date.getFullYear(), date.getMonth() + months + 1, 0).getDate();
  return new Date(date.getFullYear(), date.getMonth() + months, Math.min(date.getDate(), last));
}

function moved(from: Date, key: string): Date | null {
  const weekday = (from.getDay() + 6) % 7;
  if (key === "ArrowLeft") return plusDays(from, -1);
  if (key === "ArrowRight") return plusDays(from, 1);
  if (key === "ArrowUp") return plusDays(from, -7);
  if (key === "ArrowDown") return plusDays(from, 7);
  if (key === "Home") return plusDays(from, -weekday);
  if (key === "End") return plusDays(from, 6 - weekday);
  if (key === "PageUp") return plusMonths(from, -1);
  if (key === "PageDown") return plusMonths(from, 1);
  return null;
}

export function DateField({
  value,
  min,
  disabled = false,
  className,
  onChange,
  ...named
}: {
  value: string;
  /** The first day that may be picked. */
  min?: string | undefined;
  disabled?: boolean;
  /** Where it sits and how wide it is. */
  className?: string;
  onChange: (day: string) => void;
  id?: string;
  "aria-label"?: string;
  "aria-labelledby"?: string;
}) {
  const [open, setOpen] = useState(false);
  const today = new Date(useNow(60_000));
  const label = named["aria-label"];
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          data-raw="field"
          {...named}
          // Its name and the day it holds, since the day is its only words.
          aria-label={label ? `${label}, ${said(dateOf(value), today)}` : undefined}
          disabled={disabled}
          className={cn(
            FIELD_LOOK,
            "flex h-9 items-center justify-between gap-2 px-3 text-left text-body data-[state=open]:shadow-[inset_0_0_0_1.5px_var(--color-ink)]",
            className,
          )}
        >
          <span className="truncate">{said(dateOf(value), today)}</span>
          <Icon name="cal" size="s" className="flex-none text-ink-3" />
        </button>
      </PopoverTrigger>
      <PopoverContent
        aria-label="Pick a day"
        className="p-3"
        // The arrows start from the day it holds.
        onOpenAutoFocus={(event) => {
          const panel = event.currentTarget;
          const chosen =
            panel instanceof HTMLElement && panel.querySelector('[data-day][tabindex="0"]');
          if (!(chosen instanceof HTMLElement)) return;
          event.preventDefault();
          chosen.focus();
        }}
      >
        <Month
          value={value}
          min={min}
          today={dayKeyOf(today)}
          onPick={(day) => {
            onChange(day);
            setOpen(false);
          }}
        />
      </PopoverContent>
    </Popover>
  );
}

function Month({
  value,
  min,
  today,
  onPick,
}: {
  value: string;
  min?: string | undefined;
  today: string;
  onPick: (day: string) => void;
}) {
  // The day the arrows stand on; the month shown is its month.
  const [at, setAt] = useState(() => dateOf(min && min > value ? min : value));
  const days = useRef<HTMLDivElement>(null);
  const first = new Date(at.getFullYear(), at.getMonth(), 1);
  const lead = (first.getDay() + 6) % 7;
  const count = new Date(at.getFullYear(), at.getMonth() + 1, 0).getDate();
  const floor = min ? dateOf(min) : null;
  const turn = (months: number) => {
    const to = plusMonths(at, months);
    setAt(floor && to < floor ? floor : to);
  };
  const onKey = (event: KeyboardEvent) => {
    const to = moved(at, event.key);
    if (!to || event.metaKey || event.ctrlKey || event.altKey) return;
    event.preventDefault();
    const held = floor && to < floor ? floor : to;
    setAt(held);
    nextFrame(() => {
      const day = days.current?.querySelector(`[data-day="${dayKeyOf(held)}"]`);
      if (day instanceof HTMLElement) showFocus(day);
    });
  };
  const beforeFloor = !!floor && first <= floor;
  return (
    <div className="flex w-[238px] flex-col gap-2">
      <div className="flex items-center gap-1">
        <span aria-live="polite" className="flex-1 pl-1.5 text-body font-medium text-ink">
          {first.toLocaleDateString("en-US", { month: "long", year: "numeric" })}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Earlier month"
          disabled={beforeFloor}
          onClick={() => turn(-1)}
        >
          <Icon name="left" size="s" />
        </Button>
        <Button variant="ghost" size="icon-sm" aria-label="Later month" onClick={() => turn(1)}>
          <Icon name="right" size="s" />
        </Button>
      </div>
      <div aria-hidden="true" className="grid grid-cols-7 text-center text-label text-ink-3">
        {WEEK.map((day) => (
          <span key={day}>{day}</span>
        ))}
      </div>
      <div ref={days} role="group" aria-label="Days" onKeyDown={onKey} className="grid grid-cols-7">
        {Array.from({ length: count }, (_, i) => {
          const date = new Date(at.getFullYear(), at.getMonth(), i + 1);
          const key = dayKeyOf(date);
          const chosen = key === value;
          return (
            <button
              key={key}
              type="button"
              data-raw="chip"
              data-day={key}
              disabled={!!floor && date < floor}
              tabIndex={date.getDate() === at.getDate() ? 0 : -1}
              aria-pressed={chosen}
              aria-current={key === today ? "date" : undefined}
              aria-label={date.toLocaleDateString("en-US", {
                weekday: "long",
                month: "long",
                day: "numeric",
              })}
              style={i === 0 ? { gridColumnStart: lead + 1 } : undefined}
              onClick={() => onPick(key)}
              className={cn(
                "mx-auto grid size-[34px] place-items-center rounded-full text-meta outline-none focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:text-ink-4",
                chosen ? "bg-ink font-medium text-paper-2" : "text-ink enabled:hover:bg-paper-3",
                key === today && !chosen && "font-bold underline underline-offset-4",
              )}
            >
              {i + 1}
            </button>
          );
        })}
      </div>
    </div>
  );
}
