// One rail row and its count (the page rows, Search, the Work row and its areas), the row sizes
// they share, and which place the rail lights. Rail.tsx draws the rows, RailWork.tsx the Work row
// and its areas, and RailMenus.tsx the account menu with them.
import type { ComponentProps, ReactNode } from "react";
import { useId } from "react";
import { Lamp } from "../../components/lamp";
import { cn } from "../../lib/utils";
import { RAIL_PARENT, type Section } from "./nav";
import { needYou } from "../connectors/connector-words";

// Important: a 560 px window matches the 760 px rule too, which would otherwise win.
export const SHORT_FOLDED_ROW = "[@media(max-height:674px)]:h-7!";
export const RAIL_ROW = "h-[31px] [@media(max-height:760px)]:h-[29px]";

/** Which row is lit. What the Library opened, or started there, is still the Library's. */
export function railPlace(nav: {
  section: Section;
  tab?: string | null;
  view?: Readonly<Record<string, string>> | null;
}): {
  lit: Section | null;
  onAccount: boolean;
} {
  const onAccount = nav.section === "settings" && nav.tab === "account";
  if (nav.section === "make" && nav.view?.under === "library") return { lit: "library", onAccount };
  return { lit: onAccount ? null : (RAIL_PARENT[nav.section] ?? nav.section), onAccount };
}

export interface Badge {
  tone: "ink" | "grey";
  said?: string;
  shown?: number;
}

export function RailCount({ tone, children }: { tone: Badge["tone"]; children: number }) {
  return (
    <span
      data-rail-badge={tone}
      className={cn(
        "grid h-[18px] min-w-[18px] place-items-center rounded-full px-1.5 text-[11px] leading-none font-medium",
        tone === "grey" ? "bg-paper-3 text-ink" : "bg-ink text-paper-2",
      )}
    >
      {children}
    </span>
  );
}

/** A rail row. A row's own props (its key handling, its ref) pass through to the button. */
export function RailButton({
  label,
  here,
  folded,
  onAhead,
  needs,
  badge,
  stopped = false,
  end,
  children,
  ...trigger
}: {
  label: string;
  here: boolean;
  folded: boolean;
  onAhead?: () => void;
  needs?: number | undefined;
  badge?: Badge | undefined;
  stopped?: boolean;
  end?: ReactNode;
  children: ReactNode;
} & Omit<ComponentProps<"button">, "children">) {
  const drawn = badge?.shown ?? needs;
  const stoppedId = useId();
  return (
    <>
      <button
        data-raw="tab"
        type="button"
        {...trigger}
        // Needs you's own count says what it is; a work area's says what needs you there.
        aria-label={
          needs
            ? `${label}, ${label === "Needs you" ? (badge?.said ?? needs) : needYou(needs)}`
            : label
        }
        aria-current={here ? "page" : undefined}
        aria-describedby={stopped ? stoppedId : undefined}
        title={folded ? label : undefined}
        onPointerEnter={onAhead}
        onFocus={(event) => {
          trigger.onFocus?.(event);
          onAhead?.();
        }}
        className={cn(
          "relative flex w-full items-center gap-2.5 rounded-[10px] px-2.5 text-left text-body whitespace-nowrap text-ink-2 transition-colors duration-150",
          RAIL_ROW,
          "hover:bg-paper-3 hover:text-ink data-[state=open]:bg-paper-3 data-[state=open]:text-ink",
          here && "rail-here font-medium text-ink hover:bg-transparent",
          folded && cn("justify-center px-0", SHORT_FOLDED_ROW),
          "[:root[data-keyboard]_&:focus-visible]:z-1",
        )}
      >
        {here && <Lamp group="rail" className="rounded-[10px]" />}
        <span className="relative inline-flex">
          {children}
          {folded && drawn ? (
            <span
              data-rail-badge-folded=""
              className={cn(
                "absolute -top-[7px] left-[calc(100%-2px)] grid h-[16px] min-w-[16px] place-items-center rounded-full px-1 text-[11px] leading-none font-medium ring-2 ring-paper",
                "z-2",
                badge?.tone === "grey" ? "bg-paper-3 text-ink" : "bg-ink text-paper-2",
              )}
            >
              {drawn}
            </span>
          ) : null}
        </span>
        {!folded && <span className="relative min-w-0 flex-1 truncate">{label}</span>}
        {!folded && end}
        {!folded && drawn ? <RailCount tone={badge?.tone ?? "ink"}>{drawn}</RailCount> : null}
      </button>
      {stopped && (
        <span id={stoppedId} hidden>
          Atlas is stopped on something here
        </span>
      )}
    </>
  );
}
