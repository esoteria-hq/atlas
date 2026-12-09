// Hosted MCP enrollment displays the server, authentication and selected tool contracts.
import { useSelfHosted } from "../../api/self-hosted";
import { Drawer } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import { categoryName, presetCategory } from "./connector-categories";
import { ConnectorMark, type Fact, FactRows, PanelGroup } from "./connector-parts";
import { ConnectorSkills } from "./ConnectorSkills";
import { ToolChoices } from "./McpToolChoices";
import { useMcpSetup, type McpSetupTarget } from "./use-mcp-setup";
import { McpSetupFields } from "./McpSetupFields";
import { AUTHENTICATION, McpPermissions } from "./McpPermissions";
import { notesCheck } from "./mcp-notes-check";

function websiteOf(url: string): string | null {
  try {
    const host = new URL(url).hostname.replace(/^(?:mcp|api|app|www|remote)\./i, "");
    return host || null;
  } catch {
    return null;
  }
}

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
  const showName = !preset || another || !!taken;
  const site = preset ? websiteOf(preset.url) : null;
  const presetFacts: Fact[] = preset
    ? [
        ["doc", "Category", categoryName(presetCategory(preset))],
        ["key", "Sign-in", AUTHENTICATION[preset.auth]],
        ...(site ? [["globe", "Website", site] as const] : []),
        ["eye", "Background sync", notesCheck(preset) ?? "Off"],
      ]
    : [];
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
      mark={
        preset ? (
          <ConnectorMark
            c={{ id: preset.service_id, monogram: preset.name.slice(0, 2).toUpperCase() }}
            large
          />
        ) : undefined
      }
      sub={
        preset ? (
          <span className="text-meta text-ink-3">{categoryName(presetCategory(preset))}</span>
        ) : undefined
      }
      onClose={onClose}
      foot={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            className="ml-auto"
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
      <p className="m-0 text-body text-ink">
        {preset
          ? preset.about
          : selfHosted
            ? "Connect an HTTPS, local HTTP, or local command (stdio) MCP server. Atlas uses only the tools you enable within your requests."
            : "Connect a public HTTPS MCP server. Its provider hosts it; Atlas uses the tools you enable within your requests."}
      </p>
      {!setup && taken && (
        <p role="status" className="m-0 text-meta text-ink-2">
          You have a connection named “{taken}” already. Give this one its own name.
        </p>
      )}
      {!setup ? (
        <McpSetupFields state={state} reconnect={reconnect} preset={preset} showName={showName} />
      ) : !setup.ready ? (
        <p className="m-0 text-meta text-ink-2">
          Finish signing in in your browser, then return here.
        </p>
      ) : (
        <ToolChoices tools={setup.tools} selected={selected} onChange={setSelected} />
      )}
      {preset && !setup && (
        <>
          <ConnectorSkills connectorId={preset.service_id} connected={false} />
          <McpPermissions preset={preset} />
          <PanelGroup label="Information">
            <FactRows rows={presetFacts} />
          </PanelGroup>
        </>
      )}
      {error && (
        <p role="alert" className="m-0 text-meta text-deny">
          {error}
        </p>
      )}
    </Drawer>
  );
}
