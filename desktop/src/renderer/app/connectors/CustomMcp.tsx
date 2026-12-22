// Custom MCP connections beside Atlas's built-in connectors: the setup window and each connection's
// Manage.
import { useState } from "react";
import type { McpConnectionView } from "../../../contract/generated";
import { useCustomMcp, useMcpCatalog } from "../../api/custom-mcp";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useOffline } from "../../store/reach";
import { CustomMcpManage } from "./CustomMcpManage";
import { McpSetup } from "./McpSetup";
import type { McpSetupTarget } from "./use-mcp-setup";

export function AddCustomConnector() {
  const [setup, setSetup] = useState(false);
  const offline = useOffline();
  return (
    <>
      <Button size="sm" data-ui-anchor="custom" disabled={offline} onClick={() => setSetup(true)}>
        <Icon name="plus" size="xs" />
        Add a custom connector
      </Button>
      {setup && <McpSetup target={{ kind: "new-custom" }} onClose={() => setSetup(false)} />}
    </>
  );
}

export type CustomSheet =
  { kind: "manage"; id: string } | { kind: "setup"; target: McpSetupTarget } | null;

export const reconnecting = (connection: McpConnectionView): CustomSheet => ({
  kind: "setup",
  target: { kind: "existing", connection, mode: "reconnect" },
});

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
