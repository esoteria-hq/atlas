// What a lost app's card says and does: what stopped, and the key that mends it.
import { type ReactNode, useState } from "react";
import type { McpConnectionView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { useSaid } from "../../components/say";
import { Button } from "../../components/ui/button";
import { MacFix } from "./MacFix";
import { OFFLINE } from "./connector-parts";
import { fixLabel, lostLine, worksOffline } from "./connector-words";
import { cap } from "../../lib/words";

function Lost({ words, children }: { words: string; children: ReactNode }) {
  return (
    <>
      <p
        data-long=""
        title={words}
        className="m-0 mt-0.5 line-clamp-3 text-meta leading-[18px] text-ink-2"
      >
        {words}
      </p>
      <span className="mt-3 flex items-center gap-1">{children}</span>
    </>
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

export function LostKeys({
  c,
  lead,
  offline,
  onReconnect,
}: {
  c: Connector;
  /** The first of them wears the page's one ink key. */
  lead: boolean;
  offline: boolean;
  onReconnect: () => void;
}) {
  const [opened, setOpened] = useState(false);
  const waits = offline && !worksOffline(c);
  const mac = c.local?.kind === "mac" ? c.local.app : null;
  const helpUrl = !waits && !c.local ? (c.issue?.signOut?.helpUrl ?? null) : null;
  return (
    <Lost
      words={cap(
        waits
          ? `${c.issue?.note ?? "stopped working"}, and Atlas hasn't answered yet: reconnecting waits until it's back.`
          : lostLine(c, opened),
      )}
    >
      {mac ? (
        <MacFix
          app={mac}
          lead={lead}
          label={c.name}
          opened={opened}
          onOpened={() => setOpened(true)}
        />
      ) : (
        <>
          <ReconnectKey
            name={c.name}
            label={fixLabel(c)}
            lead={lead}
            waits={waits}
            disabled={!(c.connect || c.local)}
            onReconnect={onReconnect}
          />
          {helpUrl && (
            <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(helpUrl)}>
              Open Google Security Checkup
            </Button>
          )}
        </>
      )}
    </Lost>
  );
}

export function CustomLostKeys({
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
    <Lost
      words={
        offline
          ? "Stopped working, and Atlas hasn't answered yet: reconnecting waits until it's back."
          : "Stopped working. Atlas can't use its tools until you reconnect it."
      }
    >
      <ReconnectKey
        name={c.name}
        label="Reconnect"
        lead={lead}
        waits={offline}
        disabled={false}
        onReconnect={onReconnect}
      />
    </Lost>
  );
}
