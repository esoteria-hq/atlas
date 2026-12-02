// Connected (ESO-429; old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsConnected.tsx, old
// Atlas ADR-2156): every connected app as a card in sight, first on the page: its mark, its name,
// whether it reads (or, in red, that it needs reconnecting) and Manage. What it reads and says in
// full is the card's description and its Manage panel. A disconnect waiting out its thirty seconds
// says so, with Undo, until Atlas has answered it. Two connections to one app (two Google
// accounts) are told apart by as whom they read. A custom MCP connection wears the same card in
// the same grid, after the built-in apps that need the user if it needs them too, else at the end.
// A Mac app macOS keeps out is fixed where its gate lives (`MacFix`): its System Settings page,
// then Reopen Atlas for iMessage or Check again.
import { useStore } from "@nanostores/react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId } from "react";
import type { McpConnectionView, McpPresetView } from "../../../contract/generated";
import type { MacConnectorState } from "../../../preload/bridge";
import { type Connector, needsYou } from "../../api/connectors";
import { MAC_APP_WORDS, MAC_APPS_KEY } from "../../api/local-connectors";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useConnectorsStore } from "../../store/connectors";
import { useRovingList } from "../../components/use-roving-list";
import { bringIntoView } from "../../lib/scroll-into-view";
import { cn } from "../../lib/utils";
import { CATALOG_GRID, ConnectorMark, OFFLINE, StatusWords } from "./connector-parts";
import { customLost } from "../../api/custom-mcp";
import { cardStatus, connectedLine, customStatus, readWhen } from "./connector-words";
import { notesCheck } from "./mcp-notes-check";
import { useDisconnect } from "./use-disconnect";

/** A connected card's key, which a search's Show finds it by: a custom connection's is marked
 * apart, so its id never meets a built-in app's. */
export const cardKey = (c: Connector | McpConnectionView) =>
  "tools" in c ? `custom:${c.id}` : c.id;

/** Brings the connected card `key` names into view and to the keyboard. */
export function showConnectedCard(key: string) {
  const card = [...document.querySelectorAll<HTMLElement>("[data-connected]")].find(
    (el) => el.dataset.connected === key,
  );
  if (!card) return;
  bringIntoView(card, { smooth: true });
  card.focus({ preventScroll: true });
}

export function ConnectedList({
  rows,
  custom,
  presets,
  offline,
  onManage,
  onManageCustom,
}: {
  rows: readonly Connector[];
  custom: readonly McpConnectionView[];
  presets: readonly McpPresetView[];
  offline: boolean;
  onManage: (c: Connector) => void;
  onManageCustom: (c: McpConnectionView) => void;
}) {
  const held = useStore(useConnectorsStore().$held);
  const { undo } = useDisconnect();
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
  // One list the arrows walk as a grid: ↓/↑ by a line, ←/→ by a card; from rest ↓ enters it.
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    columns: true,
  });
  const builtIn = (c: Connector) => {
    const label = labelOf(c, rows);
    const holding = held[c.id] !== undefined;
    const when = c.readAt ? readWhen(c.readAt, now) : (c.account ?? null);
    const line = connectedLine(c, { offline, held: holding });
    return (
      <ConnectedCard
        key={cardKey(c)}
        cardKey={cardKey(c)}
        mark={<ConnectorMark c={c} />}
        label={label}
        status={cardStatus(c, { offline, held: holding })}
        about={[!needsYou(c) && !holding ? when : null, line].filter(Boolean).join(" · ")}
        undo={holding && held[c.id] === "waiting" ? () => undo(c) : null}
        manage={{ onClick: () => onManage(c) }}
      />
    );
  };
  const ofCustom = (c: McpConnectionView) => {
    const preset = presets.find((p) => p.id === c.preset_id);
    return (
      <ConnectedCard
        key={cardKey(c)}
        cardKey={cardKey(c)}
        mark={<ConnectorMark c={{ id: c.id, monogram: c.name }} />}
        label={c.name}
        status={customStatus(c)}
        about={[preset?.name, c.url, c.problem, notesCheck(preset)].filter(Boolean).join(" · ")}
        undo={null}
        manage={{
          onClick: () => onManageCustom(c),
          disabled: offline,
          title: offline ? OFFLINE : undefined,
        }}
      />
    );
  };
  return (
    <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus} className={CATALOG_GRID}>
      {rows.filter(needsYou).map(builtIn)}
      {custom.filter(customLost).map(ofCustom)}
      {rows.filter((c) => !needsYou(c)).map(builtIn)}
      {custom.filter((c) => !customLost(c)).map(ofCustom)}
    </div>
  );
}

/** One connected app's card, a built-in app's or a custom connection's: its mark, name and
 * status, Undo while a disconnect waits, and Manage. */
function ConnectedCard({
  cardKey,
  mark,
  label,
  status,
  about,
  undo,
  manage,
}: {
  cardKey: string;
  mark: ReactNode;
  label: string;
  status: { words: string; lost: boolean };
  /** What it says in full: when it last read or as whom, and its line; a custom connection's
   * preset, address and problem. */
  about: string;
  undo: (() => void) | null;
  manage: { onClick: () => void; disabled?: boolean; title?: string };
}) {
  const described = useId();
  return (
    <article
      aria-label={status.lost ? `${label}, needs you` : label}
      aria-describedby={described}
      title={about}
      tabIndex={-1}
      data-roving=""
      data-app-tile=""
      data-connected={cardKey}
      className={cn(
        "flex min-w-0 items-center gap-3 rounded-paper p-3.5",
        status.lost ? "border border-warn/40" : "shadow-edge",
      )}
    >
      {mark}
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <b className="truncate text-body font-medium text-ink">{label}</b>
        <StatusWords lost={status.lost} className="text-faint">
          {status.words}
        </StatusWords>
        <span id={described} className="sr-only">
          {about}
        </span>
      </span>
      {undo && (
        <Button variant="ghost" size="sm" aria-label={`Undo disconnecting ${label}`} onClick={undo}>
          <Icon name="undo" size="xs" />
          Undo
        </Button>
      )}
      <Button
        variant="quiet"
        size="sm"
        disabled={manage.disabled}
        title={manage.title}
        aria-label={`Manage ${label}`}
        onClick={manage.onClick}
      >
        Manage
      </Button>
    </article>
  );
}

/** A Mac app macOS keeps out, on its banner and its Manage panel: its System Settings page, then
 * the step that makes the grant take, Reopen Atlas for one whose access takes hold only then
 * (iMessage, Commands and Apps: a running app doesn't get Full Disk Access), else Check again.
 * The banner shows one step at a time; the panel (`together`) keeps Open settings, with Reopen
 * Atlas beside it at once, or Check again once the settings are open. */
export function MacFix({
  app,
  lead,
  label,
  opened,
  onOpened,
  together = false,
}: {
  app: MacConnectorState;
  /** The page's one black key (R100): only the first lost app's. */
  lead: boolean;
  label: string;
  opened: boolean;
  onOpened: () => void;
  together?: boolean;
}) {
  const queries = useQueryClient();
  const checking = useIsFetching({ queryKey: MAC_APPS_KEY }) > 0;
  const reopens = MAC_APP_WORDS[app.connector].reopens;
  const open = (
    <Button
      variant={lead ? "primary" : "quiet"}
      size="sm"
      data-main-key={lead ? "" : undefined}
      aria-label={`Open System Settings for ${label}`}
      onClick={() => {
        void window.atlas.mac.openSettings(app.connector);
        onOpened();
      }}
    >
      Open settings
    </Button>
  );
  const after = (variant: "primary" | "quiet") =>
    reopens ? (
      <Button variant={variant} size="sm" onClick={() => void window.atlas.mac.reopen()}>
        <Icon name="repeat" size="xs" />
        Reopen Atlas
      </Button>
    ) : (
      <Button
        variant={variant}
        size="sm"
        disabled={checking}
        onClick={() => void queries.invalidateQueries({ queryKey: MAC_APPS_KEY })}
      >
        {checking ? "Checking" : "Check again"}
      </Button>
    );
  if (together) {
    return (
      <>
        {open}
        {(reopens || opened) && after("quiet")}
      </>
    );
  }
  return opened ? after(lead ? "primary" : "quiet") : open;
}

/** A card's name, and as whom it reads when another card has the same name (two Google
 * accounts). */
export function labelOf(c: Connector, rows: readonly Connector[]): string {
  const twin = rows.some((other) => other !== c && other.name === c.name);
  return twin && c.account ? `${c.name}, ${c.account}` : c.name;
}
