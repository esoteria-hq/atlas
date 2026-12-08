// Hosted MCP enrollment displays the server, authentication and selected tool contracts.
import { useSelfHosted } from "../../api/self-hosted";
import { Drawer } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import { ToolChoices } from "./McpToolChoices";
import { useMcpSetup, type McpSetupTarget } from "./use-mcp-setup";
import { McpSetupFields } from "./McpSetupFields";
import { McpPermissions } from "./McpPermissions";
import { notesCheck } from "./mcp-notes-check";

export function McpSetup({ onClose, target }: { onClose: () => void; target: McpSetupTarget }) {
  const selfHosted = useSelfHosted();
  const state = useMcpSetup({ onClose, target });
  const {
    preset,
    reconnect,
    another,
    taken,
    name,
    transport,
    url,
    command,
    auth,
    token,
    setup,
    selected,
    setSelected,
    busy,
    error,
    inspect,
    connect,
  } = state;
  const missingTarget =
    transport === "stdio" ? !command.trim() : !url.trim() || (auth === "bearer" && !token.trim());
  return (
    <Drawer
      title={
        preset
          ? `${reconnect ? "Reconnect" : "Connect"} ${preset.name}`
          : reconnect
            ? "Reconnect custom MCP"
            : another
              ? "Add another account"
              : "Add custom MCP"
      }
      onClose={onClose}
      foot={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={
              busy ||
              (setup !== null && !setup.ready) ||
              (!setup && (!name.trim() || !!taken || missingTarget))
            }
            onClick={() => void (setup ? connect() : inspect())}
          >
            {busy
              ? transport === "http" && auth === "oauth"
                ? "Waiting for sign-in…"
                : "Connecting…"
              : setup
                ? "Connect"
                : transport === "http" && auth === "oauth"
                  ? "Connect"
                  : "Inspect tools"}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-sm text-ink-2">
        {preset
          ? `${preset.about} Choose which tools Atlas may use within your requests.`
          : selfHosted
            ? "Connect an HTTPS, local HTTP, or local command (stdio) MCP server. Atlas uses only the tools you enable within your requests."
            : "Connect a public HTTPS MCP server. Its provider hosts it; Atlas uses the tools you enable within your requests."}
      </p>
      {preset && (
        <p className="mb-4 text-sm text-ink-2">
          Your provider permissions and enabled tools both apply.{" "}
          {notesCheck(preset) ?? "Connecting does not start background monitoring."}
        </p>
      )}
      {preset && (
        <div className="mb-4">
          <McpPermissions preset={preset} />
        </div>
      )}
      {!setup && taken && (
        <p role="status" className="mb-4 text-sm text-ink-2">
          You have a connection named “{taken}” already. Give this one its own name.
        </p>
      )}
      {!setup ? (
        <McpSetupFields state={state} reconnect={reconnect} preset={preset} />
      ) : !setup.ready ? (
        <p>Finish signing in in your browser, then return here.</p>
      ) : (
        <ToolChoices tools={setup.tools} selected={selected} onChange={setSelected} />
      )}
      {error && (
        <p role="alert" className="mt-4">
          {error}
        </p>
      )}
    </Drawer>
  );
}
