// One part of a Settings section: its name, its keys and its rows. A part whose name its section's
// own row already says is drawn without one, its keys on the page's title line.
import { type ReactNode, useId } from "react";
import { cn } from "../../lib/utils";
import { type SettingsTab, TABS, TITLED_BY_SECTION } from "./settings-parts";

export function SettingsFrame({
  tab,
  action,
  row,
  children,
}: {
  tab: SettingsTab;
  /** The part is one row, which says its own name: it leads its section, or joins the rows above
   * it (no plan to manage). */
  row?: "leads" | "joins" | undefined;
  action?: ReactNode;
  children: ReactNode;
}) {
  const label = TABS.find(([key]) => key === tab)?.[1] ?? "";
  const heading = useId();
  const titled = !!row || TITLED_BY_SECTION.has(tab);
  return (
    <section
      id={`settings-${tab}`}
      data-row={row}
      {...(titled ? { "aria-label": label } : { "aria-labelledby": heading })}
      className={cn(
        "relative flex min-w-0 scroll-mt-4 flex-col gap-7",
        row === "joins" && "-mt-11",
      )}
    >
      {titled ? (
        action && <div className="-mb-1 flex min-h-9 flex-wrap items-center gap-2">{action}</div>
      ) : (
        <div className="-mb-2 flex min-h-9 flex-wrap items-center gap-x-4 gap-y-2">
          <h3 id={heading} className="m-0 px-1 text-title font-medium text-ink">
            {label}
          </h3>
          {action && <div className="ml-auto flex items-center gap-2">{action}</div>}
        </div>
      )}
      {children}
    </section>
  );
}
