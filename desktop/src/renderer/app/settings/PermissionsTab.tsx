// Settings › This Mac (a Mac's only; its link keeps the tab `permissions`): everything macOS lets
// Atlas do here, in two groups. Permissions: what onboarding asks for (grant-rows.ts), read when
// the tab opens, every few seconds and when the user comes back from System Settings, as
// onboarding reads them. Apps: Contacts, Notes, Mail and Messages, whose Allow switches that app
// on in Connectors, as its own switch there does, so macOS asks there and then. Each row shows
// either its ask (Allow, Turn on) or ✓ Allowed with Change, which opens System Settings: only
// macOS turns a permission off. Opening the tab asks macOS nothing. Open Atlas at login is Voice
// and keys' (Startup).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { GrantKey, MacConnector, MacConnectorState } from "../../../preload/bridge";
import { MAC_APPS_KEY } from "../../api/local-connectors";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { attempt } from "../../lib/attempt";
import { dictateKeyName } from "../../lib/platform";
import { SettingsFrame } from "./SettingsPage";
import { Group, Row, ROWS } from "./settings-parts";
import {
  askWord,
  type GrantChecklist,
  type GrantRow,
  rowsFor,
  shownRows,
  stuckSwitch,
  useGrantChecklist,
} from "../onboarding";

/** Each permission's one line here: what it lets Atlas do, shorter than onboarding's. */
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

/** The apps on this Mac whose permission Atlas asks for when they are switched on. */
const APPS: readonly { connector: MacConnector; anchor: string; title: string; says: string }[] = [
  {
    connector: "mac_contacts",
    anchor: "permission-contacts",
    title: "Contacts",
    says: "Finds people in your Mac's Contacts, and puts names on your texts.",
  },
  {
    connector: "apple_notes",
    anchor: "permission-notes",
    title: "Notes",
    says: "Reads your notes and adds new ones.",
  },
  {
    connector: "apple_mail",
    anchor: "permission-mail",
    title: "Mail",
    says: "Reads your Mail and saves drafts there.",
  },
  {
    connector: "imessage",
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
        <ul className={ROWS} aria-label="Permissions">
          {rows.map((row) => (
            <GrantRowHere key={row.key} row={row} checklist={checklist} />
          ))}
        </ul>
      </Group>
      <AppRows />
    </SettingsFrame>
  );
}

/** One of onboarding's permissions: Allowed with Change, or its ask. One refused before opens
 * System Settings instead, since macOS never asks twice. */
function GrantRowHere({ row, checklist }: { row: GrantRow; checklist: GrantChecklist }) {
  const state = checklist.states?.[row.key];
  const stuck = state !== "granted" && checklist.asked.has(row.key) ? stuckSwitch(row) : null;
  return (
    <Row
      anchor={row.anchor}
      title={row.title}
      sub={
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
    </Row>
  );
}

function Allowed({ title, onChange }: { title: string; onChange: () => void }) {
  return (
    <>
      <Chip tone="ok">
        <Icon name="check" size="xs" />
        Allowed
      </Chip>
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

/** Contacts, Notes, Mail and Messages: allowed once switched on with macOS letting Atlas in. */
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
      <ul className={ROWS} aria-label="Apps">
        {shown.map(({ connector, anchor, title, says }) => {
          const state = apps.data?.find((one) => one.connector === connector);
          const allowed = state?.on === true && !state.needsPermission;
          return (
            <Row key={connector} anchor={anchor} title={title} sub={says}>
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
            </Row>
          );
        })}
      </ul>
    </Group>
  );
}
