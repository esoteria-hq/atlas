// A file's keys in What Atlas did and Documents: Download, Open in its app, or Save to Drive.
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import type { DrivePlace, DriveRefusal, OpenFile } from "../../api/files";
import { sessionFilesKey } from "../../api/session-files";
import { openFileVersionOf, useFilesApi } from "../../api/published-files";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { $sharingNext } from "../../store/sharing";
import { downloadFile, downloadWords, isCanvas } from "./download";
import { DRIVE, DriveFileKey } from "./DriveFileKey";
import { SharePanel } from "./SharePanel";
import { canvasPieceId, openPiece } from "../make";

const MAKER = { google: "Google", microsoft: "Microsoft" } as const;

export const REFUSED: Record<DriveRefusal, string> = {
  no_drive:
    "No Drive or OneDrive is connected, so this file stays with Atlas. Connect one in Connectors.",
  file_missing: "Atlas can't find this file on its computer any more.",
  place_failed: "Atlas couldn't place this file just now. Try again in a moment.",
};

const REFUSED_BY_WHY = new Map<string, string>(Object.entries(REFUSED));

/** What a Drive placement's refusal says, read from the error's message (a `DriveRefusal`). */
export const refusedWords = (error: unknown): string =>
  (error instanceof Error && REFUSED_BY_WHY.get(error.message)) || REFUSED.place_failed;

export function FileKeys({
  file,
  removable = true,
  chatLink = true,
  chat,
}: {
  file: OpenFile;
  removable?: boolean;
  chatLink?: boolean;
  chat?: string | undefined;
}) {
  const filesApi = useFilesApi();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useStore(useReach().$reach) === "offline";
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const showingShares = useStore($sharingNext) === file.id;
  const [placing, setPlacing] = useState(false);
  const [drive, setDrive] = useState<DrivePlace>();
  const driveFile = file.drive?.file ?? null;
  const made = file.madeBy;
  const askSession = chat ?? (made && "askSession" in made ? made.askSession : undefined);
  const canvas = isCanvas(file);
  const downloading = downloadWords(file);
  useEffect(
    () => () => {
      if ($sharingNext.get() === file.id) $sharingNext.set(null);
    },
    [file.id],
  );

  const download = async () => {
    setSaving(true);
    const done = await downloadFile(filesApi, file);
    setSaving(false);
    if (done) setSaved(true);
  };
  const place = async () => {
    setPlacing(true);
    const placed = await attempt(filesApi.saveFileToDrive(file.id));
    if (placed.ok) {
      const where = placed.value;
      setDrive(where);
      toast(`Saved to your ${DRIVE[where.provider]}.`);
      void queries.invalidateQueries({ queryKey: ["file", file.id] });
      if (made && "askSession" in made)
        void queries.invalidateQueries({ queryKey: sessionFilesKey(made.askSession) });
    } else toast(refusedWords(placed.error));
    setPlacing(false);
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {downloading && (
          <Button
            variant="primary"
            size="sm"
            disabled={saving || offline}
            title={offline ? "Atlas hasn't answered yet. Download it when it's back." : undefined}
            onClick={() => void download()}
          >
            <Icon name="download" size="xs" />
            {saved ? "In Downloads" : downloading}
          </Button>
        )}
        {driveFile ? (
          <DriveFileKey driveFile={driveFile} removed={file.drive?.removed} />
        ) : drive ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => window.atlas.links.open(drive.url)}>
              <Icon name="browser" size="xs" />
              Open in {MAKER[drive.provider]}
            </Button>
            <span className="flex items-center gap-1 text-faint text-ink-3">
              <Icon name="check" size="xs" />
              In your {DRIVE[drive.provider]}
            </span>
          </>
        ) : canvas ? null : (
          <Button
            variant="ghost"
            size="sm"
            disabled={offline || placing}
            title={offline ? "Atlas hasn't answered yet. Save to Drive when it's back." : undefined}
            onClick={() => void place()}
          >
            <Icon name="upload" size="xs" />
            {placing ? "Saving to Drive…" : "Save to Drive"}
          </Button>
        )}
        {canvas && (
          <Button
            variant="quiet"
            size="sm"
            onClick={() =>
              openPiece(
                navigator,
                canvasPieceId({ id: file.id, version_of: openFileVersionOf(file) }),
              )
            }
          >
            <Icon name="dashboard" size="xs" />
            Open in Make
          </Button>
        )}
        {file.meta.retained && (
          <Button
            variant="ghost"
            size="sm"
            aria-pressed={showingShares}
            disabled={offline}
            onClick={() => $sharingNext.set(showingShares ? null : file.id)}
          >
            <Icon name="link" size="xs" />
            Share
          </Button>
        )}
        {removable && file.meta.retained && filesApi.deleteFile && (
          <Button
            variant="ghost"
            size="sm"
            disabled={offline}
            onClick={() =>
              void filesApi
                .deleteFile?.(file.id)
                .then(() => {
                  void queries.invalidateQueries({ queryKey: ["trail"] });
                  void queries.invalidateQueries({ queryKey: ["file", file.id] });
                  navigator.go("trail");
                  toast("Removed the published file.");
                })
                .catch(() => toast("Atlas could not remove this file."))
            }
          >
            Remove file
          </Button>
        )}
        {chatLink && askSession && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigator.go("session", { id: askSession })}
          >
            <Icon name="chat" size="xs" />
            Open the chat
          </Button>
        )}
      </div>
      {showingShares && file.meta.retained && <SharePanel file={file} />}
      {offline && !drive && !driveFile && (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="globe" size="xs" />
          Atlas hasn&apos;t answered yet. Save to Drive when it&apos;s back.
        </p>
      )}
    </div>
  );
}
