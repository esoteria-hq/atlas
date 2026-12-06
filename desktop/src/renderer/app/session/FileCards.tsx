// The cards for the files an answer names on MEDIA: lines (Hermes's PreviewAttachment): each
// shows its kind, name and size (a deck's storyboard, its plan, says "Plan" first), whether it is
// unfinished (its checks failed or couldn't run),
// Open preview (Hide while it is in the side pane) and Download,
// and a Drive file Open in {app} too (DriveFileKey.tsx), which opens it in the rep's browser (never
// Save to Drive), or, once the rep removed it from their drive, a line that says so;
// a picture shows small above the same line, and opens large in the middle of the window.
// A path no published file came from says the file isn't available; a path on the user's Mac that
// no published file came from is a Mac file card (MacFileCards.tsx). Cards from one answer line up at the widest card's width.
// A path Atlas published more than once is, in each answer, the version that answer sent.
import { createContext, use, useEffect, useRef, useState } from "react";
import type { CodingJobComputer } from "../../../contract/generated";
import { useCodingJobCards } from "../../api/coding-jobs";
import {
  type CardsAnswer,
  namedFile,
  type SessionFile,
  useHomeProjects,
  useSessionFiles,
} from "../../api/session-files";
import { useSources } from "../../api/sources";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { fileItem } from "../../store/side-pane";
import { downloadFile, downloadWords, isCanvas } from "../files/download";
import { DriveFileKey } from "../files/DriveFileKey";
import { useCanvasAhead } from "../files/kept-canvas-frames";
import { useLocalSource } from "../files/MediaPreview";
import { PictureViewer, type ViewedPicture } from "../files/PictureViewer";
import { isWebPage } from "../files/SealedPage";
import { viewedPicture } from "../files/viewed-pictures";
import { fileWord, sizeOf } from "../files/file-words";
import { codingJobOf, isMacPath, MacFileCard } from "./MacFileCards";
import { usePaneToggle, useSessionId } from "../side-pane/pane-toggle";

export { useSessionId };

/** The answer the cards below it stand in; none outside an answer, where a path's card is its
 * newest version. */
export const CardsAnswerContext = createContext<CardsAnswer | null>(null);

/** The cards for `paths`, in order, matched to the session's published files by where each was
 * published from (`namedFile`), each the version its answer sent. */
export function FileCards({ paths }: { paths: string[] }) {
  const sessionId = useSessionId();
  const files = useSessionFiles(sessionId);
  const homeProjects = useHomeProjects(sessionId);
  const answer = use(CardsAnswerContext);
  const asked = useRef(new Set<string>());
  // In an answer going now, Atlas may have published a path again just before sending it: the
  // cards wait for the list read since they showed, so none opens the version before.
  const [shownAt] = useState(() => Date.now());
  const stale = !!answer?.going && files.dataUpdatedAt < shownAt;
  const known = (path: string) => namedFile(files.data ?? [], path, answer);
  const found = (path: string) => (stale ? undefined : known(path));
  // A path a published file came from is the cloud computer's, even a `~/` path outside the home
  // folder's own folders; so is one in an old Project's moved folder (`~/Acme (1)/`), published or
  // not; any other path the Mac's tools spell is the Mac's. Until the list (with the moved
  // Projects) arrives, a `~/` path waits rather than asking the Mac and then flipping.
  const listed = (files.data !== undefined && !stale) || sessionId === null;
  const onTheMac = (path: string) =>
    (listed || !path.startsWith("~/")) && isMacPath(path, homeProjects) && !known(path);
  const jobs = useCodingJobCards(sessionId).cards;
  // A coding job's file is on the computer its card names; one this chat doesn't know of may be
  // on a Linux computer, so it names none. Any other file is on a Mac.
  const computerOf = (path: string): CodingJobComputer => {
    const job = codingJobOf(path);
    if (job === null) return "Mac";
    return jobs.find((card) => card.id === job)?.computer ?? "computer";
  };
  const missing = paths.filter((path) => !known(path) && !path.startsWith("/Volumes/"));
  // A file published just before its line streamed in, or again just before it was sent: read the
  // list again once for it.
  useEffect(() => {
    const unasked = (stale ? paths : missing).filter((path) => !asked.current.has(path));
    if (files.isFetching || files.data === undefined || unasked.length === 0) return;
    for (const path of unasked) asked.current.add(path);
    void files.refetch();
  }, [stale, paths, missing, files]);
  return (
    <div className="grid w-fit max-w-full gap-2">
      {paths.map((path) => {
        if (onTheMac(path)) {
          return (
            <MacFileCard
              key={path}
              path={path}
              computer={computerOf(path)}
              card={CARD}
              tile={(icon) => <Tile icon={icon} />}
            />
          );
        }
        const file = found(path);
        return file ? (
          <ShownFile key={path} file={file} />
        ) : (
          <MissingCard key={path} path={path} waiting={files.isFetching || !files.data || stale} />
        );
      })}
    </div>
  );
}

/** The cards for files listed here by their published record, such as the files an answer made
 * without naming them. */
export function SessionFileCards({ files }: { files: SessionFile[] }) {
  return (
    <div className="grid w-fit max-w-full gap-2">
      {files.map((file) => (
        <ShownFile key={file.id} file={file} />
      ))}
    </div>
  );
}

/** A picture shows small in the answer; any other file is a card. */
function ShownFile({ file }: { file: SessionFile }) {
  return file.kind === "image" ? <Picture file={file} /> : <FileCard file={file} />;
}

/** A picture: small, above the line every file card has; a press on either opens it large in the
 * middle of the window (PictureViewer.tsx), with ‹ › to the chat's other pictures. */
function Picture({ file }: { file: SessionFile }) {
  const { attach } = useLocalSource(file.id, file.mediaType);
  const sources = useSources();
  const sessionFiles = useSessionFiles(useSessionId()).data ?? [];
  const [viewing, setViewing] = useState<number | null>(null);
  const shown = sessionFiles.some((each) => each.id === file.id) ? sessionFiles : [file];
  const chatPictures = shown.filter((each) => each.kind === "image");
  const pictures: ViewedPicture[] = chatPictures.map((each) => viewedPicture(sources, each));
  const open = () =>
    setViewing(
      Math.max(
        0,
        chatPictures.findIndex((each) => each.id === file.id),
      ),
    );
  return (
    <div
      role="group"
      aria-label={file.name}
      className="flex w-fit max-w-full min-w-[min(100%,300px)] flex-col gap-2 rounded-paper bg-paper-2 p-2 shadow-[inset_0_0_0_1px_var(--color-hair)]"
    >
      <button
        data-raw="tile"
        type="button"
        aria-label={`Open ${file.name}`}
        onClick={open}
        className="block w-full overflow-hidden rounded-[10px] bg-well"
      >
        <img
          ref={attach}
          alt={file.name}
          className="mx-auto block max-h-[240px] min-h-16 max-w-full min-w-24 object-contain"
        />
      </button>
      <FileLine file={file} icon="camera" open={false} toggle={open} opens="View" />
      {viewing !== null && (
        <PictureViewer pictures={pictures} at={viewing} onClose={() => setViewing(null)} />
      )}
    </div>
  );
}

export const CARD =
  "flex min-w-[min(100%,300px)] items-center gap-3 rounded-paper bg-paper-2 p-2 shadow-[inset_0_0_0_1px_var(--color-hair)]";

function FileCard({ file }: { file: SessionFile }) {
  const { open, toggle } = usePaneToggle(fileItem(file));
  // A Canvas is drawn ahead, so Open preview shows it at once.
  const drawNow = useCanvasAhead(isCanvas(file) ? file : null);
  return (
    <div
      role="group"
      aria-label={file.name}
      className={CARD}
      onPointerEnter={drawNow}
      onFocus={drawNow}
    >
      <FileLine file={file} icon={iconOf(file)} open={open} toggle={toggle} />
    </div>
  );
}

/** What a card says of a file that isn't finished
 * (docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md). */
const UNFINISHED = {
  failed: "Unfinished: its checks failed",
  not_run: "Unfinished: not checked",
} as const;

/** A file's tile, name, kind and size, whether it is unfinished, Open preview (Hide while it
 * shows) and Download; no Share in a chat (developer, 2026-11-04: the Documents page shares). */
function FileLine({
  file,
  icon,
  open,
  toggle,
  opens = "Open preview",
}: {
  file: SessionFile;
  icon: IconName;
  open: boolean;
  toggle: () => void;
  /** What the key that opens it says. */
  opens?: string;
}) {
  const sources = useSources();
  const [saving, setSaving] = useState(false);
  const downloading = downloadWords(file);
  const download = async () => {
    setSaving(true);
    await downloadFile(sources, file);
    setSaving(false);
  };
  return (
    <div className="flex min-w-0 flex-1 items-center gap-3">
      <Tile icon={icon} />
      <span className="mr-3.5 flex min-w-0 flex-1 flex-col">
        <b className="truncate text-meta font-medium">{file.name}</b>
        <span className="truncate text-faint text-ink-3">
          {[file.plan && "Plan", fileWord(file.name), sizeOf(file.bytes)]
            .filter(Boolean)
            .join(" · ")}
        </span>
        {file.unfinished && (
          // Checks that failed are a make that did not go; not checked is a state, in ink.
          <span
            className={cn(
              "truncate text-faint",
              file.unfinished === "failed" ? "text-warn" : "text-ink",
            )}
          >
            {UNFINISHED[file.unfinished]}
          </span>
        )}
      </span>
      <Button variant="quiet" size="sm" className="flex-none" onClick={toggle}>
        {open ? "Hide" : opens}
      </Button>
      {file.driveFile && <DriveFileKey driveFile={file.driveFile} removed={file.driveRemoved} />}
      {downloading && (
        <Button
          variant="ghost"
          size="icon-sm"
          className="flex-none"
          aria-label={isCanvas(file) ? `Download ${file.name} as a PDF` : `Download ${file.name}`}
          title={isCanvas(file) ? `Download ${file.name} as a PDF` : `Download ${file.name}`}
          disabled={saving}
          onClick={() => void download()}
        >
          <Icon name="download" size="s" />
        </Button>
      )}
    </div>
  );
}

function MissingCard({ path, waiting }: { path: string; waiting: boolean }) {
  const name = path.split("/").pop() || path;
  return (
    <div role="group" aria-label={name} className={CARD}>
      <Tile icon="file" />
      <span className="mr-3.5 flex min-w-0 flex-1 flex-col">
        <b className="truncate text-meta font-medium">{name}</b>
        <span className="truncate text-faint text-ink-3">
          {waiting ? "Opening the file" : "This file isn't available"}
        </span>
      </span>
    </div>
  );
}

/** A file an Atlas card's work made, as a chat's file card shows it, outside any chat: Open shows
 * it where `onOpen` takes it (What Atlas did), and a picture's View opens it large. */
export function WorkFileCard({ file, onOpen }: { file: SessionFile; onOpen: () => void }) {
  return (
    <div role="group" aria-label={file.name} className={CARD}>
      <FileLine
        file={file}
        icon={iconOf(file)}
        open={false}
        toggle={onOpen}
        opens={file.kind === "image" ? "View" : "Open"}
      />
    </div>
  );
}

export function Tile({ icon }: { icon: IconName }) {
  return (
    <span className="grid size-11 flex-none place-items-center rounded-[10px] bg-well text-ink-2">
      <Icon name={icon} size="s" />
    </span>
  );
}

function iconOf(file: SessionFile): IconName {
  if (isWebPage(file)) return "globe";
  if (/\.(xlsx?|csv|tsv|ods)$/i.test(file.name)) return "grid";
  if (file.kind === "image") return "camera";
  if (file.kind === "video") return "play";
  if (file.kind === "other") return "file";
  return "doc";
}
