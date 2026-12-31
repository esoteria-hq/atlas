// An opened piece in Make's place: its name, its versions and its keys on one line, the piece
// itself, and at the foot the box that says what to change. Where its preview can't be drawn its
// own cover stands there. The way out is the top bar's Back, and Escape.
import { DismissableLayer } from "@radix-ui/react-dismissable-layer";
import { useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import { chatOf, openFile, useFilesApi } from "../../api/published-files";
import { useRepZone } from "../../api/settings";
import { CardMainKey, pressMainKey } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Plate } from "../../components/plate";
import { OpenLayer } from "../../components/open-layer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { showInFolderWord } from "../../lib/platform";
import { alsoOn, pastWhenIn } from "../../lib/shelf-days";
import { after } from "../../lib/timers";
import { useMinute } from "../../lib/use-now";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { downloadFile, isCanvas } from "../files/download";
import { DRIVE } from "../files/DriveFileKey";
import { refusedWords } from "../files/FileKeys";
import { FileBody } from "../files/FileView";
import { SharePanel } from "../files/SharePanel";
import { fileWord, sizeOf } from "../files/file-words";
import { useChatStores } from "../session";
import { FileCover, LargeCover } from "./FileCover";
import { KIND_MARK } from "./kinds";
import { changeVersionHeading, MAKE_WORDS } from "./make-words";
import { type Piece, titleOf } from "./pieces";
import { lookOf } from "./RecentPiece";
import { BesideGroup, BesidePieces, BesideRow, lightOf, WithBeside } from "./shelf";
import { Versions } from "./Versions";

export const DELETE_AGAIN_MS = 4_000;

const isWorkbook = (name: string) => /\.xlsx?$/i.test(name);
/** Read as words or cells on a sheet of its own, at reading width; any other has a stage. */
export const isRead = (piece: Piece, file: ArtifactView): boolean =>
  (piece.kind === "document" || piece.kind === "sheet" || piece.kind === "other") &&
  (!isPdfOrPagedOffice(file) || isWorkbook(file.name));

const isPdfOrPagedOffice = (file: ArtifactView) =>
  file.kind === "pdf" || (file.kind === "office" && !isWorkbook(file.name));

export function PieceView({
  piece,
  selected,
  onSelect,
  changing,
  onClose,
  onDeleted,
  pending = false,
  changeBox,
  canvas,
  picture,
  sameDay,
  onOpenPiece,
}: {
  piece: Piece;
  selected: string;
  onSelect: (id: string) => void;
  changing: boolean;
  onClose: () => void;
  onDeleted: () => void;
  /** Something said of it waits to be sent: that is the thing to do next, and Download steps
   * back. */
  pending?: boolean;
  /** The box that changes it, at the page's foot. */
  changeBox: ReactNode;
  canvas?: ReactNode;
  /** A picture to point at, with the box that changes it below: it holds that box itself. */
  picture?: ReactNode;
  /** The other pieces of its day. */
  sameDay: readonly Piece[];
  onOpenPiece: (piece: Piece) => void;
}) {
  const [sharingFor, setSharingFor] = useState<string | null>(null);
  const shown = piece.versions.find((one) => one.id === selected) ?? piece.versions[0];
  const titleId = useId();
  if (!shown) return null;
  const sharing = sharingFor === shown.id;
  const shownIndex = piece.versions.findIndex((one) => one.id === shown.id);
  const versionNumber = piece.versions.length - Math.max(shownIndex, 0);
  const paged = piece.kind !== "canvas" && isPdfOrPagedOffice(shown);
  const read = isRead(piece, shown);
  const light = lightOf(
    { as: "file", kind: piece.kind, versions: piece.versions },
    KIND_MARK[piece.kind],
  );

  return (
    <OpenLayer onClose={onClose}>
      <section
        aria-labelledby={titleId}
        data-piece-open={piece.id}
        onKeyDown={(event) => pressMainKey(event, true)}
        className="flex min-h-0 flex-1 flex-col gap-6"
      >
        <header
          data-piece-bar=""
          className="flex min-h-[84px] flex-wrap items-start justify-between gap-3"
        >
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <Plate icon={KIND_MARK[piece.kind]} light={light} size="m" />
            <h1
              id={titleId}
              title={shown.name}
              className="m-0 ml-1 line-clamp-2 min-w-0 text-[22px] leading-7 font-medium text-ink [overflow-wrap:anywhere]"
            >
              {titleOf(shown.name)}
            </h1>
            {(piece.versions.length > 1 || changing) && (
              <Versions
                versions={piece.versions}
                selected={shown.id}
                onSelect={onSelect}
                changing={changing}
              />
            )}
          </div>

          <BarActions
            key={shown.id}
            piece={piece}
            file={shown}
            pending={pending}
            sharing={sharing}
            onToggleShare={() => setSharingFor((was) => (was === shown.id ? null : shown.id))}
            onDeleted={onDeleted}
          />
        </header>

        {sharing && <SharePanel file={openFile(shown)} />}

        <WithBeside
          beside={
            <WithPiece file={shown} at={piece.at} sameDay={sameDay} onOpenPiece={onOpenPiece} />
          }
        >
          <div
            aria-current="true"
            tabIndex={-1}
            data-piece-frame=""
            data-light={light}
            className={cn(
              "relative flex min-w-0 flex-1 flex-col outline-none",
              read ? "piece-read" : "piece-stage min-h-[calc(100dvh-228px)] rounded-sheet",
              // A comment box reaches past the picture it sits on, and must not be cut.
              !read && !picture && "overflow-hidden",
              !read &&
                !paged &&
                piece.kind !== "canvas" &&
                "items-center justify-center p-6 max-[760px]:p-3",
            )}
          >
            {picture ?? canvas ?? (
              <Shown file={shown} kind={piece.kind} title={titleOf(shown.name)} />
            )}
          </div>
        </WithBeside>
        {!picture && (
          <div
            data-change-dock=""
            className="sticky bottom-0 z-[4] mt-auto bg-paper-2 pt-1 pb-[18px] *:mx-auto *:max-w-[1024px]"
          >
            {piece.versions.length > 1 && (
              <p className="m-0 mb-1.5 px-1 text-faint text-ink-3">
                {changeVersionHeading(versionNumber)}
              </p>
            )}
            {changeBox}
          </div>
        )}
      </section>
    </OpenLayer>
  );
}

/** What goes with it: the chat it came from, and what else was made that day. */
function WithPiece({
  file,
  at,
  sameDay,
  onOpenPiece,
}: {
  file: ArtifactView;
  at: number;
  sameDay: readonly Piece[];
  onOpenPiece: (piece: Piece) => void;
}) {
  const navigator = useNavigator();
  const now = useMinute().getTime();
  const zone = useRepZone();
  const chat = useStore(useChatStores().sessions.$sessions).sessions.find(
    (one) => one.id === chatOf(file),
  );
  return (
    <>
      <BesideGroup name={MAKE_WORDS.from}>
        <BesideRow
          icon="chat"
          line={pastWhenIn(file.created_at * 1000, now, zone)}
          onOpen={() => navigator.go("session", { id: chatOf(file) })}
        >
          {chat?.title || MAKE_WORDS.itsChat}
        </BesideRow>
      </BesideGroup>
      <BesidePieces
        name={alsoOn(at, now, zone)}
        pieces={sameDay.map((piece) => lookOf(piece, now, zone))}
        onOpen={(id) => {
          const piece = sameDay.find((one) => one.id === id);
          if (piece) onOpenPiece(piece);
        }}
      />
    </>
  );
}

function BarActions({
  piece,
  file,
  pending,
  sharing,
  onToggleShare,
  onDeleted,
}: {
  piece: Piece;
  file: ArtifactView;
  pending: boolean;
  sharing: boolean;
  onToggleShare: () => void;
  onDeleted: () => void;
}) {
  const filesApi = useFilesApi();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const offline = useStore(useReach().$reach) === "offline";
  const [saving, setSaving] = useState(false);
  const [copy, setCopy] = useState<string | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const detailsBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(
    () => (confirming ? after(DELETE_AGAIN_MS, () => setConfirming(false)) : undefined),
    [confirming],
  );

  const opened = openFile(file);
  const download = async () => {
    setSaving(true);
    const saved = await downloadFile(filesApi, opened);
    setSaving(false);
    if (saved) setCopy(saved);
  };
  const showDownload = window.atlas.files.showDownload;
  const showCopy = async (path: string) => {
    if (!(await showDownload?.(path).catch(() => false)))
      toast("Atlas couldn't find the copy in your Downloads.");
  };
  const saveToDrive = async () => {
    const placed = await attempt(filesApi.saveFileToDrive(file.id));
    toast(
      placed.ok ? `Saved to your ${DRIVE[placed.value.provider]}.` : refusedWords(placed.error),
    );
    if (placed.ok) void queries.invalidateQueries({ queryKey: ["published-files"] });
  };
  const remove = async () => {
    const gone = await attempt(
      Promise.all(piece.versions.map((version) => filesApi.deleteFile?.(version.id))),
    );
    if (!gone.ok) {
      toast("Atlas could not remove this file.");
      return;
    }
    await queries.invalidateQueries({ queryKey: ["published-files"] });
    onDeleted();
  };
  const drive = !file.drive_file && !isCanvas(file) && !offline;
  const canDelete = !offline && !!filesApi.deleteFile;

  return (
    <div className="flex flex-none flex-wrap items-center gap-1.5" data-piece-foot="">
      <div className="relative">
        <Button
          ref={detailsBtnRef}
          type="button"
          variant="quiet"
          size="icon-sm"
          aria-label={MAKE_WORDS.details}
          title={MAKE_WORDS.details}
          aria-expanded={detailsOpen}
          aria-haspopup="dialog"
          onClick={() => setDetailsOpen((was) => !was)}
        >
          <Icon name="info" size="s" />
        </Button>
        {detailsOpen && (
          <DismissableLayer
            asChild
            onEscapeKeyDown={(event) => {
              event.preventDefault();
              setDetailsOpen(false);
            }}
            onPointerDownOutside={(event) => {
              const target = event.target;
              if (target instanceof Node && detailsBtnRef.current?.contains(target)) return;
              setDetailsOpen(false);
            }}
          >
            <aside
              aria-label={MAKE_WORDS.details}
              data-details-popover=""
              className="absolute top-[calc(100%+8px)] right-0 z-20 flex w-[280px] flex-col gap-4 rounded-paper bg-paper-2 p-4 shadow-(--shadow-pop)"
            >
              <Details
                piece={piece}
                file={file}
                onOpenChat={() => {
                  setDetailsOpen(false);
                  navigator.go("session", { id: chatOf(file) });
                }}
              />
              <div className="flex flex-wrap items-center gap-1.5 border-t border-hair-2 pt-3">
                {drive && (
                  <Button
                    type="button"
                    variant="quiet"
                    size="sm"
                    onClick={() => {
                      setDetailsOpen(false);
                      void saveToDrive();
                    }}
                  >
                    {MAKE_WORDS.saveToDrive}
                  </Button>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={!canDelete}
                  aria-label={confirming ? MAKE_WORDS.removeForGood : MAKE_WORDS.remove}
                  onClick={() => {
                    if (!confirming) {
                      setConfirming(true);
                      return;
                    }
                    setConfirming(false);
                    setDetailsOpen(false);
                    void remove();
                  }}
                  className="ml-auto"
                >
                  {confirming ? MAKE_WORDS.removeForGood : MAKE_WORDS.remove}
                </Button>
              </div>
            </aside>
          </DismissableLayer>
        )}
      </div>

      {file.kind === "image" && <CopyPicture file={file} />}

      <Button
        type="button"
        variant={sharing ? "outline" : "quiet"}
        size="sm"
        aria-pressed={sharing}
        disabled={offline}
        onClick={onToggleShare}
      >
        <Icon name="link" size="xs" />
        Share
      </Button>

      {copy && showDownload && (
        <Button size="sm" variant="quiet" onClick={() => void showCopy(copy)}>
          {showInFolderWord()}
        </Button>
      )}

      <CardMainKey
        data-download=""
        quiet={pending}
        disabled={saving || offline}
        onClick={() => void download()}
      >
        <Icon name="download" size="xs" />
        {MAKE_WORDS.download}
      </CardMainKey>
    </div>
  );
}

/** The picture on the clipboard, to paste into an email, a message or a document. */
function CopyPicture({ file }: { file: ArtifactView }) {
  const filesApi = useFilesApi();
  const copy = async () => {
    const copied = await attempt(
      filesApi
        .fileBytes(file.id)
        .then((bytes) => asPng(new Blob([new Uint8Array(bytes)], { type: file.media_type })))
        .then((png) => navigator.clipboard.write([new ClipboardItem({ "image/png": png })])),
    );
    toast(copied.ok ? MAKE_WORDS.copiedPicture : MAKE_WORDS.copyFailed);
  };
  return (
    <Button type="button" variant="quiet" size="sm" onClick={() => void copy()}>
      {MAKE_WORDS.copyPicture}
    </Button>
  );
}

/** The clipboard takes no other kind of picture. */
async function asPng(picture: Blob): Promise<Blob> {
  if (picture.type === "image/png") return picture;
  const drawn = await createImageBitmap(picture);
  const canvas = new OffscreenCanvas(drawn.width, drawn.height);
  canvas.getContext("2d")?.drawImage(drawn, 0, 0);
  return canvas.convertToBlob({ type: "image/png" });
}

function Shown({ file, kind, title }: { file: ArtifactView; kind: Piece["kind"]; title: string }) {
  const opened = openFile(file);
  const media = kind === "audio" || kind === "video" ? { ...opened, kind } : opened;
  // Where its preview can't be drawn, its cover stands in its place.
  return (
    <FileBody
      sideways
      titled={title}
      file={media}
      cover={
        <LargeCover>
          <FileCover named file={file} kind={kind} title={title} />
        </LargeCover>
      }
    />
  );
}

function Details({
  piece,
  file,
  onOpenChat,
}: {
  piece: Piece;
  file: ArtifactView;
  onOpenChat: () => void;
}) {
  const made = piece.made;
  const now = useMinute();
  const zone = useRepZone();
  const chat = useStore(useChatStores().sessions.$sessions).sessions.find(
    (one) => one.id === chatOf(file),
  );
  const rows: { label: string; value: string; action?: () => void }[] = [
    ...(made
      ? [
          { label: MAKE_WORDS.askedFor, value: made.words },
          ...(made.kind === "picture" && made.ratio !== "auto"
            ? [{ label: MAKE_WORDS.ratio, value: made.ratio }]
            : []),
          ...(made.kind === "picture" && made.files.length
            ? [{ label: MAKE_WORDS.madeFrom, value: made.files.join(", ") }]
            : []),
        ]
      : [
          { label: "Name", value: file.name },
          ...(chat?.title
            ? [{ label: MAKE_WORDS.madeBy, value: chat.title, action: onOpenChat }]
            : []),
        ]),
    { label: MAKE_WORDS.madeAt, value: pastWhenIn(file.created_at * 1000, now.getTime(), zone) },
    ...(file.drive_file
      ? [{ label: MAKE_WORDS.savedIn, value: DRIVE[file.drive_file.provider] }]
      : []),
  ];
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2.5">
        <Icon name={KIND_MARK[piece.kind]} size="l" className="flex-none text-ink-2" />
        <span className="flex min-w-0 flex-col">
          <span className="font-medium text-ink">{fileWord(file.name)}</span>
          <span className="text-meta text-ink-3">{sizeOf(file.size)}</span>
        </span>
      </div>
      <dl className="m-0 flex flex-col">
        {rows.map(({ label, value, action }) => (
          <div
            key={label}
            className="flex flex-col gap-0.5 border-t border-hair-2 py-2.5 first:border-t-0 first:pt-0 last:pb-0"
          >
            <dt className="text-faint font-medium text-ink-3">{label}</dt>
            <dd className="m-0 text-meta text-ink [overflow-wrap:anywhere]">
              {action ? (
                <button
                  type="button"
                  onClick={action}
                  className="m-0 cursor-pointer border-0 bg-transparent p-0 text-left text-meta text-ink underline decoration-hair underline-offset-2 hover:decoration-ink"
                >
                  {value}
                </button>
              ) : (
                value
              )}
            </dd>
          </div>
        ))}
      </dl>
      {!chat?.title && (
        <Button type="button" variant="ghost" size="sm" onClick={onOpenChat} className="self-start">
          {MAKE_WORDS.openChat}
        </Button>
      )}
    </div>
  );
}
