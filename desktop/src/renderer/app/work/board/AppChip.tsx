// An app on an area's page: its mark and its name on one line, then how it stands, or a plus
// where it waits to be connected. What the app is for is in its description and its tooltip.
import { type Connector, connectorId } from "../../../api/connectors";
import { Icon } from "../../../components/icon";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { useTileLit } from "../../../lib/keyboard-focus";
import { cn } from "../../../lib/utils";
import { CONNECT } from "../work-words";
import { AppMark } from "./AppMark";

export function AppChip({
  app,
  line,
  state = null,
  stopped = false,
  onOpen,
}: {
  app: Connector;
  /** What it brings, or what it found. */
  line: string | null;
  /** How it stands, in words; null for one that isn't connected. */
  state?: string | null;
  stopped?: boolean;
  onOpen: () => void;
}) {
  const { lit: raised, on } = useTileLit();
  return (
    <li className="min-w-0">
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        data-tile-cell=""
        data-connect-tile={state === null ? "" : undefined}
        aria-label={app.name}
        aria-description={[state ?? CONNECT, line].filter(Boolean).join(". ")}
        title={line ?? undefined}
        onClick={onOpen}
        {...on}
        className={cn(
          "group flex min-h-11 w-full items-center gap-3 rounded-[10px] px-2 py-1.5 text-left outline-offset-2",
          raised && "raise active:shadow-(--shadow-edge)",
        )}
      >
        <span data-app-row={connectorId(app)} className="flex flex-none">
          <AppMark c={app} />
        </span>
        <span className="min-w-0 flex-1 truncate text-meta font-medium text-ink">{app.name}</span>
        {state === null ? (
          <Icon
            name="plus"
            size="s"
            className={cn("transition-colors", raised ? "text-ink" : "text-ink-4")}
          />
        ) : (
          <span
            className={cn(
              "inline-flex flex-none items-center gap-1.5 text-faint",
              stopped ? "font-medium text-ink" : "text-ink-3",
            )}
          >
            {stopped && <Icon name="pause" size="xs" className="size-2.5 text-ink" />}
            {state}
          </span>
        )}
      </button>
    </li>
  );
}
