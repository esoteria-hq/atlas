// A file's keys in What Atlas did and Documents (old Atlas apps/desktop/src/renderer/views/atlas/
// TrailPaper.tsx `FileView`): Download saves it to the rep's Downloads; a Drive file opens in its
// app (DriveFileKey.tsx); any other file's Save to Drive places it in their Drive or OneDrive (a
// spreadsheet, document or deck as a Drive file), after which it opens there; a file made for an
// ask opens that ask. Saving to Drive waits while Atlas can't be reached.
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import type { DrivePlace, DriveRefusal, OpenFile } from "../../api/files";
import { sessionFilesKey } from "../../api/session-files";
import { useSources } from "../../api/sources";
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

const MAKER = { google: "Google", microsoft: "Microsoft" } as const;

/** What a refused Save to Drive says. */
export const REFUSED: Record<DriveRefusal, string> = {
  no_drive:
    "No Drive or OneDrive is connected, so this file stays with Atlas. Connect one in Connectors.",
  file_missing: "Atlas can't find this file on its computer any more.",
  place_failed: "Atlas couldn't place this file just now. Try again in a moment.",
};

const REFUSED_BY_WHY = new Map<string, string>(Object.entries(REFUSED));

/** What a Drive placement's refusal says, its `DriveRefusal` the error's message. */
export const refusedWords = (error: unknown): string =>
  (error instanceof Error && REFUSED_BY_WHY.get(error.message)) || REFUSED.place_failed;

/** `removable`: Remove file is offered (the Trail and the side pane); Documents, whose documents
 * leave only by time, turns it off. `chatLink`: Open the chat for a file made for an ask; a
 * routine's report opens its routine instead. `chat`: the chat it opens, when not the session
 * that made the file (a Subagent's file opens the chat the Subagent worked for). */
export function FileKeys({
  file,
  removable = true,
  chatLink = true,
  chat,
}: {
  file: OpenFile;
  removable?: boolean;
  chatLink?: boolean;
  chat?: string;
}) {
  const sources = useSources();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useStore(useReach().$reach) === "offline";
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  // Its Share panel is open, from its own Share key or a chat card's.
  const showingShares = useStore($sharingNext) === file.id;
  const [placing, setPlacing] = useState(false);
  // Where Save to Drive just put a file that isn't a Drive file.
  const [drive, setDrive] = useState<DrivePlace>();
  const driveFile = file.driveFile;
  const made = file.madeBy;
  const askSession = chat ?? (made && "askSession" in made ? made.askSession : undefined);
  // A Canvas downloads as a PDF of the version it shows; it has no Office file for a drive.
  const canvas = isCanvas(file);
  const downloading = downloadWords(file);
  // Asked once: closed and opened again, the file shows its keys alone.
  useEffect(
    () => () => {
      if ($sharingNext.get() === file.id) $sharingNext.set(null);
    },
    [file.id],
  );

  const download = async () => {
    setSaving(true);
    const done = await downloadFile(sources, file);
    setSaving(false);
    if (done) setSaved(true);
  };
  const place = async () => {
    setPlacing(true);
    const placed = await attempt(sources.saveFileToDrive(file.id));
    if (placed.ok) {
      const where = placed.value;
      setDrive(where);
      toast(`Saved to your ${DRIVE[where.provider]}.`);
      // A spreadsheet, document or deck is a Drive file now: its keys read it again.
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
          <DriveFileKey driveFile={driveFile} removed={file.driveRemoved} />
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
        {file.retained && (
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
        {removable && file.retained && sources.deleteFile && (
          <Button
            variant="ghost"
            size="sm"
            disabled={offline}
            onClick={() =>
              void sources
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
      {showingShares && file.retained && <SharePanel fileId={file.id} name={file.name} />}
      {offline && !drive && !driveFile && (
        <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
          <Icon name="globe" size="xs" />
          Atlas hasn&apos;t answered yet. Save to Drive when it&apos;s back.
        </p>
      )}
    </div>
  );
}
