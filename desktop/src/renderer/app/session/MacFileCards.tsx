// A file or folder on the user's Mac that Atlas named on a MEDIA: line (`/Volumes/…`, or `~/…`
// outside the cloud computer's home folder's own folders, `lib/cloud-path.ts`, that no published
// file came from): a card with its
// name and folder (a coding job's file's place in the job's repository, never the job's folder),
// View for a picture (large in the middle of the window, PictureViewer.tsx), Open
// preview for another file the side pane can draw (a PDF, a video, words), Open (in its own app)
// and Show in Finder, carried out by this Mac's main. A file
// that isn't on this computer (it is on another Mac, or gone) says so. At the website it is read
// from the Mac that has it, through the engine (`sources.macFiles`): Open preview and Download,
// never Open or Show in Finder, and a Mac out of reach says so; a Linux coding job's file is read
// from its computer and named as on it, in its job's card and in an answer alike. On Linux main
// reaches only what a coding job there saved (`main/coding-jobs/saved-files.ts`), and no word
// names a Mac.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { CodingJobComputer, FilesOpenParams } from "../../../contract/generated";
import type { MacFileHere } from "../../../preload/bridge";
import { MOST_PREVIEWED, macFileId, previewOf } from "../../api/mac-file-sources";
import { useSources } from "../../api/sources";
import { type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { inHomeFolder } from "../../lib/cloud-path";
import { deviceWord, onLinux, onMac } from "../../lib/platform";
import { sizeOf } from "../files/file-words";
import { PictureViewer } from "../files/PictureViewer";
import { usePaneToggle } from "../side-pane/pane-toggle";

/** A path on the user's Mac as Atlas's Mac file tools spell it, not the cloud computer's: a `~/`
 * path into one of the home folder's own folders, or into a folder one of `projects` moved to, is
 * the cloud computer's (`media_lines.is_mac_path`). */
export const isMacPath = (path: string, projects?: ReadonlySet<string>): boolean =>
  (path.startsWith("~/") && !inHomeFolder(path, projects)) || path.startsWith("/Volumes/");

/** A coding job's folder on the Mac (`~/Atlas/coding-jobs/<job id>`), its repository `repo` in it
 * (engine's `coding_on_the_mac`), and the rest of a path after them. */
const JOB_FOLDER = /(?:^|\/)coding-jobs(?:\/job-[0-9a-f]+(?:\/repo)?)?(?=\/|$)/i;

/** The coding job whose folder has `path`, by its id; null for a file in none. */
export const codingJobOf = (path: string): string | null =>
  /(?:^|\/)coding-jobs\/(job-[0-9a-f]+)(?=\/|$)/i.exec(path)?.[1] ?? null;

/** The folder a tile shows: a coding job's file's place in its repository ("" at its top), since
 * the job's folder means nothing to the user; any other folder as it is. */
function shownFolder(folder: string): string {
  const found = JOB_FOLDER.exec(folder);
  return found ? folder.slice(found.index + found[0].length).replace(/^\//, "") : folder;
}

export function MacFileCard({
  path,
  computer = "Mac",
  card,
  tile,
}: {
  path: string;
  /** What the user calls the computer that has it, where the window isn't on it (the website). */
  computer?: CodingJobComputer;
  /** The class every file card in an answer shares. */
  card: string;
  tile: (icon: IconName) => React.ReactNode;
}) {
  const mac = useSources().macFiles;
  const here: MacFileHere | null | undefined = useQuery({
    queryKey: ["mac-file", path],
    queryFn: () => mac.file(path),
  }).data;
  const name = path.split("/").pop() || path;
  const pane = usePaneToggle({ kind: "file", id: macFileId(path), name: here?.name ?? name });
  const previews =
    !!here && here.kind !== "folder" && here.size <= MOST_PREVIEWED && !!previewOf(here.name);
  // A picture opens large in the middle of the window; anything else beside the chat.
  const isPicture = !!here && previewOf(here.name)?.kind === "image";
  const [viewing, setViewing] = useState(false);
  const open = async (how: FilesOpenParams["how"]) => {
    if (!(await window.atlas.mac.openFile(path, how))) toast(`Atlas couldn't open ${name}.`);
  };
  const download = async () => {
    const file = await mac.read(path);
    if (!file || !(await window.atlas.files.saveToDownloads(file.name, file.data)))
      toast(`Atlas couldn't download ${name}.`);
  };
  return (
    <div role="group" aria-label={here?.name ?? name} className={card}>
      {tile(here?.kind === "folder" ? "folder" : "file")}
      <span className="mr-3.5 flex min-w-0 flex-1 flex-col">
        <b className="truncate text-meta font-medium">{here?.name ?? name}</b>
        <span className="truncate text-faint text-ink-3">
          {here === undefined
            ? mac.here
              ? `Looking on this ${deviceWord()}`
              : `Looking on your ${computer}`
            : here === null
              ? mac.here
                ? onLinux()
                  ? "Not on this computer"
                  : "Not on this computer: it's on the Mac Atlas found it on"
                : `Your ${computer} isn't reachable right now: it may be asleep, or Atlas isn't running on it`
              : [shownFolder(here.folder), here.kind === "folder" ? "" : sizeOf(here.size)]
                  .filter(Boolean)
                  .join(" · ")}
        </span>
      </span>
      {here ? (
        <>
          {previews &&
            (isPicture ? (
              <Button
                variant="quiet"
                size="sm"
                className="flex-none"
                onClick={() => setViewing(true)}
              >
                View
              </Button>
            ) : (
              <Button variant="quiet" size="sm" className="flex-none" onClick={pane.toggle}>
                {pane.open ? "Hide" : "Open preview"}
              </Button>
            ))}
          {mac.here ? (
            <>
              <Button
                variant={previews ? "ghost" : "quiet"}
                size="sm"
                className="flex-none"
                onClick={() => void open("app")}
              >
                Open
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="flex-none"
                onClick={() => void open("finder")}
              >
                {onMac() ? "Show in Finder" : "Show in folder"}
              </Button>
            </>
          ) : (
            here.kind !== "folder" &&
            here.size <= MOST_PREVIEWED && (
              <Button
                variant={previews ? "ghost" : "quiet"}
                size="sm"
                className="flex-none"
                onClick={() => void download()}
              >
                Download
              </Button>
            )
          )}
        </>
      ) : null}
      {viewing && here && (
        <PictureViewer
          pictures={[
            {
              key: `mac:${path}`,
              name: here.name,
              mediaType: previewOf(here.name)?.mediaType ?? "image/*",
              read: async () => {
                const file = await mac.read(path);
                if (!file) throw new Error(`This picture isn't on your ${computer} any more.`);
                return file.data;
              },
            },
          ]}
          at={0}
          onClose={() => setViewing(false)}
        />
      )}
    </div>
  );
}
