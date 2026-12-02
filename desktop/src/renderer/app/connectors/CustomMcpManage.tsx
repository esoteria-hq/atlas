// A custom MCP connection's Manage panel: the built-in apps' panel (`manage-panel.tsx`) with what a
// custom connection has. Its head: the letter mark, its name, and whether it reads with how many
// tools are on, in red once it needs reconnecting, with the server's reason under it. Its tools
// are its action rows (`ConnectorActions`), each switched on or off and given its level, with
// Refresh tools beside them, shown even while the tools can't be read; then whether its views show
// in chats; then the account: the name the user gave it (renamed here), its address, how it signs
// in and what Atlas does with it on its own. Its foot: Reconnect, Add another account and a red
// Disconnect, which asks first and removes it at once: a removed connection can't come back.
import { useState } from "react";
import type { McpConnectionView, McpPresetView } from "../../../contract/generated";
import { DrawerInput } from "../../components/drawer";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { possessive } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { setViewsShown, useViewsShown } from "../../store/views-off";
import { SHOW_VIEWS } from "../views/view-words";
import { ConnectorActions } from "./ConnectorActions";
import {
  ConnectorMark,
  type Fact,
  FactRows,
  OFFLINE,
  PANEL_BOX,
  PanelGroup,
  Problem,
  SignInProblemNote,
} from "./connector-parts";
import { customStatus } from "./connector-words";
import { ConfirmDisconnect, ManagePanel } from "./manage-panel";
import { AUTHENTICATION } from "./McpPermissions";
import { notesCheck } from "./mcp-notes-check";
import { useMcpManagement } from "./use-mcp-management";

export function CustomMcpManage({
  connection,
  preset,
  onClose,
  onReconnect,
  onAnother,
}: {
  connection: McpConnectionView;
  /** The catalog entry it was connected from, if any. */
  preset: McpPresetView | undefined;
  onClose: () => void;
  onReconnect: () => void;
  onAnother: () => void;
}) {
  const offline = useOffline();
  const { current, name, setName, busy, error, run } = useMcpManagement(connection, onClose);
  const [removing, setRemoving] = useState(false);
  const waits = busy || offline;
  const why = offline ? OFFLINE : undefined;
  if (removing) {
    return (
      <ConfirmDisconnect
        name={current.name}
        blocked={waits ? { why } : null}
        going={busy}
        onKeep={() => setRemoving(false)}
        onDisconnect={() => void run("remove")}
      >
        <p className="m-0 text-body">
          Atlas stops using {possessive(current.name)} tools. Nothing it already did with them is
          undone.
        </p>
        <p className="m-0 text-faint text-ink-3">
          It goes at once: connecting it again means setting it up again.
        </p>
        <Problem text={error} />
      </ConfirmDisconnect>
    );
  }
  const facts: Fact[] = [
    [
      "people",
      "Name",
      <NameField
        key="name"
        name={name}
        saved={current.name}
        busy={waits}
        onName={setName}
        onSave={() => void run("save")}
      />,
    ],
    ["globe", "Address", current.url],
    ["key", "Sign-in", AUTHENTICATION[current.auth]],
    ...(preset ? [["spark", "From", preset.name] as const] : []),
    ["eye", "On its own", notesCheck(preset) ?? "No background monitoring"],
  ];
  return (
    <ManagePanel
      title={current.name}
      mark={<ConnectorMark c={{ id: current.id, monogram: current.name }} large />}
      status={customStatus(connection)}
      purpose={preset?.about}
      onClose={onClose}
      foot={
        <>
          <Button disabled={waits} title={why} onClick={onReconnect}>
            <Icon name="plug" size="xs" />
            Reconnect
          </Button>
          <Button disabled={waits} title={why} onClick={onAnother}>
            <Icon name="plus" size="xs" />
            Add another account
          </Button>
          <Button
            variant="sever"
            className="ml-auto"
            disabled={waits}
            title={why}
            onClick={() => setRemoving(true)}
          >
            Disconnect
          </Button>
        </>
      }
    >
      {connection.problem && (
        <SignInProblemNote problem={{ text: connection.problem, adminLink: null }} />
      )}
      <ConnectorActions
        connectionId={current.id}
        action={
          <Button
            variant="ghost"
            size="sm"
            disabled={waits}
            title={why}
            onClick={() => void run("refresh")}
          >
            <Icon name="repeat" size="xs" />
            Refresh tools
          </Button>
        }
      />
      <PanelGroup label="In chats">
        <div className={PANEL_BOX}>
          <ViewsSwitch server={current.name} />
        </div>
      </PanelGroup>
      <PanelGroup label="Account">
        <FactRows rows={facts} />
        <p className="m-0 text-faint text-ink-3">
          The name is your label: Atlas hasn&apos;t checked which account the server signs in as. To
          use another server address, add another account.
        </p>
      </PanelGroup>
      <Problem text={error} />
    </ManagePanel>
  );
}

/** The name the user gave it, changed in place and kept on Save. */
function NameField({
  name,
  saved,
  busy,
  onName,
  onSave,
}: {
  name: string;
  saved: string;
  busy: boolean;
  onName: (name: string) => void;
  onSave: () => void;
}) {
  const changed = name.trim() !== "" && name.trim() !== saved;
  return (
    <span className="flex items-center gap-2">
      <DrawerInput
        aria-label="Connection name"
        value={name}
        maxLength={100}
        onChange={(e) => onName(e.target.value)}
        className="min-w-0 flex-1"
      />
      {changed && (
        <Button size="sm" disabled={busy} aria-label="Save name" onClick={onSave}>
          Save
        </Button>
      )}
    </span>
  );
}

/** Whether this connection's views show in Atlas's chats (S35): on by default, on this computer. */
function ViewsSwitch({ server }: { server: string }) {
  const shown = useViewsShown(server);
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-3">
      <span className="text-body text-ink">{SHOW_VIEWS}</span>
      <Switch on={shown} onFlip={() => setViewsShown(server, !shown)} label={SHOW_VIEWS} />
    </div>
  );
}
