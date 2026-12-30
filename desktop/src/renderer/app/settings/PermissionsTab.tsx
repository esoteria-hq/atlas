// Settings › This Mac: everything macOS lets Atlas do here, its permissions and its apps.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import type { GrantKey, MacConnector, MacConnectorState } from "../../../preload/bridge";
import { MAC_APPS_KEY } from "../../api/local-connectors";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { dictateKeyName } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { SettingsFrame } from "./SettingsFrame";
import { Group, ROWS, TWO } from "./settings-parts";
import {
  askWord,
  type GrantChecklist,
  type GrantRow,
  rowsFor,
  shownRows,
  stuckSwitch,
  useGrantChecklist,
} from "../onboarding";

const SAYS: Readonly<Record<GrantKey, () => string>> = {
  mic: () => "Hears you when you dictate, talk to Atlas or record a meeting.",
  accessibility: () =>
    "Writes Atlas's drafts where your cursor is, and reads the words in the window you're using.",
  input_monitoring: () => `Notices when you press ${dictateKeyName()} in any app.`,
  screen_recording: () => "Sees the window you're in when you talk to Atlas.",
  meeting_audio: () => "Hears the other people on a call you record.",
  browser_calls: () => "Notices calls in your browser, so Atlas can offer to record them.",
  folders: () => "Lets Atlas find a file in the folders Files reads, like Desktop and Documents.",
  full_disk_access: () => "Lets Atlas read your texts and look things up in your other apps.",
};

const APPS: readonly {
  connector: MacConnector;
  icon: IconName;
  anchor: string;
  title: string;
  says: string;
}[] = [
  {
    connector: "mac_contacts",
    icon: "people",
    anchor: "permission-contacts",
    title: "Contacts",
    says: "Finds people in your Mac's Contacts, and puts names on your texts.",
  },
  {
    connector: "apple_notes",
    icon: "doc",
    anchor: "permission-notes",
    title: "Notes",
    says: "Reads your notes and adds new ones.",
  },
  {
    connector: "apple_mail",
    icon: "mail",
    anchor: "permission-mail",
    title: "Mail",
    says: "Reads your Mail and saves drafts there.",
  },
  {
    connector: "imessage",
    icon: "chat",
    anchor: "permission-messages",
    title: "Messages",
    says: "Sends the texts you approve.",
  },
];

const COULD_NOT = "Atlas couldn't change that on this Mac. Try again.";

export function PermissionsTab() {
  const checklist = useGrantChecklist();
  const rows = shownRows(rowsFor(false), checklist.states);
  return (
    <SettingsFrame tab="permissions">
      <Group title="Permissions">
        <ul className={cn(ROWS, TWO)} aria-label="Permissions">
          {rows.map((row) => (
            <GrantRowHere key={row.key} row={row} checklist={checklist} />
          ))}
        </ul>
      </Group>
      <AppRows />
    </SettingsFrame>
  );
}

/** One thing macOS lets Atlas do: its name, how it stands, and what it is for under both. */
function Permission({
  icon,
  anchor,
  title,
  says,
  children,
}: {
  icon: IconName;
  anchor: string | undefined;
  title: string;
  says: ReactNode;
  children: ReactNode;
}) {
  return (
    <li data-ui-anchor={anchor} className="set-grant">
      <Icon name={icon} className="flex-none text-ink-2" />
      <b className="text-body font-medium text-ink">{title}</b>
      <span className="flex min-h-[30px] items-center gap-2">{children}</span>
      <span data-says="" className="text-faint text-pretty text-ink-3">
        {says}
      </span>
    </li>
  );
}

/** One refused before opens System Settings instead: macOS never asks twice. */
function GrantRowHere({ row, checklist }: { row: GrantRow; checklist: GrantChecklist }) {
  const state = checklist.states?.[row.key];
  const stuck = state !== "granted" && checklist.asked.has(row.key) ? stuckSwitch(row) : null;
  return (
    <Permission
      icon={row.icon}
      anchor={row.anchor}
      title={row.title}
      says={
        <>
          {SAYS[row.key]()}
          {stuck && (
            <span role="status" className="mt-1.5 flex flex-wrap items-center gap-2 text-ink-2">
              {stuck.says}
              {stuck.reopen && (
                <Button
                  size="sm"
                  variant="quiet"
                  aria-label={`Reopen Atlas for ${row.title}`}
                  onClick={() => void window.atlas.grants.reopen()}
                >
                  Reopen Atlas
                </Button>
              )}
            </span>
          )}
        </>
      }
    >
      {state === "granted" ? (
        <Allowed
          title={row.title}
          onChange={() => void window.atlas.grants.openSettings(row.key)}
        />
      ) : state === "denied" ? (
        <Button
          size="sm"
          aria-label={`Turn on: ${row.title}`}
          onClick={() => void window.atlas.grants.openSettings(row.key)}
        >
          Turn on
        </Button>
      ) : (
        state !== undefined && (
          <Button
            size="sm"
            aria-label={`${askWord(row)}: ${row.title}`}
            disabled={checklist.asking !== null}
            onClick={() => void checklist.ask(row.key)}
          >
            {askWord(row)}
          </Button>
        )
      )}
    </Permission>
  );
}

function Allowed({ title, onChange }: { title: string; onChange: () => void }) {
  return (
    <>
      <span title="Allowed" className="grid size-7 place-items-center text-ink">
        <Icon name="check" size="s" />
        <span className="sr-only">Allowed</span>
      </span>
      <Button
        size="sm"
        variant="quiet"
        aria-label={`Change ${title} in System Settings`}
        onClick={onChange}
      >
        Change
      </Button>
    </>
  );
}

function AppRows() {
  const queries = useQueryClient();
  const apps = useQuery({
    queryKey: [...MAC_APPS_KEY, "quietly"],
    queryFn: () => window.atlas.mac.readQuietly(),
  });
  const [busy, setBusy] = useState<MacConnector | null>(null);
  const shown = APPS.filter((app) => apps.data?.some((one) => one.connector === app.connector));
  if (!shown.length) return null;
  const allow = async (connector: MacConnector, state: MacConnectorState | undefined) => {
    // Switched on but refused: macOS asks no more, so System Settings is the way.
    if (state?.on) return window.atlas.mac.openSettings(connector);
    setBusy(connector);
    const now = await attempt(window.atlas.mac.switchOn(connector));
    if (now.ok) {
      queries.setQueryData([...MAC_APPS_KEY, "quietly"], now.value);
      void queries.invalidateQueries({ queryKey: MAC_APPS_KEY, exact: true });
    } else toast(COULD_NOT);
    setBusy(null);
  };
  return (
    <Group title="Apps">
      <ul className={cn(ROWS, TWO)} aria-label="Apps">
        {shown.map(({ connector, icon, anchor, title, says }) => {
          const state = apps.data?.find((one) => one.connector === connector);
          const allowed = state?.on === true && !state.needsPermission;
          return (
            <Permission key={connector} icon={icon} anchor={anchor} title={title} says={says}>
              {allowed ? (
                <Allowed
                  title={title}
                  onChange={() => void window.atlas.mac.openSettings(connector)}
                />
              ) : (
                <Button
                  size="sm"
                  aria-label={`${state?.on ? "Turn on" : "Allow"}: ${title}`}
                  disabled={busy !== null}
                  onClick={() => void allow(connector, state)}
                >
                  {busy === connector ? "Asking" : state?.on ? "Turn on" : "Allow"}
                </Button>
              )}
            </Permission>
          );
        })}
      </ul>
    </Group>
  );
}
