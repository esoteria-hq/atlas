// A lost app's banner, above everything on Connectors, with the key that fixes it.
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
  lost: readonly Connector[];
  custom: readonly McpConnectionView[];
  offline: boolean;
  onReconnect: (c: Connector) => void;
  onReconnectCustom: (c: McpConnectionView) => void;
}) {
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
  const helpUrl = !waits && !c.local ? (c.issue?.signOut?.helpUrl ?? null) : null;
  return (
    <Banner
      label={c.local ? `${c.name} needs you` : `${c.name} stopped working`}
      title={c.issue?.note && !c.local ? `${c.name} ${c.issue.note}.` : undefined}
      mark={<ConnectorMark c={c} small />}
      fix={
        mac ? (
          <MacFix app={mac} lead={lead} label={c.name} opened={opened} onOpened={onOpened} />
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            {helpUrl && (
              <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(helpUrl)}>
                Open Google Security Checkup
              </Button>
            )}
            <ReconnectKey
              name={c.name}
              label={fixLabel(c)}
              lead={lead}
              waits={waits}
              disabled={!(c.connect || c.local)}
              onReconnect={onReconnect}
            />
          </div>
        )
      }
    >
      <b className="font-medium">{c.name}</b>{" "}
      {waits
        ? `${c.issue?.note ?? "stopped working"}, and Atlas hasn't answered yet: reconnecting waits until it's back.`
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
