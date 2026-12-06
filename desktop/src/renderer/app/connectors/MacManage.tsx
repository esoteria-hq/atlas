// An app on this Mac's Manage panel: the built-in apps' panel (`manage-panel.tsx`) with what a Mac
// app has, each part said from its one state (`macAppState`). Its head: the app's glyph, its name,
// and its card's status (`macStatus`), in red while macOS keeps Atlas out. Then what Atlas does
// there; while macOS keeps it out, macOS access with the fix (`MacFix`: Open settings, with Reopen
// Atlas beside it for an app that takes hold only once Atlas reopens, else Check again once the
// settings are open); Files' folders, each left in or out; Commands' Execution on this Mac;
// and What Atlas reads, with whether macOS lets it in. Off a Mac (Commands on Windows) nothing
// names macOS. Its foot turns the app on, or off with an ordinary key: turning it on again undoes
// it. Turning it on or off closes the panel with a toast, as connecting does; one macOS still
// keeps out stays open on its fix. The same panel is its Connect from Add an app.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { MacConnectorState } from "../../../preload/bridge";
import { FOLDER_NAMES, folderNames } from "../../../shared/mac-folders";
import type { Connector } from "../../api/connectors";
import {
  MAC_APP_WORDS,
  MAC_APPS_KEY,
  type MacAppState,
  macAppState,
} from "../../api/local-connectors";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { onMac, thisMacOrComputer } from "../../lib/platform";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { MacFix } from "./ConnectedList";
import {
  ConnectorMark,
  type Fact,
  FactRows,
  PANEL_BOX,
  PanelGroup,
  Problem,
} from "./connector-parts";
import { macStatus, statusOf } from "./connector-words";
import { ExecutionSetting } from "./ExecutionSetting";
import { ManagePanel } from "./manage-panel";
import { useChange } from "./use-change";

export function MacManage({
  c,
  app,
  onClose,
}: {
  c: Connector;
  app: MacConnectorState;
  onClose: () => void;
}) {
  const queries = useQueryClient();
  const { busy, problem, run } = useChange(
    `Atlas couldn't change that on ${thisMacOrComputer()}. Try again.`,
  );
  // The fix's System Settings page, once the user opened it from here.
  const [opened, setOpened] = useState(false);
  const offline = useOffline();
  const clock = useNow(60_000);
  const mac = window.atlas.mac;
  const state = macAppState(app);
  const gated = onMac();
  const words = rowWords(state, {
    working: statusOf(c, offline, new Date(clock)),
    refused: cap(c.note ?? MAC_APP_WORDS[app.connector].refused),
  });
  const change = (
    asking: () => Promise<MacConnectorState[]>,
    after?: (now?: MacConnectorState) => void,
  ) =>
    void run(asking, (apps) => {
      queries.setQueryData(MAC_APPS_KEY, apps);
      after?.(apps.find((one) => one.connector === app.connector));
    });
  const turnOn = () =>
    change(
      () => mac.switchOn(app.connector),
      (now) => {
        if (now && macAppState(now) === "on") {
          toast(`${c.name} is on.`);
          onClose();
        }
      },
    );
  const turnOff = () =>
    change(
      () => mac.switchOff(app.connector),
      () => {
        toast(`${c.name} is off.`);
        onClose();
      },
    );
  const facts: Fact[] = [
    ["check", "Status", words.status],
    ["eye", "Reads", cap(c.reads)],
    ...(gated ? [["lock", "macOS access", words.access] as const] : []),
  ];
  return (
    <ManagePanel
      title={c.name}
      mark={<ConnectorMark c={c} large />}
      status={macStatus(app)}
      purpose={c.purpose || c.what}
      onClose={onClose}
      foot={
        state === "off" ? (
          <Button variant="primary" disabled={busy} onClick={turnOn}>
            Turn on {c.name}
          </Button>
        ) : (
          <Button disabled={busy} onClick={turnOff}>
            Turn off {c.name}
          </Button>
        )
      }
    >
      {gated && state === "kept" && (
        <PanelGroup label="macOS access">
          <Allow app={app} />
          <div className="flex flex-wrap gap-2">
            <MacFix
              app={app}
              lead
              label={c.name}
              opened={opened}
              onOpened={() => setOpened(true)}
              together
            />
          </div>
        </PanelGroup>
      )}
      {app.folders && (
        <PanelGroup label="Folders">
          <p className="m-0 text-meta text-ink-2">
            Atlas also reads these folders on its own, one file at a time, to learn who people are
            and how they're connected. It keeps what it learns, never the files.
          </p>
          <ul aria-label="Folders Atlas reads" className={PANEL_BOX}>
            {app.folders.map((folder) => (
              <li
                key={folder.folder}
                className="flex items-center justify-between gap-3 px-4 py-3 text-meta"
              >
                <span>{FOLDER_NAMES[folder.folder]}</span>
                <Switch
                  on={folder.on}
                  disabled={busy}
                  onFlip={() => change(() => mac.switchFolder(folder.folder, !folder.on))}
                  label={`Read ${FOLDER_NAMES[folder.folder]}`}
                />
              </li>
            ))}
          </ul>
        </PanelGroup>
      )}
      {app.connector === "mac_commands" && state !== "off" && <ExecutionSetting />}
      <PanelGroup label="What Atlas reads">
        <FactRows rows={facts} />
      </PanelGroup>
      <Problem text={problem} />
    </ManagePanel>
  );
}

/** The Status and macOS access rows in each state: `working` is what one that's on says, as every
 * connector's drawer says it (`statusOf`); `refused` is what macOS hasn't allowed. */
function rowWords(
  state: MacAppState,
  { working, refused }: { working: string; refused: string },
): { status: string; access: string } {
  switch (state) {
    case "off":
      return { status: "Off", access: "Asked when you turn it on" };
    case "kept":
      return { status: "Waiting for macOS", access: refused };
    case "on":
      return { status: working, access: "Allowed" };
  }
}

/** What macOS still has to allow (old Atlas ADR-2156: fixed where its gate lives). */
function Allow({ app }: { app: MacConnectorState }) {
  const refused = (app.folders ?? []).filter((f) => f.needsPermission).map((f) => f.folder);
  const needs = MAC_APP_WORDS[app.connector].needs;
  return (
    <p
      role="alert"
      className="m-0 flex items-start gap-1.5 rounded-inset bg-paper p-3 text-meta shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <Icon name="info" size="xs" className="mt-[3px] flex-none" />
      {refused.length
        ? `Your Mac doesn't let Atlas into ${folderNames(refused)} yet. ${needs}`
        : needs}
    </p>
  );
}
