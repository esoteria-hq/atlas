// The cards for the files an answer names on MEDIA: lines (Hermes's PreviewAttachment).
import { createContext, type ReactNode, use, useEffect, useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import type { CodingJobComputer } from "../../../contract/generated";
import { useChatExtras } from "../../api/chat-extras";
import { useCodingJobCards } from "../../api/coding-jobs";
import {
  type CardsAnswer,
  namedFile,
  type SessionFile,
  useHomeProjects,
  useSessionFiles,
} from "../../api/session-files";
import { useFilesApi } from "../../api/published-files";
import { Icon, type IconName } from "../../components/icon";
import { Plate } from "../../components/plate";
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
import { KIND_MARK, PieceArt } from "../make";
import { BlankPiece, FilePiece, kindOfPiece, PIECE_PX } from "./FilePiece";
import { SideRow } from "./SideRow";
import { codingJobOf, isMacPath, MacFileCard } from "./MacFileCards";
import { useBoxHandles } from "./box-handle";
import { usePaneToggle, useSessionId } from "../side-pane/pane-toggle";

export { useSessionId };

/** The answer the cards below stand in; outside an answer, a path's card is its newest version. */
export const CardsAnswerContext = createContext<CardsAnswer | null>(null);

/** The cards for `paths`, in order, each the version of the file its answer sent. */
export function FileCards({ paths }: { paths: string[] }) {
  const sessionId = useSessionId();
  const files = useSessionFiles(sessionId);
  const homeProjects = useHomeProjects(sessionId);
  const answer = use(CardsAnswerContext);
  const asked = useRef(new Set<string>());
  const [shownAt] = useState(() => Date.now());
  const stale = !!answer?.going && files.dataUpdatedAt < shownAt;
  const known = (path: string) => namedFile(files.data ?? [], path, answer);
  const found = (path: string) => (stale ? undefined : known(path));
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
  useEffect(() => {
    const unasked = (stale ? paths : missing).filter((path) => !asked.current.has(path));
    if (files.isFetching || files.data === undefined || unasked.length === 0) return;
    for (const path of unasked) asked.current.add(path);
    void files.refetch();
  }, [stale, paths, missing, files]);
  const beside = paths.length > 1;
  return (
    <Together beside={beside}>
      {paths.map((path) => {
        if (onTheMac(path)) {
          return (
            <MacFileCard
              key={path}
              path={path}
              computer={computerOf(path)}
              card={CARD}
              tile={(icon) => <Tile icon={icon} />}
              beside={beside}
            />
          );
        }
        const file = found(path);
        return file ? (
          <ShownFile key={path} file={file} beside={beside} />
        ) : (
          <MissingCard
            key={path}
            path={path}
            waiting={files.isFetching || !files.data || stale}
            beside={beside}
          />
        );
      })}
    </Together>
  );
}

export function SessionFileCards({ files }: { files: SessionFile[] }) {
  const beside = files.length > 1;
  return (
    <Together beside={beside}>
      {files.map((file) => (
        <ShownFile key={file.id} file={file} beside={beside} />
      ))}
    </Together>
  );
}

/** One file is a line; several stand side by side, each as its cover. */
function Together({ beside, children }: { beside: boolean; children: ReactNode }) {
  return beside ? (
    <SideRow>{children}</SideRow>
  ) : (
    <div className="grid w-fit max-w-full gap-2">{children}</div>
  );
}

function ShownFile({ file, beside }: { file: SessionFile; beside: boolean }) {
  if (file.kind === "image") return <Picture file={file} beside={beside} />;
  return beside ? <PieceOfFile file={file} /> : <FileCard file={file} />;
}

function Picture({ file, beside }: { file: SessionFile; beside: boolean }) {
  const { attach } = useLocalSource(file.id, file.mediaType);
  const files = useFilesApi();
  const sessionFiles = useSessionFiles(useSessionId()).data ?? [];
  const boxHandles = useBoxHandles();
  const takesFiles = useChatExtras().messageFiles;
  const canMarkup = boxHandles !== null && takesFiles;
  const [viewing, setViewing] = useState<{ at: number; mode: "view" | "markup" } | null>(null);
  const [saving, setSaving] = useState(false);
  const shown = sessionFiles.some((each) => each.id === file.id) ? sessionFiles : [file];
  const chatPictures = shown.filter((each) => each.kind === "image");
  const pictures: ViewedPicture[] = chatPictures.map((each) => viewedPicture(files, each));
  const downloading = downloadWords(file);
  const download = async () => {
    setSaving(true);
    await downloadFile(files, file);
    setSaving(false);
  };
  const open = (mode: "view" | "markup" = "view") =>
    setViewing({
      at: Math.max(
        0,
        chatPictures.findIndex((each) => each.id === file.id),
      ),
      mode,
    });
  return (
    <div
      role="group"
      aria-label={file.name}
      className={cn(
        "group relative w-fit overflow-hidden bg-well shadow-(--shadow-card)",
        beside ? "max-w-[320px] rounded-[14px]" : "max-w-[min(100%,420px)] rounded-[10px]",
      )}
    >
      <button
        data-raw="tile"
        type="button"
        aria-label={`Open ${file.name}`}
        onClick={() => open("view")}
        className="block w-full overflow-hidden bg-well"
      >
        <img
          ref={attach}
          alt={file.name}
          draggable={!beside}
          className={cn(
            "block max-w-full min-w-24",
            beside ? "h-[156px] object-cover" : "max-h-[280px] min-h-16 object-contain",
          )}
        />
      </button>
      <div className="absolute top-2 right-2 flex items-center gap-1.5 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
        <Button variant="quiet" size="sm" onClick={() => open("view")}>
          View
        </Button>
        {canMarkup && (
          <Button variant="quiet" size="sm" onClick={() => open("markup")}>
            <Icon name="pen" size="xs" />
            Mark up
          </Button>
        )}
        {file.driveFile && <DriveFileKey driveFile={file.driveFile} removed={file.driveRemoved} />}
        {downloading && (
          <Button
            variant="quiet"
            size="icon-sm"
            aria-label={`Download ${file.name}`}
            title={`Download ${file.name}`}
            disabled={saving}
            onClick={() => void download()}
          >
            <Icon name="download" size="s" />
          </Button>
        )}
      </div>
      {file.unfinished && (
        <UnfinishedLine unfinished={file.unfinished} className="block bg-paper-2 px-3 py-1.5" />
      )}
      {viewing !== null && (
        <PictureViewer
          pictures={pictures}
          at={viewing.at}
          initialMode={viewing.mode}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

export const CARD =
  "flex min-w-[min(100%,300px)] items-center gap-3 rounded-[14px] bg-paper-2 px-3 py-2.5 shadow-(--shadow-card)";

function FileCard({ file }: { file: SessionFile }) {
  const { open, toggle } = usePaneToggle(fileItem(file));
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

/** The file among others: its cover opens it beside the chat. */
function PieceOfFile({ file }: { file: SessionFile }) {
  const { open, toggle } = usePaneToggle(fileItem(file));
  const drawNow = useCanvasAhead(isCanvas(file) ? file : null);
  return (
    <FilePiece
      name={file.name}
      cover={
        <PieceArt
          source={{ as: "file", kind: kindOfPiece(file), versions: [viewOf(file)] }}
          icon={KIND_MARK[kindOfPiece(file)]}
          word={fileWord(file.name)}
          height={PIECE_PX}
        />
      }
      said={saidOf(file)}
      more={file.unfinished && <UnfinishedLine unfinished={file.unfinished} />}
      open={{ word: open ? "Hide" : "Open preview", on: open, run: toggle }}
      onAhead={drawNow}
      keys={<FileKeys file={file} small />}
    />
  );
}

/** The file as the engine lists it, from what its chat knows of it. */
const viewOf = (file: SessionFile): ArtifactView => ({
  id: file.id,
  task_id: "",
  session_id: "",
  reply_id: null,
  name: file.name,
  kind: file.kind === "audio" ? "other" : file.kind,
  media_type: file.mediaType,
  size: file.bytes,
  digest: "",
  created_at: file.madeAt,
});

const saidOf = (file: SessionFile) =>
  [file.plan && "Plan", fileWord(file.name), sizeOf(file.bytes)].filter(Boolean).join(" · ");

/** An unfinished file's words (docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md). */
const UNFINISHED = {
  failed: "Unfinished: its checks failed",
  not_run: "Unfinished: not checked",
} as const;

function UnfinishedLine({
  unfinished,
  className,
}: {
  unfinished: keyof typeof UNFINISHED;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "truncate text-faint",
        unfinished === "failed" ? "text-warn" : "text-ink",
        className,
      )}
    >
      {UNFINISHED[unfinished]}
    </span>
  );
}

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
  opens?: string;
}) {
  return (
    <div className="flex min-w-0 flex-1 items-center gap-3">
      <Tile icon={icon} />
      <span className="mr-3.5 flex min-w-0 flex-1 flex-col">
        <b className="truncate text-meta font-medium">{file.name}</b>
        <span className="truncate text-faint text-ink-3">{saidOf(file)}</span>
        {file.unfinished && <UnfinishedLine unfinished={file.unfinished} />}
      </span>
      <Button variant="quiet" size="sm" className="flex-none" onClick={toggle}>
        {open ? "Hide" : opens}
      </Button>
      <FileKeys file={file} />
    </div>
  );
}

/** Its place in the user's Drive, and a copy of it. */
function FileKeys({ file, small = false }: { file: SessionFile; small?: boolean }) {
  const files = useFilesApi();
  const [saving, setSaving] = useState(false);
  const downloading = downloadWords(file);
  const download = async () => {
    setSaving(true);
    await downloadFile(files, file);
    setSaving(false);
  };
  return (
    <>
      {file.driveFile && <DriveFileKey driveFile={file.driveFile} removed={file.driveRemoved} />}
      {downloading && (
        <Button
          variant="ghost"
          size={small ? "icon-xs" : "icon-sm"}
          className="flex-none"
          aria-label={isCanvas(file) ? `Download ${file.name} as a PDF` : `Download ${file.name}`}
          title={isCanvas(file) ? `Download ${file.name} as a PDF` : `Download ${file.name}`}
          disabled={saving}
          onClick={() => void download()}
        >
          <Icon name="download" size={small ? "xs" : "s"} />
        </Button>
      )}
    </>
  );
}

function MissingCard({
  path,
  waiting,
  beside,
}: {
  path: string;
  waiting: boolean;
  beside: boolean;
}) {
  const name = path.split("/").pop() || path;
  const said = waiting ? "Opening the file" : "This file isn't available";
  if (beside)
    return (
      <FilePiece
        name={name}
        cover={<BlankPiece kind={kindOfPiece({ kind: "office", name })} name={name} />}
        said={said}
        waiting={waiting}
      />
    );
  return (
    <div role="group" aria-label={name} aria-busy={waiting || undefined} className={CARD}>
      <Tile icon="file" />
      <span className="mr-3.5 flex min-w-0 flex-1 flex-col">
        <b className="truncate text-meta font-medium">{name}</b>
        <span className="truncate text-faint text-ink-3">{said}</span>
      </span>
    </div>
  );
}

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
  return <Plate icon={icon} size="m" />;
}

function iconOf(file: SessionFile): IconName {
  if (isWebPage(file)) return "globe";
  if (/\.(xlsx?|csv|tsv|ods)$/i.test(file.name)) return "sheet";
  if (file.kind === "image") return "camera";
  if (file.kind === "video") return "play";
  if (file.kind === "other") return "file";
  return "doc";
}
