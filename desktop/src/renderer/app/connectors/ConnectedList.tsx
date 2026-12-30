// Connected: every connected app as a card, first on the lane, its logo leading. One that stopped
// working stands before them in amber, saying what stopped, with the key that fixes it.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsConnected.tsx.
import { type ReactNode, useId } from "react";
import type { McpConnectionView, McpPresetView } from "../../../contract/generated";
import { type Connector, needsYou } from "../../api/connectors";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { WalkGroup } from "../../components/walk";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import { useMinute } from "../../lib/use-now";
import { categoryLight } from "./category-light";
import { connectorCategory, presetCategory } from "./connector-categories";
import { ConnectorMark, OFFLINE, StatusWords } from "./connector-parts";
import { CustomLostKeys, LostKeys } from "./LostKeys";
import { customLost } from "../../api/custom-mcp";
import { useRepZone } from "../../api/settings";
import {
  cardAction,
  cardStatus,
  type ConnectionStatus,
  connectedLine,
  customCardAction,
  customNeedsSetup,
  customStatus,
  needsSetup,
  readWhen,
  type SetupFocus,
} from "./connector-words";
import { notesCheck } from "./mcp-notes-check";

/**
 * A connected card's key; a custom connection's is marked apart so it never meets a built-in app's.
 */
export const cardKey = (c: Connector | McpConnectionView) =>
  "tools" in c ? `custom:${c.id}` : c.id;

/** The groups' names, as the lane and the menu over it say them. */
export const CONNECTED_STOP = "Connected";
/** The apps that wait on the user: lost, or with something left to set up. */
export const WAITING_STOP = "Needs you";

export function ConnectedList({
  rows,
  custom,
  presets,
  answered,
  offline,
  onManage,
  onManageCustom,
  onReconnect,
  onReconnectCustom,
}: {
  rows: readonly Connector[];
  custom: readonly McpConnectionView[];
  presets: readonly McpPresetView[];
  /** Atlas has said what is connected; until then the apps here are only this computer's own. */
  answered: boolean;
  offline: boolean;
  onManage: (c: Connector, focus?: SetupFocus) => void;
  onManageCustom: (c: McpConnectionView) => void;
  onReconnect: (c: Connector) => void;
  onReconnectCustom: (c: McpConnectionView) => void;
}) {
  const now = useMinute();
  const zone = useRepZone();
  const lost = rows.filter(needsYou);
  const lostCustom = custom.filter(customLost);
  const setUp = rows.filter((c) => !needsYou(c) && needsSetup(c));
  const setUpCustom = custom.filter(customNeedsSetup);
  const waiting = lost.length + lostCustom.length + setUp.length + setUpCustom.length;
  const ready = rows.length + custom.length - waiting;
  const builtIn = (c: Connector) => {
    const label = labelOf(c, rows);
    const status = cardStatus(c, { offline });
    const action = cardAction(c, label);
    const account = c.identity?.account;
    const heading = status.health === "ok" && account && status.words === account ? c.name : label;
    const when = c.access?.read?.at ? readWhen(c.access.read.at, now, zone) : (account ?? null);
    const line = connectedLine(c, { offline });
    return (
      <ConnectedCard
        key={cardKey(c)}
        cardKey={cardKey(c)}
        mark={<ConnectorMark c={c} size="xl" />}
        light={categoryLight(connectorCategory(c))}
        label={label}
        heading={heading}
        status={status}
        wide={!!c.issue?.signOut?.helpUrl || c.local?.kind === "mac"}
        about={[!needsYou(c) ? when : null, line].filter(Boolean).join(" · ")}
        fix={
          needsYou(c) ? (
            <LostKeys
              c={c}
              lead={c === lost[0]}
              offline={offline}
              onReconnect={() => onReconnect(c)}
            />
          ) : null
        }
        manage={{
          label: action.label,
          ariaLabel: action.ariaLabel,
          onClick: () => onManage(c, action.focus),
        }}
      />
    );
  };
  const ofCustom = (c: McpConnectionView) => {
    const preset = presets.find((p) => p.id === c.preset_id);
    const action = customCardAction(c);
    return (
      <ConnectedCard
        key={cardKey(c)}
        cardKey={cardKey(c)}
        mark={<ConnectorMark c={{ id: preset?.service_id ?? c.id, monogram: c.name }} size="xl" />}
        light={preset ? categoryLight(presetCategory(preset)) : "lake"}
        label={c.name}
        status={customStatus(c)}
        about={[preset?.name, c.url, c.problem, notesCheck(preset)].filter(Boolean).join(" · ")}
        fix={
          customLost(c) ? (
            <CustomLostKeys
              c={c}
              lead={lost.length === 0 && c === lostCustom[0]}
              offline={offline}
              onReconnect={() => onReconnectCustom(c)}
            />
          ) : null
        }
        manage={{
          label: action.label,
          ariaLabel: action.ariaLabel,
          onClick: () => onManageCustom(c),
          disabled: offline,
          ...(offline ? { title: OFFLINE } : {}),
        }}
      />
    );
  };
  return (
    <div data-ui-anchor="connected" className="flex min-h-0 flex-none gap-10">
      {waiting > 0 && (
        <WalkGroup name={WAITING_STOP} count={waiting} className="lane-tiles">
          {lost.map(builtIn)}
          {lostCustom.map(ofCustom)}
          {setUp.map(builtIn)}
          {setUpCustom.map(ofCustom)}
        </WalkGroup>
      )}
      {ready > 0 && (
        <WalkGroup
          name={CONNECTED_STOP}
          count={answered ? ready : undefined}
          className="lane-tiles"
        >
          {rows.filter((c) => !needsYou(c) && !needsSetup(c)).map(builtIn)}
          {custom.filter((c) => !customLost(c) && !customNeedsSetup(c)).map(ofCustom)}
        </WalkGroup>
      )}
    </div>
  );
}

function ConnectedCard({
  cardKey,
  mark,
  light,
  label,
  heading = label,
  status,
  about,
  fix,
  wide = false,
  manage,
}: {
  cardKey: string;
  mark: ReactNode;
  /** The ink of the kind of app it is; amber while it waits on the user. */
  light: Light;
  label: string;
  heading?: string;
  status: ConnectionStatus;
  about: string;
  /** What stopped, in words, and the key that mends it. */
  fix: ReactNode;
  /** It has two keys side by side. */
  wide?: boolean;
  manage: {
    label: string;
    ariaLabel: string;
    onClick: () => void;
    disabled?: boolean;
    title?: string;
  };
}) {
  const described = useId();
  const lost = status.health === "lost";
  const waits = lost || status.health === "setup";
  const live = !manage.disabled;
  const open = () => {
    if (live) manage.onClick();
  };
  return (
    <article
      aria-label={lost ? `${label}, needs you` : waits ? `${label}, needs setup` : label}
      aria-describedby={described}
      title={about}
      tabIndex={-1}
      data-roving=""
      data-roving-words={label}
      data-app-tile=""
      data-connected={cardKey}
      data-place={cardKey}
      data-walk-item={waits ? "amber" : light}
      data-light={waits ? "amber" : light}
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
        "leaf lane-leaf group relative flex min-w-0 flex-col justify-between gap-3 rounded-paper-2 p-4",
        !fix ? "min-w-[236px] [contain:inline-size]" : wide ? "w-[364px]" : "w-[272px]",
      )}
    >
      <span data-mark="" className="relative flex min-h-0 flex-1 items-start">
        {mark}
      </span>
      {waits && (
        <span
          data-light="amber"
          data-your-move=""
          className="move-chip absolute top-4 right-4 max-w-[calc(100%-104px)]"
        >
          <Icon name="plug" size="s" />
          <span title={status.title ?? status.words} className="truncate">
            {status.words}
          </span>
        </span>
      )}
      {manage.label === "Manage" && (
        // The whole card opens the same window, so its key shows only to the hand or the keyboard.
        <span
          className={cn(
            "absolute right-3 z-[1] opacity-0 transition-opacity duration-150 group-hover:opacity-100 focus-within:opacity-100 [@media(hover:none)]:opacity-100",
            fix ? "bottom-4" : "top-3",
          )}
        >
          <Button
            variant="ghost"
            size="icon-sm"
            disabled={manage.disabled}
            title={manage.title ?? "Manage"}
            aria-label={manage.ariaLabel}
            onClick={manage.onClick}
          >
            <Icon name="more" size="s" />
          </Button>
        </span>
      )}
      <span className="relative flex w-full min-w-0 flex-none flex-col items-start">
        <b className="line-clamp-2 text-title leading-[1.25] font-medium [overflow-wrap:anywhere] text-ink">
          {heading}
        </b>
        {!waits && <StatusWords status={status} className="max-w-full text-meta" />}
        {fix}
        {manage.label !== "Manage" && (
          <Button
            variant="quiet"
            size="sm"
            className="mt-3"
            disabled={manage.disabled}
            title={manage.title}
            aria-label={manage.ariaLabel}
            onClick={manage.onClick}
          >
            {manage.label}
          </Button>
        )}
        <span id={described} className="sr-only">
          {about}
        </span>
      </span>
    </article>
  );
}

export function labelOf(c: Connector, rows: readonly Connector[]): string {
  const twin = rows.some((other) => other !== c && other.name === c.name);
  return twin && c.identity?.account ? `${c.name}, ${c.identity.account}` : c.name;
}
