// Connected: every connected app as a card in sight, first on the page.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsConnected.tsx.
import { useStore } from "@nanostores/react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId } from "react";
import type { McpConnectionView, McpPresetView } from "../../../contract/generated";
import type { MacConnectorState } from "../../../preload/bridge";
import { type Connector, needsYou } from "../../api/connectors";
import { MAC_APPS_KEY, macAppWords } from "../../api/local-connectors";
import { onMac } from "../../lib/platform";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useConnectorsStore } from "../../store/connectors";
import { useRovingList } from "../../components/use-roving-list";
import { bringIntoView } from "../../lib/scroll-into-view";
import { cn } from "../../lib/utils";
import { useMinute } from "../../lib/use-now";
import { CATALOG_GRID, ConnectorMark, OFFLINE, StatusWords } from "./connector-parts";
import { customLost } from "../../api/custom-mcp";
import {
  cardStatus,
  type ConnectionStatus,
  connectedLine,
  customStatus,
  readWhen,
} from "./connector-words";
import { notesCheck } from "./mcp-notes-check";
import { useDisconnect } from "./use-disconnect";

/**
 * A connected card's key; a custom connection's is marked apart so it never meets a built-in app's.
 */
export const cardKey = (c: Connector | McpConnectionView) =>
  "tools" in c ? `custom:${c.id}` : c.id;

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
  const now = useMinute();
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    columns: true,
  });
  const builtIn = (c: Connector) => {
    const label = labelOf(c, rows);
    const holding = held[c.id] !== undefined;
    const status = cardStatus(c, { offline, held: holding });
    const account = c.identity?.account;
    const heading = status.health === "ok" && account && status.words === account ? c.name : label;
    const when = c.access?.readAt ? readWhen(c.access.readAt, now) : (account ?? null);
    const line = connectedLine(c, { offline, held: holding });
    return (
      <ConnectedCard
        key={cardKey(c)}
        cardKey={cardKey(c)}
        mark={<ConnectorMark c={c} />}
        label={label}
        heading={heading}
        status={status}
        wrapStatus={c.connector === "linear" && status.health === "ok" && Boolean(c.account)}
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
        mark={<ConnectorMark c={{ id: preset?.service_id ?? c.id, monogram: c.name }} />}
        label={c.name}
        status={customStatus(c)}
        about={[preset?.name, c.url, c.problem, notesCheck(preset)].filter(Boolean).join(" · ")}
        undo={null}
        manage={{
          onClick: () => onManageCustom(c),
          disabled: offline,
          ...(offline ? { title: OFFLINE } : {}),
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

function ConnectedCard({
  cardKey,
  mark,
  label,
  heading = label,
  status,
  wrapStatus,
  about,
  undo,
  manage,
}: {
  cardKey: string;
  mark: ReactNode;
  label: string;
  heading?: string;
  status: ConnectionStatus;
  wrapStatus?: boolean;
  about: string;
  undo: (() => void) | null;
  manage: { onClick: () => void; disabled?: boolean; title?: string };
}) {
  const described = useId();
  const lost = status.health === "lost";
  const live = !manage.disabled;
  const open = () => {
    if (live) manage.onClick();
  };
  return (
    <article
      aria-label={lost ? `${label}, needs you` : label}
      aria-describedby={described}
      title={about}
      tabIndex={-1}
      data-roving=""
      data-app-tile=""
      data-connected={cardKey}
      {...actsOnReturn}
      onKeyDown={(event) => {
        if (event.key !== "Enter" || event.target !== event.currentTarget) return;
        event.preventDefault();
        open();
      }}
      onClick={(event) => {
        if (event.target instanceof Element && event.target.closest("button")) return;
        open();
      }}
      className={cn(
        "flex min-w-0 items-center gap-3 rounded-paper p-3.5 transition-colors duration-150 ease-paper motion-reduce:transition-none",
        lost ? "border border-warn/40" : "shadow-edge",
        live && "cursor-pointer hover:bg-paper",
      )}
    >
      {mark}
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <b className="truncate text-body font-medium text-ink">{heading}</b>
        <StatusWords status={status} wrap={wrapStatus} className="text-faint" />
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

/**
 * A Mac app macOS keeps out: its System Settings page, then Reopen Atlas where a running app
 * doesn't get Full Disk Access.
 */
export function MacFix({
  app,
  lead,
  label,
  opened,
  onOpened,
  together = false,
}: {
  app: MacConnectorState;
  lead: boolean;
  label: string;
  opened: boolean;
  onOpened: () => void;
  together?: boolean;
}) {
  const queries = useQueryClient();
  const checking = useIsFetching({ queryKey: MAC_APPS_KEY }) > 0;
  const reopens = macAppWords(app.connector).reopens;
  const open = onMac() ? (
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
  ) : null;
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
  if (!open) return after(lead ? "primary" : "quiet");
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

export function labelOf(c: Connector, rows: readonly Connector[]): string {
  const twin = rows.some((other) => other !== c && other.name === c.name);
  return twin && c.identity?.account ? `${c.name}, ${c.identity.account}` : c.name;
}
