// A routine run's mark at the start of its row: the pause mark while it waits on the user, else a
// dot.
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";

export type RunState = "waiting" | "found" | "quiet" | "skipped" | "failed";

export function RunMark({ state }: { state: RunState }) {
  if (state === "waiting")
    return (
      <span
        aria-hidden="true"
        data-dot="waiting"
        className="mt-[3px] grid size-[14px] place-items-center text-ink"
      >
        <Icon name="pause" size="xs" />
      </span>
    );
  if (state === "skipped")
    return (
      <span
        aria-hidden="true"
        data-dot="skipped"
        className="mt-[7px] ml-[3.5px] size-[7px] rounded-full border-[1.5px] border-ink-3 bg-transparent"
      />
    );
  return (
    <span
      aria-hidden="true"
      data-dot={state}
      className={cn(
        "mt-[7px] ml-[3.5px] size-[7px] rounded-full",
        state === "failed"
          ? "border-[1.5px] border-ink bg-transparent"
          : state === "quiet"
            ? "bg-ink-4"
            : "bg-ink",
      )}
    />
  );
}
