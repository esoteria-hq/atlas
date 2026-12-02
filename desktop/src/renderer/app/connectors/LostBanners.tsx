// A lost app's banner, above everything on Connectors (ESO-429): "Slack stopped working. Atlas
// can't read … until you reconnect it.", with the key that fixes it: Reconnect (the drawer that
// signs in again), Fix for one on this computer, or a Mac app's own steps (`MacFix`). A custom
// connection that stopped gets one too, after the built-in apps', whose Reconnect sets it up again.
// The first banner's key is in ink, and saying its word presses it, as the line's did before it
// moved here.
import { type ReactNode, useState } from "react";
import type { McpConnectionView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { MacFix } from "./ConnectedList";
import { ConnectorMark, OFFLINE } from "./connector-parts";
import { fixLabel, lostLine, worksOffline } from "./connector-words";

export function LostBanners({
  lost,
  custom,
  offline,
  onReconnect,
  onReconnectCustom,
}: {
  /** The apps that need the user, none held for a disconnect, in the page's order. */
  lost: readonly Connector[];
  /** The custom connections that stopped. */
  custom: readonly McpConnectionView[];
  offline: boolean;
  onReconnect: (c: Connector) => void;
  onReconnectCustom: (c: McpConnectionView) => void;
}) {
  // The Mac apps whose System Settings page the user opened from their banner.
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  if (!lost.length && !custom.length) return null;
  return (
    <div className="flex flex-col gap-2">
      {lost.map((c, i) => (
        <LostBanner
          key={c.id}
          c={c}
          lead={i === 0}
          offline={offline}
          opened={opened.has(c.id)}
          onOpened={() => setOpened(new Set([...opened, c.id]))}
          onReconnect={() => onReconnect(c)}
        />
      ))}
      {custom.map((c, i) => (
        <CustomLostBanner
          key={c.id}
          c={c}
          lead={!lost.length && i === 0}
          offline={offline}
          onReconnect={() => onReconnectCustom(c)}
        />
      ))}
    </div>
  );
}

/** A banner's frame: the app's mark, what stopped, and its key. */
function Banner({
  label,
  title,
  mark,
  children,
  fix,
}: {
  label: string;
  title: string | undefined;
  mark: ReactNode;
  children: ReactNode;
  fix: ReactNode;
}) {
  return (
    <section
      aria-label={label}
      title={title}
      className="flex flex-wrap items-center gap-3 rounded-paper bg-paper py-3 pr-3.5 pl-4"
    >
      {mark}
      <p className="m-0 min-w-0 flex-1 text-body text-ink">{children}</p>
      {fix}
    </section>
  );
}

/** Reconnect: in ink on the first banner, said or pressed. */
function ReconnectKey({
  name,
  label,
  lead,
  waits,
  disabled,
  onReconnect,
}: {
  name: string;
  label: string;
  lead: boolean;
  waits: boolean;
  disabled: boolean;
  onReconnect: () => void;
}) {
  useSaid(
    lead && !waits
      ? [{ words: label, run: onReconnect, effect: "goes", doing: `Opening ${name}` }]
      : [],
  );
  return (
    <Button
      variant={lead ? "primary" : "quiet"}
      size="sm"
      data-main-key={lead ? "" : undefined}
      disabled={waits || disabled}
      title={waits ? OFFLINE : undefined}
      aria-label={`${label} ${name}`}
      onClick={onReconnect}
    >
      {lead && label === "Reconnect" && <Icon name="plug" size="xs" />}
      {label}
    </Button>
  );
}

function LostBanner({
  c,
  lead,
  offline,
  opened,
  onOpened,
  onReconnect,
}: {
  c: Connector;
  lead: boolean;
  offline: boolean;
  opened: boolean;
  onOpened: () => void;
  onReconnect: () => void;
}) {
  const waits = offline && !worksOffline(c);
  const mac = c.local?.kind === "mac" ? c.local.app : null;
  return (
    <Banner
      // One on this computer may never have been allowed: it needs the user, not "stopped".
      label={c.local ? `${c.name} needs you` : `${c.name} stopped working`}
      // The engine's own words for what stopped, under the pointer.
      title={c.note && !c.local ? `${c.name} ${c.note}.` : undefined}
      mark={<ConnectorMark c={c} small />}
      fix={
        mac ? (
          <MacFix app={mac} lead={lead} label={c.name} opened={opened} onOpened={onOpened} />
        ) : (
          <ReconnectKey
            name={c.name}
            label={fixLabel(c)}
            lead={lead}
            waits={waits}
            disabled={!(c.connect || c.local)}
            onReconnect={onReconnect}
          />
        )
      }
    >
      <b className="font-medium">{c.name}</b>{" "}
      {waits
        ? `${c.note ?? "stopped working"}, and Atlas hasn't answered yet: reconnecting waits until it's back.`
        : lostLine(c, opened)}
    </Banner>
  );
}

function CustomLostBanner({
  c,
  lead,
  offline,
  onReconnect,
}: {
  c: McpConnectionView;
  lead: boolean;
  offline: boolean;
  onReconnect: () => void;
}) {
  return (
    <Banner
      label={`${c.name} stopped working`}
      title={c.problem ?? undefined}
      mark={<ConnectorMark c={{ id: c.id, monogram: c.name }} small />}
      fix={
        <ReconnectKey
          name={c.name}
          label="Reconnect"
          lead={lead}
          waits={offline}
          disabled={false}
          onReconnect={onReconnect}
        />
      }
    >
      <b className="font-medium">{c.name}</b>{" "}
      {offline
        ? "stopped working, and Atlas hasn't answered yet: reconnecting waits until it's back."
        : "stopped working. Atlas can't use its tools until you reconnect it."}
    </Banner>
  );
}
