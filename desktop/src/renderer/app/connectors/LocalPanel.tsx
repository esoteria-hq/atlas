// Shared panel shell for connectors Atlas reaches locally without OAuth or an API key.
import type { ReactNode } from "react";
import type { Connector } from "../../api/connectors";
import { useRepZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { ConnectorMark, type Fact, FactRows, PanelGroup, Problem } from "./connector-parts";
import { localRowStatus, localStatus } from "./connector-words";
import { ManagePanel } from "./manage-panel";

export function LocalPanel({
  c,
  problem,
  foot,
  onClose,
  children,
}: {
  c: Connector;
  problem: string | null;
  foot?: ReactNode;
  onClose: () => void;
  children?: ReactNode;
}) {
  const offline = useOffline();
  const clock = useNow(60_000);
  const zone = useRepZone();
  const facts: Fact[] = [
    ["check", "Status", localRowStatus(c, offline, new Date(clock), zone)],
    ["eye", "Reads", cap(c.reads)],
  ];
  return (
    <ManagePanel
      title={c.name}
      mark={<ConnectorMark c={c} large />}
      status={localStatus(c, offline)}
      onClose={onClose}
      foot={foot}
    >
      <PanelGroup label="What Atlas can do">
        <p className="m-0 text-body">{c.copy?.purpose || c.what}</p>
      </PanelGroup>
      {children}
      <PanelGroup label="What Atlas reads">
        <FactRows rows={facts} />
      </PanelGroup>
      <Problem text={problem} />
    </ManagePanel>
  );
}
