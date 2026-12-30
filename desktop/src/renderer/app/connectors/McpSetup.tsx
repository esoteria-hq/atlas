// Hosted MCP enrollment displays the server, authentication and selected tool contracts.
import { useSelfHosted } from "../../api/self-hosted";
import { Icon } from "../../components/icon";
import { Modal } from "../../components/modal";
import { Button } from "../../components/ui/button";
import { categoryName, presetCategory } from "./connector-categories";
import { ConnectorMark, type Fact, FactRows, PanelGroup } from "./connector-parts";
import { iconOf, logoOf } from "./connector-logos";
import { ConnectorSkills } from "./ConnectorSkills";
import { ToolChoices } from "./McpToolChoices";
import { useMcpSetup, type McpSetupTarget } from "./use-mcp-setup";
import { McpSetupFields } from "./McpSetupFields";
import { AUTHENTICATION, McpPermissions } from "./McpPermissions";
import { nameOfAddress, websiteOf } from "./mcp-address";
import { notesCheck } from "./mcp-notes-check";

/** A custom server's own mark, found as its address or name is typed; a plug until one is known. */
function CustomMark({ url, name }: { url: string; name: string }) {
  const known = [nameOfAddress(url), name.trim()]
    .map((word) => word.toLowerCase().replaceAll(/[^a-z0-9]+/g, ""))
    .find((id) => id && (logoOf(id) || iconOf(id)));
  if (known) return <ConnectorMark c={{ id: known, monogram: name }} large />;
  return (
    <span className="grid size-11 flex-none place-items-center text-ink-2">
      <Icon name="plug" />
    </span>
  );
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
        ["watch", "Background sync", notesCheck(preset) ?? "Off"],
      ]
    : [];
  return (
    <Modal
      title={
        preset
          ? `${reconnect ? "Reconnect" : "Connect"} ${preset.name}`
          : reconnect
            ? "Reconnect custom connector"
            : another
              ? "Add another account"
              : "Add a connector"
      }
      mark={
        preset ? (
          <ConnectorMark
            c={{ id: preset.service_id, monogram: preset.name.slice(0, 2).toUpperCase() }}
            large
          />
        ) : (
          <CustomMark url={url} name={name} />
        )
      }
      sub={
        preset ? (
          <span className="text-meta text-ink-3">{categoryName(presetCategory(preset))}</span>
        ) : undefined
      }
      onClose={onClose}
      foot={
        <>
          <Button variant="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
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
              : setup || preset || (transport === "http" && auth === "oauth")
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
            ? "An MCP server over HTTPS, local HTTP or a local command (stdio). Atlas uses only the tools you enable, within your requests."
            : "A public HTTPS MCP server, hosted by its provider. Atlas uses only the tools you enable, within your requests."}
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
    </Modal>
  );
}
