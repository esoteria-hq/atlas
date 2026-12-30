// A named stretch of Routines' lane, its cards a list. A link into the page can still go to it.
import type { ReactNode } from "react";
import { WalkGroup } from "../../components/walk";

export function CardGroup({
  name,
  count,
  anchor,
  keys,
  children,
}: {
  name: string;
  count?: number | undefined;
  /** Its place in the app map. */
  anchor?: string | undefined;
  keys?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div data-ui-anchor={anchor} className="flex min-h-0 flex-none">
      <WalkGroup name={name} count={count} keys={keys}>
        <ul className="routine-rows">{children}</ul>
      </WalkGroup>
    </div>
  );
}
