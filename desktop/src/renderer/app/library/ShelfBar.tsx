// The bar over what Atlas made: its kinds, covers or a list, and Find, all of one height on one
// line. The Library's, and the Documents page's, whose covers are the Library's.
import type { ReactNode } from "react";
import { Icon } from "../../components/icon";
import { Tabs, type TabSpec } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { Segmented } from "../../components/ui/segmented";
import { cn } from "../../lib/utils";

export type ShelfView = "grid" | "list";

/** As tall as a tab, so the switch is as tall as the row of tabs beside it. */
const VIEW_ICON = "grid h-[22px] place-items-center";

export function ShelfBar<K extends string>({
  tabs,
  tab,
  onTab,
  tabsLabel,
  view,
  onView,
  find,
  onFind,
  findLabel,
  findType = "text",
  clearLabel,
  className,
  children,
}: {
  tabs: readonly TabSpec<K>[];
  tab: K;
  onTab: (tab: K) => void;
  tabsLabel: string;
  view: ShelfView;
  onView: (view: ShelfView) => void;
  find: string;
  onFind: (words: string) => void;
  findLabel: string;
  findType?: "text" | "search";
  clearLabel: string;
  className?: string | undefined;
  /** Keys of the page's own, before the switch. */
  children?: ReactNode;
}) {
  return (
    <div
      data-shelf-bar=""
      onKeyDown={(event) => {
        // Escape in Find takes its words back before it does anything else.
        if (event.key !== "Escape" || !find || !(event.target instanceof HTMLInputElement)) return;
        event.preventDefault();
        event.stopPropagation();
        onFind("");
      }}
      className={cn("flex flex-wrap items-center gap-x-3 gap-y-2.5", className)}
    >
      <div className="flex min-w-0 flex-[1_1_250px]">
        <Tabs tabs={tabs} current={tab} onPick={onTab} label={tabsLabel} fold={false} />
      </div>
      <div className="flex flex-none items-center gap-2">
        {children}
        <Segmented
          label="View"
          value={view}
          options={[
            {
              value: "grid",
              name: "Grid",
              label: (
                <span className={VIEW_ICON}>
                  <Icon name="sizes" size="s" />
                </span>
              ),
            },
            {
              value: "list",
              name: "List",
              label: (
                <span className={VIEW_ICON}>
                  <Icon name="list" size="s" />
                </span>
              ),
            },
          ]}
          onChange={onView}
        />
        <SearchField
          value={find}
          onValue={onFind}
          placeholder="Find"
          label={findLabel}
          type={findType}
          search={false}
          className="h-9 w-[200px] max-[900px]:w-[150px]"
          end={
            find ? (
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label={clearLabel}
                onClick={() => onFind("")}
              >
                <Icon name="x" size="xs" />
              </Button>
            ) : undefined
          }
        />
      </div>
    </div>
  );
}
