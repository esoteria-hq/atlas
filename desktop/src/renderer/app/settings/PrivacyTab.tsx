// Settings' Privacy: Your data, Export everything and Forget everything, Esoteria's privacy policy,
// how to delete your data and its website, then the Glances switch.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SettingsTabs.tsx `PrivacyTab`.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { RPC_ERROR_CODES } from "../../../contract/generated";
import { EngineError, NotSentError, failureWords } from "../../../shared/engine-client";
import { ForgetNotAsked, useSettings } from "../../api/settings";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { DELETE_YOUR_DATA, ESOTERIA_HOME, PRIVACY_POLICY } from "../../lib/esoteria-links";
import { dayKeyOf } from "../../lib/time";
import { useOffline } from "../../store/reach";
import { useChatStores } from "../session";
import { useNavigator } from "../../store/nav";
import { MacPermissions } from "./MacPermissions";
import { SettingsFrame } from "./SettingsFrame";
import { Confirm, Group, NOT_ANSWERED, OffNote, Row, ROWS } from "./settings-parts";

export function PrivacyTab() {
  const doors = useSettings().data?.exports === true;
  const navigator = useNavigator();
  return (
    <SettingsFrame tab="privacy">
      <Group title="Your data">
        <ul className={ROWS}>
          <Row anchor="what-atlas-knows" title="What Atlas knows">
            <Button size="sm" variant="quiet" onClick={() => navigator.go("memory")}>
              Open
            </Button>
          </Row>
          <Row anchor="what-atlas-did" title="What Atlas did">
            <Button size="sm" variant="quiet" onClick={() => navigator.go("trail")}>
              Open
            </Button>
          </Row>
          {doors && <DataDoors />}
        </ul>
      </Group>
      <Group title="Esoteria">
        <ul className={ROWS}>
          <Row
            anchor="privacy-policy"
            label="Privacy policy"
            title="Privacy policy"
            sub="How Esoteria handles your data."
          >
            <Button
              size="sm"
              variant="quiet"
              onClick={() => window.atlas.links.open(PRIVACY_POLICY)}
            >
              Open
            </Button>
          </Row>
          <Row
            anchor="delete-your-data"
            label="Delete your data"
            title="Delete your data"
            sub="Disconnect an app and delete what Atlas read, forget everything, or remove Atlas."
          >
            <Button
              size="sm"
              variant="quiet"
              onClick={() => window.atlas.links.open(DELETE_YOUR_DATA)}
            >
              Open
            </Button>
          </Row>
          <Row anchor="esoteria-website" label="Website" title="Website" sub="esoteria.ai">
            <Button
              size="sm"
              variant="quiet"
              onClick={() => window.atlas.links.open(ESOTERIA_HOME)}
            >
              Open
            </Button>
          </Row>
        </ul>
      </Group>
      <MacPermissions />
    </SettingsFrame>
  );
}

function DataDoors() {
  const offline = useOffline();
  const [asking, setAsking] = useState(false);
  const { busy, left, exportAll, forgetAll, keep } = useExportAndForget(() => setAsking(false));
  return (
    <Row
      title="Export or forget everything"
      sub={
        offline
          ? `${NOT_ANSWERED} Exporting and forgetting wait until it's back.`
          : "A copy of every chat and what Atlas knows goes to your Downloads. Forgetting deletes them and your Rolodex for good."
      }
    >
      <span className="flex flex-wrap gap-2">
        <Button
          size="sm"
          data-ui-anchor="export"
          disabled={offline || busy !== null}
          onClick={() => void exportAll()}
        >
          {busy === "export" ? "Exporting" : "Export everything"}
        </Button>
        <Button
          size="sm"
          variant="deny"
          data-ui-anchor="forget"
          disabled={offline || busy !== null}
          onClick={() => setAsking(true)}
        >
          Forget everything
        </Button>
      </span>
      {asking && (
        <Confirm
          title="Forget everything?"
          keep="Keep everything"
          go="Forget everything"
          going="Forgetting"
          busy={busy !== null}
          offline={offline}
          onKeep={() => {
            keep();
            setAsking(false);
          }}
          onGo={() => void forgetAll()}
        >
          <p className="m-0 text-body">
            Atlas deletes every chat you've had with it, what it knows about you and your Rolodex,
            now. This can't be undone.
          </p>
          <p className="m-0 text-faint text-ink-3">
            People who asked not to be written to, or you left out, stay Left out by their address
            alone, so Atlas never writes to them. Your mail, calendar, files, meeting write-ups and
            connected tools are untouched. Export first if you want a copy.
          </p>
          {left && (
            <p role="alert" className="m-0 text-body">
              {left}
            </p>
          )}
          {offline && <OffNote waits="Forgetting waits" />}
        </Confirm>
      )}
    </Row>
  );
}

async function downloadExport(exportData: () => Promise<Uint8Array>, name: string) {
  const bytes = await exportData().catch(() => null);
  if (!bytes) toast("Atlas could not build the export. Nothing was downloaded.");
  else if (!(await window.atlas.files.saveToDownloads(name, bytes)))
    toast(`Atlas built the export but couldn't save ${name} to your Downloads.`);
  else toast(`Downloaded ${name}: every chat and what Atlas knows.`);
}

function useExportAndForget(forgotten: () => void) {
  const sources = useSources();
  const queries = useQueryClient();
  const { sessions } = useChatStores();
  const [busy, setBusy] = useState<"export" | "forget" | null>(null);
  const [left, setLeft] = useState<string | null>(null);
  const exportAll = async () => {
    setBusy("export");
    const name = `atlas-export-${dayKeyOf(new Date())}.json`;
    const done = await attempt(downloadExport(() => sources.exportData(), name));
    setBusy(null);
    if (!done.ok) throw done.error;
  };
  const forgetAll = async () => {
    setBusy("forget");
    setLeft(null);
    const done = await attempt(
      sources.forgetEverything().then((r) => {
        forgotten();
        void queries.invalidateQueries();
        sessions.refresh();
        const kept = r.kept_left_out;
        toast(
          `Forgotten: ${r.sessions.toLocaleString("en-US")} ${r.sessions === 1 ? "chat" : "chats"}${r.memory ? " and what Atlas knew" : ""}.` +
            (kept > 0
              ? ` Atlas kept ${kept.toLocaleString("en-US")} ${kept === 1 ? "person" : "people"} Left out by their address alone, so it never writes to them.`
              : ""),
        );
      }),
    );
    if (!done.ok) setLeft(notForgotten(done.error));
    setBusy(null);
  };
  return { busy, left, exportAll, forgetAll, keep: () => setLeft(null) };
}

/**
 * A Forget everything that didn't answer, said in its dialog, which stays open; pressing again
 * finishes it (docs/adr/2026-11-09-one-request-key-per-user-intent.md).
 */
function notForgotten(error: unknown): string {
  if (error instanceof NotSentError || error instanceof ForgetNotAsked) return NOTHING_DELETED;
  if (!(error instanceof EngineError)) return PARTLY;
  switch (error.code) {
    case RPC_ERROR_CODES.NOTHING_CHANGED:
      return `${error.message} Nothing was deleted.`;
    case RPC_ERROR_CODES.INVALID_PARAMS:
      return NOTHING_DELETED;
    case RPC_ERROR_CODES.OUTCOME_UNKNOWN:
      return PARTLY;
    case RPC_ERROR_CODES.NOT_FINISHED:
      return error.message;
    case null:
      return "Lost the connection to Atlas while it was forgetting, so some or all of it may be gone. Press Forget everything again to finish.";
    default:
      return failureWords(error, PARTLY);
  }
}

const NOTHING_DELETED = "Atlas could not forget that. Nothing was deleted.";
const PARTLY =
  "Atlas stopped partway through forgetting, so some or all of it may be gone. Press Forget everything again to finish.";
