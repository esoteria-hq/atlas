// Custom MCP connections beside Atlas's built-in connectors (ESO-429): "Add a custom connector" at
// the page's top right opens the setup drawer. Each custom connection is a card under Connected
// (`ConnectedList`) whose Manage opens its panel, which also reconnects it or adds another account;
// a lost one's banner reconnects it (`LostBanners`).
import { useState } from "react";
import type { McpConnectionView } from "../../../contract/generated";
import { useCustomMcp, useMcpCatalog } from "../../api/custom-mcp";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useOffline } from "../../store/reach";
import { CustomMcpManage } from "./CustomMcpManage";
import { McpSetup } from "./McpSetup";
import type { McpSetupTarget } from "./use-mcp-setup";

/** The page's top-right key: the setup drawer for a public MCP server the user names. */
export function AddCustomConnector() {
  const [setup, setSetup] = useState(false);
  const offline = useOffline();
  return (
    <>
      <Button data-ui-anchor="custom" disabled={offline} onClick={() => setSetup(true)}>
        <Icon name="plus" size="xs" />
        Add a custom connector
      </Button>
      {setup && <McpSetup target={{ kind: "new-custom" }} onClose={() => setSetup(false)} />}
    </>
  );
}

/** A custom connection's drawer open: its Manage panel, or its setup to reconnect it or add
 * another account. */
export type CustomSheet =
  { kind: "manage"; id: string } | { kind: "setup"; target: McpSetupTarget } | null;

/** Reconnecting `connection`, from its banner or its panel. */
export const reconnecting = (connection: McpConnectionView): CustomSheet => ({
  kind: "setup",
  target: { kind: "existing", connection, mode: "reconnect" },
});

/** The custom connection's drawer `sheet` names, if any. */
export function CustomSheets({
  sheet,
  onSheet,
}: {
  sheet: CustomSheet;
  onSheet: (sheet: CustomSheet) => void;
}) {
  const read = useCustomMcp();
  const catalog = useMcpCatalog();
  const close = () => onSheet(null);
  if (!sheet) return null;
  if (sheet.kind === "setup") return <McpSetup target={sheet.target} onClose={close} />;
  const current = read.data?.connections.find((c) => c.id === sheet.id);
  if (!current) return null;
  return (
    <CustomMcpManage
      connection={current}
      preset={catalog.data?.presets.find((p) => p.id === current.preset_id)}
      onClose={close}
      onReconnect={() => onSheet(reconnecting(current))}
      onAnother={() =>
        onSheet({
          kind: "setup",
          target: { kind: "existing", connection: current, mode: "another" },
        })
      }
    />
  );
}

/** The custom connections couldn't be read: said where they would be, with Try again. */
export function CustomReadFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <p role="alert" className="m-0 flex items-center gap-2 text-meta text-ink-2">
      Custom connections could not be read.
      <Button variant="ghost" size="sm" onClick={onRetry}>
        Try again
      </Button>
    </p>
  );
}
